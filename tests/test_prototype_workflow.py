from __future__ import annotations

from pathlib import Path
from xml.etree import ElementTree

import pytest
from p01_designer import DeterministicP01Designer, create_p01
from PIL import Image

from tarsim.contracts import (
    EditOperation,
    EvidenceStatus,
    OutputFormat,
    Placement,
    ProposedEdit,
)
from tarsim.editing import EditConflictError
from tarsim.render import write_png_with_fallback
from tarsim.service import TarsimService, WorkflowError
from tarsim.skills import discover_skills
from tarsim.workflow import PrototypeWorkflow, workflow_result


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def prepare_project(service: TarsimService, project_id: str = "p01-test"):
    project = create_p01(service, project_id)
    project = service.generate_concept(project.project_id)
    project = service.confirm_brief(project.project_id, "Test Author")
    project = service.design(project.project_id)
    return service.render(project.project_id)


def test_unsupported_relationship_evidence_blocks_approval(tmp_path: Path) -> None:
    service = TarsimService(REPOSITORY_ROOT, tmp_path / "projects", designer=DeterministicP01Designer())
    project = prepare_project(service)
    plan = project.current_plan
    assert plan is not None
    relationship = plan.relationships[0]
    evidence = next(item for item in plan.evidence if item.id in relationship.evidence_ids)
    evidence.status = EvidenceStatus.NEEDS_SUPPORT
    service.store.save(project)

    project = service.render(project.project_id)
    placement = Placement.WEB_ARTICLE_INLINE
    assert any(
        finding.id == f"unsupported-evidence-{relationship.id}-{evidence.id}"
        for finding in project.variants[placement].findings
    )
    with pytest.raises(WorkflowError, match="resolve blocking findings"):
        service.approve(project.project_id, placement, "Test Author")


def test_placement_prompt_preserves_other_approval_and_exact_preview(tmp_path: Path) -> None:
    service = TarsimService(REPOSITORY_ROOT, tmp_path / "projects", designer=DeterministicP01Designer())
    project = prepare_project(service)
    web, newsletter = Placement.WEB_ARTICLE_INLINE, Placement.NEWSLETTER_BODY
    project = service.approve(project.project_id, web, "Test Author")
    project = service.approve(project.project_id, newsletter, "Test Author")
    old_revision = project.current_brief_revision
    revised = service.revise_placement(
        project.project_id, newsletter, "More space between cards",
        base_brief_revision=old_revision,
    )
    assert revised.current_brief_revision == old_revision + 1
    assert revised.current_plan == project.current_plan
    assert revised.approvals == {web: project.approvals[web]}
    assert revised.variants[web] == project.variants[web]
    assert revised.variants[newsletter].scene.height > project.variants[newsletter].scene.height
    with pytest.raises(WorkflowError, match="working brief changed"):
        service.revise_placement(
            project.project_id, newsletter, "Less space", base_brief_revision=old_revision,
        )

    project = service.export(project.project_id, web, OutputFormat.PNG)
    directory = service.store.project_dir(project.project_id)
    preview = directory / project.variants[web].preview_png_path
    assert preview.read_bytes() == (directory / project.exports[-1].path).read_bytes()
    preview.write_bytes(b"changed")
    with pytest.raises(WorkflowError, match="reviewed artifact changed"):
        service.export(project.project_id, web, OutputFormat.PNG)


