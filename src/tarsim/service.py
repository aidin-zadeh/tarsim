"""Application service spanning intake, design, review, approval, and export."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from .concepts import build_concept_prompt
from .contracts import (
    AdapterCapabilityProfile,
    ApprovalSnapshot,
    ConceptArtifact,
    ConceptStatus,
    DecisionOrigin,
    EditOperation,
    ElementType,
    ExportArtifact,
    FindingSeverity,
    FindingStatus,
    FieldDecision,
    OutputFormat,
    Placement,
    ProjectStatus,
    ProposedEdit,
    RepairAttempt,
    RenderVariant,
    ResolvedScene,
    TextCapabilities,
    TarsimProject,
    WorkingBrief,
)
from .agents import DeepAgentDesigner, FigureDesigner
from .editing import apply_proposed_edit
from .layout import RENDERER_VERSION, resolve_scene
from .projects import ProjectRequest, ProjectStore, utc_now
from .render import ChromiumRasterizer, font_fingerprints, raster_renderer_version, write_png_with_fallback, write_svg
from .review import review_variant
from .sources import read_source_text, resolve_line_locator
from .contracts import LineRangeLocator


class WorkflowError(ValueError):
    pass


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _raster_effects(scene: ResolvedScene) -> set[str]:
    effects = {"dashed-outline"} if any(item.style.dashed_outline for item in scene.objects) else set()
    if any(item.math_run for item in scene.objects):
        effects.add("math-paths")
    return effects


def default_capabilities() -> AdapterCapabilityProfile:
    return AdapterCapabilityProfile(
        adapter_id="shared-svg-pillow",
        display_name="Shared SVG with Pillow or Chromium PNG",
        output_formats=[OutputFormat.PNG, OutputFormat.SVG],
        primitives=[
            ElementType.SHAPE,
            ElementType.TEXT,
            ElementType.CONNECTOR,
            ElementType.GROUP,
            ElementType.DATA_MARK,
            ElementType.ANNOTATION,
        ],
        text=TextCapabilities(
            font_families=["DejaVu Sans"],
            exact_line_breaks=True,
            math_text=True,
        ),
        asset_media_types=["image/png", "image/jpeg", "image/svg+xml"],
        supported_effects=["solid-fill", "rounded-corners", "straight-connectors", "math-paths"],
        unsupported_effects=["dashed-outline", "mesh-gradient", "blur", "complex-mask"],
        table_layout=True,
        vector_output=True,
        raster_output=True,
    )


class TarsimService:
    def __init__(
        self,
        repository_root: Path,
        project_root: Path,
        *,
        designer: FigureDesigner | None = None,
    ) -> None:
        self.repository_root = repository_root.resolve()
        self.store = ProjectStore(project_root, self.repository_root)
        self.designer = designer

    def create_project(self, request: ProjectRequest, *, project_id: str | None = None) -> TarsimProject:
        return self.store.create_project(request, project_id=project_id)

    def list_projects(self) -> list[TarsimProject]:
        return self.store.list_projects()

    def load(self, project_id: str) -> TarsimProject:
        return self.store.load(project_id)

    def rename_project(self, project_id: str, title: str) -> TarsimProject:
        title = title.strip()
        if not title:
            raise WorkflowError("enter a project title")
        project = self.load(project_id)
        project.title = title
        return self.store.save(project)

    def confirm_brief(self, project_id: str, author: str) -> TarsimProject:
        return self.store.confirm_brief(project_id, author=author)

    def generate_concept(
        self,
        project_id: str,
        *,
        provider: str = "reference",
        skip: bool = False,
    ) -> TarsimProject:
        project = self.load(project_id)
        brief = project.current_brief
        capabilities = default_capabilities()
        source_content: list[str] = []
        for source in project.intake.attachments:
            if source.role.value != "evidence":
                continue
            source_content.append(read_source_text(self.store.project_dir(project_id), source))
        prompt = build_concept_prompt(brief, capabilities, source_content)
        reference = next((source for source in project.intake.attachments if source.role.value == "visual-reference"), None)
        if skip or (provider == "reference" and reference is None):
            project.concept = ConceptArtifact(
                brief_revision=brief.revision,
                placement=brief.placement,
                status=ConceptStatus.SKIPPED,
                prompt=prompt,
                adapter_profile=capabilities,
                provider="skipped",
            )
            return self.store.save(project)

        if provider == "openai":
            if not os.getenv("OPENAI_API_KEY"):
                raise WorkflowError("OPENAI_API_KEY is required for OpenAI concept generation")
            from openai import OpenAI

            model = os.getenv("TARSIM_IMAGE_MODEL", "gpt-image-2.5-flare")
            response = OpenAI().images.generate(
                model=model,
                prompt=prompt,
                n=1,
                size="1024x1024",
            )
            encoded = response.data[0].b64_json
            if not encoded:
                raise WorkflowError("image generation returned no image data")
            output = self.store.asset_path(project_id, "concept", f"brief-{brief.revision}.png")
            output.write_bytes(base64.b64decode(encoded))
            revised_prompt = getattr(response.data[0], "revised_prompt", None)
            project.concept = ConceptArtifact(
                brief_revision=brief.revision,
                placement=brief.placement,
                status=ConceptStatus.GENERATED,
                prompt=prompt,
                adapter_profile=capabilities,
                asset_path=str(output.relative_to(self.store.project_dir(project_id))),
                provider="openai",
                model=model,
                revised_prompt=revised_prompt,
            )
        elif provider == "reference" and reference is not None:
            project.concept = ConceptArtifact(
                brief_revision=brief.revision,
                placement=brief.placement,
                status=ConceptStatus.GENERATED,
                prompt=prompt,
                adapter_profile=capabilities,
                asset_path=reference.path,
                provider="author-reference",
            )
        else:
            raise WorkflowError("unknown concept provider")
        return self.store.save(project)


    def design(self, project_id: str, *, live: bool = False) -> TarsimProject:
        project = self.load(project_id)
        if project.current_brief.status != "confirmed":
            raise WorkflowError("confirm the working brief before design")
        designer = self._designer(project_id, live)
        project.status = ProjectStatus.DESIGNING
        self.store.save(project)
        plan = designer.design(project)
        if plan.figure_id != project.current_brief.figure_id or plan.brief_revision != project.current_brief_revision:
            raise WorkflowError("the Designer returned a plan for a different figure or brief revision")
        canonical_sources = {source.id: source for source in project.intake.attachments if source.role.value == "evidence"}
        if any(source.id not in canonical_sources for source in plan.sources):
            raise WorkflowError("the Designer cited a source outside the project evidence")
        plan = plan.model_copy(update={"sources": [canonical_sources[source.id] for source in plan.sources]})
        for item in plan.evidence:
            if isinstance(item.locator, LineRangeLocator):
                resolve_line_locator(self.store.project_dir(project_id), plan.sources, item.locator)
        project = self.load(project_id)
        project.plans.append(plan)
        project.current_plan_revision = plan.revision
        project.variants = {}
        project.approvals = {}
        project.status = ProjectStatus.AUTHOR_REVIEW
        project.pending_decision = "Review the rendered publication variants."
        return self.store.save(project)

    def _designer(self, project_id: str, live: bool) -> FigureDesigner:
        if live or self.designer is None:
            return DeepAgentDesigner(self.repository_root, project_directory=self.store.project_dir(project_id))
        return self.designer

    def _render_placements(self, project: TarsimProject, placements: tuple[Placement, ...]) -> TarsimProject:
        project_id = project.project_id
        plan = project.current_plan
        if plan is None:
            raise WorkflowError("design a figure before rendering")
        for placement in placements:
            scene = resolve_scene(
                plan, placement,
                spacing=project.current_brief.placement_spacing.get(placement, "comfortable"),
                first_route=project.current_brief.placement_first_route.get(placement),
                detail_own_line=project.current_brief.placement_detail_own_line.get(placement),
                math_script=self.repository_root / "web" / "typeset.cjs",
            )
            payload = json.dumps(scene.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
            scene_hash = hashlib.sha256(payload.encode()).hexdigest()
            name = f"{placement.value}-r{plan.revision}-b{project.current_brief_revision}-{uuid4().hex[:12]}"
            svg_path = self.store.asset_path(project_id, "previews", f"{name}.svg")
            png_path = self.store.asset_path(project_id, "previews", f"{name}.png")
            write_svg(scene, plan, svg_path)
            renderer = write_png_with_fallback(
                scene, plan, png_path,
                target_width=project.current_brief.presentation.export_width_px,
                required_effects=_raster_effects(scene),
                fallback=ChromiumRasterizer(),
            )
            directory = self.store.project_dir(project_id)
            variant = RenderVariant(
                placement=placement,
                plan_revision=plan.revision,
                scene=scene,
                preview_svg_path=str(svg_path.relative_to(directory)),
                preview_png_path=str(png_path.relative_to(directory)),
                renderer_id=renderer,
                renderer_version=f"{RENDERER_VERSION}/{raster_renderer_version(renderer)}",
                preview_png_sha256=_sha256_file(png_path),
                preview_svg_sha256=_sha256_file(svg_path),
                font_fingerprints=scene.font_fingerprints,
                scene_hash=scene_hash,
            )
            variant.findings = review_variant(plan, variant)
            previous = project.variants.get(placement)
            project.variants[placement] = variant
            identity = {"scene_hash", "renderer_id", "renderer_version", "font_fingerprints",
                        "preview_png_sha256", "preview_svg_sha256"}
            if previous is None or previous.model_dump(include=identity) != variant.model_dump(include=identity):
                project.approvals.pop(placement, None)
        project.status = ProjectStatus.AUTHOR_REVIEW
        return self.store.save(project)

    def render(self, project_id: str) -> TarsimProject:
        return self._render_placements(
            self.load(project_id), (Placement.WEB_ARTICLE_INLINE, Placement.NEWSLETTER_BODY)
        )

    def revise_placement(
        self, project_id: str, placement: Placement, prompt: str,
        *, base_brief_revision: int,
    ) -> TarsimProject:
        project = self.load(project_id)
        brief = project.current_brief
        if project.current_plan is None or placement not in project.variants:
            raise WorkflowError("render this placement before requesting a layout revision")
        if brief.revision != base_brief_revision:
            raise WorkflowError("the working brief changed; review it and retry")
        normalized = re.sub(r"[.!?]+$", "", " ".join(prompt.lower().split()))
        match = re.fullmatch(
            r"(?:please )?(more space|less space|default spacing)(?: between (?:the )?(?:cards|steps))?",
            normalized,
        )
        if match is None:
            raise WorkflowError("Ask for more space, less space, or default spacing between cards.")
        spacing = {"more space": "spacious", "less space": "compact", "default spacing": "comfortable"}[match[1]]
        if brief.placement_spacing.get(placement, "comfortable") == spacing:
            return project
        revised = brief.model_copy(deep=True)
        revised.placement_spacing[placement] = spacing
        return self._save_placement_choice(project, revised, placement, "spacing", spacing, prompt)

    def prioritize_route(
        self, project_id: str, placement: Placement, route_label: str, prompt: str,
        *, base_brief_revision: int,
    ) -> TarsimProject:
        project = self.load(project_id)
        plan = project.current_plan
        variant = project.variants.get(placement)
        brief = project.current_brief
        if plan is None or variant is None or not variant.scene.heading:
            raise WorkflowError("render the three-route figure before changing its reading order")
        if brief.revision != base_brief_revision:
            raise WorkflowError("the working brief changed; review it and retry")
        route_ids = {item.element_id for item in variant.scene.objects[2:]}
        route = next((
            element for element in plan.elements
            if element.id in route_ids and (element.label or "").casefold() == route_label.casefold()
        ), None)
        if route is None:
            raise WorkflowError("choose an existing route by its label")
        if variant.scene.objects[2].element_id == route.id:
            return project
        revised = brief.model_copy(deep=True)
        revised.placement_first_route[placement] = route.id
        return self._save_placement_choice(project, revised, placement, "first_route", route.id, prompt)

    def _save_placement_choice(
        self, project: TarsimProject, revised: WorkingBrief, placement: Placement,
        field: str, value: str, prompt: str,
    ) -> TarsimProject:
        revised.revision = max(item.revision for item in project.briefs) + 1
        field_path = f"placements.{placement.value}.{field}"
        revised.decisions = [decision for decision in revised.decisions if decision.field_path != field_path]
        revised.decisions.append(FieldDecision(
            field_path=field_path, value=value, origin=DecisionOrigin.AUTHOR_INSTRUCTION,
            reason=prompt, pinned=True,
        ))
        project.briefs.append(revised)
        project.current_brief_revision = revised.revision
        project.pending_decision = f"Review the revised {placement.value.replace('-', ' ')} preview."
        return self._render_placements(project, (placement,))

    def put_detail_on_own_line(
        self, project_id: str, placement: Placement, label: str, prompt: str,
        *, base_brief_revision: int,
    ) -> TarsimProject:
        project = self.load(project_id)
        plan = project.current_plan
        brief = project.current_brief
        variant = project.variants.get(placement)
        if plan is None or plan.layout != "vertical" or variant is None:
            raise WorkflowError("render a vertical card layout before moving text onto its own line")
        if brief.revision != base_brief_revision:
            raise WorkflowError("the working brief changed; review it and retry")
        matches = [
            element for element in plan.elements
            if (element.label or "").casefold() == label.casefold()
            and element.style.inline_detail and (element.text or element.latex)
        ]
        if len(matches) != 1:
            raise WorkflowError("choose one card with inline detail by its exact label")
        element = matches[0]
        item = next(item for item in variant.scene.objects if item.element_id == element.id)
        runs = item.text_runs
        inline = (
            bool(runs) and item.math_run.bounds.x > runs[0].x
            if item.math_run else len(runs) == 2 and runs[0].y == runs[1].y
        )
        if not inline:
            return project
        revised = brief.model_copy(deep=True)
        revised.placement_detail_own_line.setdefault(placement, []).append(element.id)
        return self._save_placement_choice(
            project, revised, placement, f"detail_position.{element.id}", "own-line", prompt,
        )

    def render_and_repair(self, project_id: str, *, live: bool = False) -> TarsimProject:
        """Render, return findings to the Designer, and apply at most two targeted repairs."""

        project = self.render(project_id)
        designer = self._designer(project_id, live)
        for attempt_number in range(1, 3):
            target = next(
                (
                    (placement, variant)
                    for placement, variant in project.variants.items()
                    if any(
                        finding.status == FindingStatus.OPEN
                        for finding in variant.findings
                    )
                ),
                None,
            )
            if target is None:
                return project
            placement, variant = target
            edit = designer.review(project, placement, variant)
            request_id = f"repair-{project.current_plan_revision or 1}"
            if edit is None:
                project.repair_attempts.append(
                    RepairAttempt(
                        request_id=request_id,
                        attempt=attempt_number,
                        finding_ids=[
                            item.id
                            for item in variant.findings
                            if item.status == FindingStatus.OPEN
                        ],
                        outcome="needs-author",
                    )
                )
                project.pending_decision = "A rendered finding needs an author decision."
                return self.store.save(project)

            open_ids = [
                item.id
                for item in variant.findings
                if item.status == FindingStatus.OPEN
            ]
            project = self.apply_edit(project_id, edit)
            project.repair_attempts.append(
                RepairAttempt(
                    request_id=request_id,
                    attempt=attempt_number,
                    finding_ids=open_ids,
                    proposed_edit=edit,
                    outcome="persisted",
                )
            )
            self.store.save(project)
            project = self.render(project_id)
            if not any(
                finding.status == FindingStatus.OPEN
                for candidate in project.variants.values()
                for finding in candidate.findings
            ):
                project.repair_attempts[-1].outcome = "resolved"
                return self.store.save(project)

        project.repair_attempts[-1].outcome = "needs-author"
        project.pending_decision = "The finding persisted through the automatic repair budget."
        return self.store.save(project)

    def apply_edit(self, project_id: str, edit: ProposedEdit) -> TarsimProject:
        project = self.load(project_id)
        return self.store.save(self._edited_project(project, edit))

    @staticmethod
    def _edited_project(project: TarsimProject, edit: ProposedEdit) -> TarsimProject:
        plan = project.current_plan
        if plan is None:
            raise WorkflowError("there is no figure plan to edit")
        revised = apply_proposed_edit(plan, edit)
        project.plans.append(revised)
        project.current_plan_revision = revised.revision
        project.variants = {}
        project.approvals = {}
        project.status = ProjectStatus.AUTHOR_REVIEW
        project.pending_decision = "Review the revised render."
        return project

    def edit_formula(
        self, project_id: str, placement: Placement, element_id: str, latex: str, expected_preview: str,
    ) -> TarsimProject:
        project = self.load(project_id)
        plan = project.current_plan
        variant = project.variants.get(placement)
        if plan is None or variant is None or variant.preview_png_path != expected_preview:
            raise WorkflowError("That preview has been superseded. Open the current figure before editing LaTeX.")
        element = next((item for item in plan.elements if item.id == element_id), None)
        if element is None or element.latex is None:
            raise WorkflowError("Select an existing formula to edit its LaTeX.")
        if element.latex == latex:
            return project
        edited = self._edited_project(project, ProposedEdit(
            figure_id=plan.figure_id, base_revision=plan.revision, change_kind="content",
            reason="Author checked the revised LaTeX against the linked evidence.",
            operations=[EditOperation(op="replace", path=f"/elements/{element_id}/latex", value=latex)],
        ))
        return self._render_placements(edited, (Placement.WEB_ARTICLE_INLINE, Placement.NEWSLETTER_BODY))

    def acknowledge_finding(
        self,
        project_id: str,
        placement: Placement,
        finding_id: str,
        reason: str,
    ) -> TarsimProject:
        project = self.load(project_id)
        variant = project.variants[placement]
        finding = next(item for item in variant.findings if item.id == finding_id)
        if finding.severity != FindingSeverity.ADVISORY:
            raise WorkflowError("blocking findings cannot be acknowledged")
        finding.status = FindingStatus.ACKNOWLEDGED
        finding.acknowledged_reason = reason
        return self.store.save(project)

    def approve(
        self, project_id: str, placement: Placement, author: str,
        *, expected_preview: str | None = None,
    ) -> TarsimProject:
        project = self.load(project_id)
        variant = project.variants.get(placement)
        if variant is None or variant.plan_revision != project.current_plan_revision:
            raise WorkflowError("render the current revision before approval")
        if expected_preview is not None and expected_preview != variant.preview_png_path:
            raise WorkflowError("the preview changed; review the current render before approval")
        blocking = [
            finding
            for finding in variant.findings
            if finding.status == FindingStatus.OPEN
            and finding.severity
            in {FindingSeverity.BLOCKS_ALL_EXPORT, FindingSeverity.BLOCKS_FINAL_EXPORT}
        ]
        if blocking:
            raise WorkflowError("resolve blocking findings before approval")
        directory = self.store.project_dir(project_id)
        for path, digest in (
            (variant.preview_png_path, variant.preview_png_sha256),
            (variant.preview_svg_path, variant.preview_svg_sha256),
        ):
            preview = directory / path
            if not digest or not preview.is_file() or _sha256_file(preview) != digest:
                raise WorkflowError("the reviewed artifact changed; render and review again")
        project.approvals[placement] = ApprovalSnapshot(
            placement=placement,
            plan_revision=variant.plan_revision,
            scene_hash=variant.scene_hash,
            renderer_id=variant.renderer_id,
            renderer_version=variant.renderer_version,
            font_fingerprints=variant.font_fingerprints,
            preview_png_sha256=variant.preview_png_sha256,
            preview_svg_sha256=variant.preview_svg_sha256,
            approved_by=author,
            approved_at=datetime.now(UTC),
        )
        project.pending_decision = None
        project.status = (
            ProjectStatus.APPROVED
            if len(project.approvals) == len(project.variants)
            else ProjectStatus.AUTHOR_REVIEW
        )
        return self.store.save(project)

    def export(
        self,
        project_id: str,
        placement: Placement,
        output_format: OutputFormat,
        *,
        draft: bool = False,
    ) -> TarsimProject:
        project = self.load(project_id)
        plan = project.current_plan
        variant = project.variants.get(placement)
        if plan is None or variant is None or variant.plan_revision != plan.revision:
            raise WorkflowError("render the current revision before export")
        all_blockers = [
            finding
            for finding in variant.findings
            if finding.status == FindingStatus.OPEN
            and finding.severity == FindingSeverity.BLOCKS_ALL_EXPORT
        ]
        if all_blockers:
            raise WorkflowError("resolve unsafe artifact findings before export")
        approval = project.approvals.get(placement)
        if not draft and (
            approval is None
            or approval.placement != placement
            or approval.plan_revision != variant.plan_revision
            or approval.scene_hash != variant.scene_hash
            or approval.renderer_id != variant.renderer_id
            or approval.renderer_version != variant.renderer_version
            or approval.font_fingerprints != variant.font_fingerprints
            or approval.preview_png_sha256 != variant.preview_png_sha256
            or approval.preview_svg_sha256 != variant.preview_svg_sha256
            or variant.font_fingerprints != font_fingerprints()
            or variant.renderer_id not in {"pillow", "chromium"}
            or variant.renderer_version != f"{RENDERER_VERSION}/{raster_renderer_version(variant.renderer_id)}"
            or any(finding.status == FindingStatus.OPEN and finding.severity == FindingSeverity.BLOCKS_FINAL_EXPORT
                   for finding in variant.findings)
        ):
            raise WorkflowError("final export requires approval of this exact render")
        if output_format == OutputFormat.SVG and placement != Placement.WEB_ARTICLE_INLINE:
            raise WorkflowError("the Newsletter body profile supports PNG only")

        status = "draft" if draft else "approved"
        preview_generation = Path(variant.preview_png_path).stem.rsplit("-", 1)[-1]
        base = f"{placement.value}-r{plan.revision}-{preview_generation}-{status}"
        output = self.store.asset_path(project_id, "exports", f"{base}.{output_format.value}")
        if not draft:
            directory = self.store.project_dir(project_id)
            if output_format == OutputFormat.SVG:
                preview, reviewed_hash = variant.preview_svg_path, variant.preview_svg_sha256
            else:
                preview, reviewed_hash = variant.preview_png_path, variant.preview_png_sha256
            source = directory / preview
            if not reviewed_hash or not source.is_file() or _sha256_file(source) != reviewed_hash:
                raise WorkflowError("the reviewed artifact changed; render and approve again")
            shutil.copyfile(source, output)
        elif output_format == OutputFormat.SVG:
            write_svg(variant.scene, plan, output, draft=draft)
        else:
            write_png_with_fallback(
                variant.scene, plan, output,
                target_width=project.current_brief.presentation.export_width_px,
                required_effects=_raster_effects(variant.scene),
                fallback=ChromiumRasterizer(),
                draft=draft,
            )
        caption = self.store.asset_path(project_id, "exports", f"{base}.caption.txt")
        alt_text = self.store.asset_path(project_id, "exports", f"{base}.alt.txt")
        caption.write_text(plan.caption + "\n", encoding="utf-8")
        alt_text.write_text(plan.alt_text + "\n", encoding="utf-8")
        directory = self.store.project_dir(project_id)
        relative_output = str(output.relative_to(directory))
        project.exports = [item for item in project.exports if item.path != relative_output]
        project.exports.append(
            ExportArtifact(
                placement=placement,
                plan_revision=plan.revision,
                format=output_format,
                status=status,
                path=relative_output,
                caption_path=str(caption.relative_to(directory)),
                alt_text_path=str(alt_text.relative_to(directory)),
                scene_hash=variant.scene_hash,
            )
        )
        project.status = ProjectStatus.EXPORTED
        return self.store.save(project)
