"""Deterministic, source-grounded Designer for P01 and offline development."""

from __future__ import annotations

from pathlib import Path

from tarsim.projects import ProjectRequest


def create_p01(service, project_id=None):
    source = Path(__file__).parent / "fixtures" / "p01" / "p01-source.md"
    return service.create_project(ProjectRequest(
        title="Pretraining and task adaptation",
        prompt="Show how broad pretraining leads to three reuse routes via a shared checkpoint.",
        source_text=source.read_text(encoding="utf-8"),
    ), project_id=project_id)

from tarsim.contracts import (
    EditOperation,
    ElementStyle,
    ElementType,
    EvidenceKind,
    EvidenceRecord,
    EvidenceStatus,
    FigureElement,
    FigurePlan,
    FigureRelationship,
    FindingStatus,
    LayoutConstraint,
    LineRangeLocator,
    Placement,
    ProposedEdit,
    RenderVariant,
    TarsimProject,
)
from tarsim.agents.base import DesignerError


class DeterministicP01Designer:
    """Grounded local Designer used for acceptance tests and offline development."""

    def design(self, project: TarsimProject) -> FigurePlan:
        brief = project.current_brief
        if brief.status != "confirmed":
            raise DesignerError("the working brief must be confirmed before design")
        revision = max((plan.revision for plan in project.plans), default=0) + 1
        source = next(item for item in project.intake.attachments if item.id == "source")
        evidence = [
            EvidenceRecord(
                id="shared-learning",
                kind=EvidenceKind.FACT,
                statement="Broad training produces a common reusable starting point.",
                status=EvidenceStatus.LOCATED,
                locator=LineRangeLocator(
                    source_id=source.id,
                    start_line=5,
                    end_line=5,
                    excerpt="produces one shared checkpoint",
                ),
            ),
            EvidenceRecord(
                id="frozen-route",
                kind=EvidenceKind.FACT,
                statement=(
                    "Frozen features keep the pretrained model fixed and train a target predictor."
                ),
                status=EvidenceStatus.LOCATED,
                locator=LineRangeLocator(
                    source_id=source.id,
                    start_line=7,
                    end_line=7,
                    excerpt="train a task-specific predictor",
                ),
            ),
            EvidenceRecord(
                id="parameter-route",
                kind=EvidenceKind.FACT,
                statement="Parameter adaptation updates all or selected model quantities.",
                status=EvidenceStatus.LOCATED,
                locator=LineRangeLocator(
                    source_id=source.id,
                    start_line=9,
                    end_line=9,
                    excerpt="updates all or selected pretrained parameters",
                ),
            ),
            EvidenceRecord(
                id="context-route",
                kind=EvidenceKind.FACT,
                statement=(
                    "Task context supplies instructions or examples while parameters stay fixed."
                ),
                status=EvidenceStatus.LOCATED,
                locator=LineRangeLocator(
                    source_id=source.id,
                    start_line=11,
                    end_line=11,
                    excerpt="keeping the model weights fixed",
                ),
            ),
        ]
        common_style = ElementStyle(
            fill="#e4f0e8",
            stroke="#b9d0c1",
            text_color="#172e2b",
            font_family="DejaVu Sans",
            font_size_css_px=14,
            stroke_width=1.5,
        )
        elements = [
            FigureElement(
                id="broad-pretraining",
                type=ElementType.SHAPE,
                semantic_role="process",
                label="Broad pretraining",
                text="Learn reusable structure from varied data",
                evidence_ids=["shared-learning"],
                style=common_style.model_copy(update={"fill": "#fffdf8"}),
            ),
            FigureElement(
                id="shared-checkpoint",
                type=ElementType.SHAPE,
                semantic_role="shared-model",
                label="Shared checkpoint",
                text="One reusable starting point",
                evidence_ids=["shared-learning"],
                style=common_style.model_copy(update={"fill": "#183f35", "stroke": "#183f35", "text_color": "#fffdf8"}),
            ),
            FigureElement(
                id="frozen-features",
                type=ElementType.SHAPE,
                semantic_role="adaptation-route",
                label="Frozen features",
                text="Train a task predictor on fixed features.",
                evidence_ids=["frozen-route"],
                style=common_style,
            ),
            FigureElement(
                id="parameter-adaptation",
                type=ElementType.SHAPE,
                semantic_role="adaptation-route",
                label="Parameter adaptation",
                text="Update all or selected model quantities",
                evidence_ids=["parameter-route"],
                style=common_style,
            ),
            FigureElement(
                id="task-context",
                type=ElementType.SHAPE,
                semantic_role="adaptation-route",
                label="Task context",
                text="Supply instructions or examples; keep weights fixed",
                evidence_ids=["context-route"],
                style=common_style,
            ),
        ]
        relationships = [
            FigureRelationship(
                id="pretraining-produces-checkpoint",
                source_id="broad-pretraining",
                target_id="shared-checkpoint",
                kind="produces",
                direction="forward",
                evidence_ids=["shared-learning"],
            ),
            *[
                FigureRelationship(
                    id=f"checkpoint-to-{target}",
                    source_id="shared-checkpoint",
                    target_id=target,
                    kind="supports",
                    direction="forward",
                    evidence_ids=[evidence_id],
                )
                for target, evidence_id in [
                    ("frozen-features", "frozen-route"),
                    ("parameter-adaptation", "parameter-route"),
                    ("task-context", "context-route"),
                ]
            ],
        ]
        return FigurePlan(
            layout="three-column-branch",
            figure_id=brief.figure_id,
            revision=revision,
            brief_revision=brief.revision,
            title="What is a foundation model?",
            caption=(
                "Broad pretraining produces a shared checkpoint that can be reused with "
                "frozen features, parameter adaptation, or task context."
            ),
            alt_text=(
                "Broad pretraining leads to one shared checkpoint, which branches to frozen "
                "features, parameter adaptation, and task context."
            ),
            sources=[source],
            evidence=evidence,
            elements=elements,
            relationships=relationships,
            constraints=[
                LayoutConstraint(
                    kind="order",
                    targets=["broad-pretraining", "shared-checkpoint"],
                    axis="x",
                    strength="required",
                ),
                LayoutConstraint(
                    kind="align",
                    targets=["frozen-features", "parameter-adaptation", "task-context"],
                    axis="x",
                    strength="strong",
                ),
            ],
        )

    def review(
        self,
        project: TarsimProject,
        placement: Placement,
        variant: RenderVariant,
    ) -> ProposedEdit | None:
        plan = project.current_plan
        if plan is None:
            raise DesignerError("there is no current plan to review")
        undersized = next(
            (
                finding
                for finding in variant.findings
                if finding.status == FindingStatus.OPEN
                and finding.rule_id == "label-size"
                and finding.element_ids
            ),
            None,
        )
        if undersized is None:
            return None
        return ProposedEdit(
            figure_id=plan.figure_id,
            base_revision=plan.revision,
            change_kind="presentation",
            reason=(
                f"Increase {undersized.element_ids[0]} text to the publication profile target "
                f"after inspecting the {placement.value} preview."
            ),
            operations=[
                EditOperation(
                    op="replace",
                    path=f"/elements/{undersized.element_ids[0]}/style/font_size_css_px",
                    value=14,
                )
            ],
        )