def test_p01_end_to_end_persists_approves_and_exports(tmp_path: Path) -> None:
    service = TarsimService(REPOSITORY_ROOT, tmp_path / "projects", designer=DeterministicP01Designer())
    project = prepare_project(service)

    assert project.current_plan is not None
    assert {element.id for element in project.current_plan.elements} == {
        "broad-pretraining",
        "shared-checkpoint",
        "frozen-features",
        "parameter-adaptation",
        "task-context",
    }
    assert set(project.variants) == {
        Placement.WEB_ARTICLE_INLINE,
        Placement.NEWSLETTER_BODY,
    }
    web_scene = project.variants[Placement.WEB_ARTICLE_INLINE].scene
    branch_connections = [
        connection
        for connection in web_scene.connections
        if connection.relationship_id.startswith("checkpoint-to-")
    ]
    assert len(branch_connections) == 3
    route_cards = web_scene.objects[2:]
    assert len({card.bounds.y for card in route_cards}) == 1
    assert len({card.bounds.x for card in route_cards}) == 3
    assert {connection.points[-1].y for connection in branch_connections} == {route_cards[0].bounds.y}
    assert all(
        not [finding for finding in variant.findings if finding.severity.value.startswith("blocks")]
        for variant in project.variants.values()
    )

    project = service.approve(
        project.project_id, Placement.WEB_ARTICLE_INLINE, "Test Author"
    )
    project = service.approve(
        project.project_id, Placement.NEWSLETTER_BODY, "Test Author"
    )
    project = service.export(
        project.project_id, Placement.WEB_ARTICLE_INLINE, OutputFormat.SVG
    )
    project = service.export(
        project.project_id, Placement.WEB_ARTICLE_INLINE, OutputFormat.PNG
    )
    project = service.export(
        project.project_id, Placement.NEWSLETTER_BODY, OutputFormat.PNG
    )

    restored = service.load(project.project_id)
    assert len(restored.approvals) == 2
    assert len(restored.exports) == 3
    project_dir = service.store.project_dir(project.project_id)
    for artifact in restored.exports:
        assert (project_dir / artifact.path).is_file()
        assert (project_dir / artifact.caption_path).is_file()
        assert (project_dir / artifact.alt_text_path).is_file()
        if artifact.format == OutputFormat.PNG:
            with Image.open(project_dir / artifact.path) as image:
                assert image.width == 1200
        else:
            root = ElementTree.parse(project_dir / artifact.path).getroot()
            assert root.tag.endswith("svg")
            assert not root.findall(".//{http://www.w3.org/2000/svg}script")
            hrefs = [
                value
                for element in root.iter()
                for attribute, value in element.attrib.items()
                if attribute.endswith("href")
            ]
            assert not [href for href in hrefs if href.startswith(("http://", "https://"))]


def test_valid_draft_export_is_marked_without_approval(tmp_path: Path) -> None:
    service = TarsimService(REPOSITORY_ROOT, tmp_path / "projects", designer=DeterministicP01Designer())
    project = prepare_project(service, "p01-draft")

    project = service.export(
        project.project_id,
        Placement.WEB_ARTICLE_INLINE,
        OutputFormat.SVG,
        draft=True,
    )

    artifact = project.exports[-1]
    exported = service.store.project_dir(project.project_id) / artifact.path
    assert artifact.status == "draft"
    assert "DRAFT — REVIEW PENDING" in exported.read_text(encoding="utf-8")


def test_content_edit_advances_revision_and_invalidates_approvals(tmp_path: Path) -> None:
    service = TarsimService(REPOSITORY_ROOT, tmp_path / "projects", designer=DeterministicP01Designer())
    project = prepare_project(service, "p01-edit")
    project = service.approve(
        project.project_id, Placement.WEB_ARTICLE_INLINE, "Test Author"
    )
    plan = project.current_plan
    assert plan is not None
    edit = ProposedEdit(
        figure_id=plan.figure_id,
        base_revision=plan.revision,
        change_kind="content",
        reason="Use the author's preferred label.",
        operations=[
            EditOperation(
                op="replace",
                path="/elements/task-context/label",
                value="Context and examples",
            )
        ],
    )

    revised = service.apply_edit(project.project_id, edit)

    assert revised.current_plan_revision == plan.revision + 1
    assert revised.approvals == {}
    assert revised.variants == {}
    with pytest.raises(EditConflictError, match="current revision"):
        service.apply_edit(project.project_id, edit)


class RecordingFallback:
    def __init__(self) -> None:
        self.called = False

    def render(self, svg: str, output: Path, width: int) -> None:
        self.called = True
        output.write_bytes(b"fallback")


def test_unsupported_pillow_effect_routes_to_chromium_fallback(tmp_path: Path) -> None:
    service = TarsimService(REPOSITORY_ROOT, tmp_path / "projects", designer=DeterministicP01Designer())
    project = prepare_project(service, "p01-fallback")
    plan = project.current_plan
    assert plan is not None
    variant = project.variants[Placement.WEB_ARTICLE_INLINE]
    fallback = RecordingFallback()
    output = tmp_path / "fallback.png"

    adapter = write_png_with_fallback(
        variant.scene,
        plan,
        output,
        target_width=1200,
        required_effects={"mesh-gradient"},
        fallback=fallback,
    )

    assert adapter == "chromium"
    assert fallback.called is True
    assert output.read_bytes() == b"fallback"


def test_designer_repairs_rendered_label_finding_within_budget(tmp_path: Path) -> None:
    service = TarsimService(REPOSITORY_ROOT, tmp_path / "projects", designer=DeterministicP01Designer())
    project = prepare_project(service, "p01-repair")
    plan = project.current_plan
    assert plan is not None
    undersized = ProposedEdit(
        figure_id=plan.figure_id,
        base_revision=plan.revision,
        change_kind="presentation",
        reason="Deliberately introduce a publication-size issue.",
        operations=[
            EditOperation(
                op="replace",
                path="/elements/task-context/style/font_size_css_px",
                value=10,
            )
        ],
    )
    service.apply_edit(project.project_id, undersized)

    repaired = service.render_and_repair(project.project_id)

    assert repaired.current_plan_revision == plan.revision + 2
    assert repaired.repair_attempts[-1].outcome == "resolved"
    assert repaired.repair_attempts[-1].attempt == 1
    assert all(
        not [finding for finding in variant.findings if finding.status.value == "open"]
        for variant in repaired.variants.values()
    )


def test_langgraph_workflow_pauses_resumes_and_exports(tmp_path: Path) -> None:
    service = TarsimService(REPOSITORY_ROOT, tmp_path / "projects", designer=DeterministicP01Designer())
    project = create_p01(service, "p01-workflow")
    workflow = PrototypeWorkflow(service, tmp_path / "workflow.sqlite")

    first = workflow_result(
        workflow.start(project.project_id, author="Test Author")
    )
    assert first["interrupt"]["kind"] == "confirm-intake"

    service = TarsimService(REPOSITORY_ROOT, tmp_path / "projects", designer=DeterministicP01Designer())
    workflow = PrototypeWorkflow(service, tmp_path / "workflow.sqlite")

    second = workflow_result(
        workflow.resume(
            project.project_id,
            {"confirmed": True, "generate_concept": True},
        )
    )
    assert second["interrupt"]["kind"] == "review-concept"

    third = workflow_result(
        workflow.resume(project.project_id, {"adopted": True})
    )
    assert third["interrupt"]["kind"] == "author-review"

    final = workflow_result(
        workflow.resume(project.project_id, {"approved": True})
    )
    assert final["phase"] == "exported"
    restored = service.load(project.project_id)
    assert len(restored.exports) == 3


def test_skill_discovery_reads_edits_on_the_next_run(tmp_path: Path) -> None:
    skill_dir = tmp_path / "skills" / "figure-style"
    skill_dir.mkdir(parents=True)
    skill = skill_dir / "SKILL.md"
    skill.write_text(
        "---\nname: figure-style\ndescription: Prefer direct labels.\n---\n",
        encoding="utf-8",
    )
    first = discover_skills(tmp_path / "skills")

    skill.write_text(
        "---\nname: figure-style\ndescription: Prefer short direct labels.\n---\n",
        encoding="utf-8",
    )
    second = discover_skills(tmp_path / "skills")

    assert first[0].description == "Prefer direct labels."
    assert second[0].description == "Prefer short direct labels."
