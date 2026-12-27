from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree

import pytest
from PIL import Image

from p12_designer import DeterministicP12Designer, p12_request
from tarsim.contracts import LineRangeLocator, OutputFormat, Placement
from tarsim.layout import resolve_scene
from tarsim.render import measure_text
from tarsim.service import TarsimService, WorkflowError
from tarsim.sources import resolve_line_locator
from tarsim.workflow import PrototypeWorkflow
from tarsim.workflow.conversation import ProjectConversation, TurnRequest

WEB, NEWSLETTER = Placement.WEB_ARTICLE_INLINE, Placement.NEWSLETTER_BODY

EXPECTED_TEXT = {
    "query": ["Query: [√2 log 2, 0]", "dₖ = 2 · zero score bias", "All three sources allowed", "Scale by 1/√dₖ, then apply softmax"],
    "source-1": ["Source 1", "Key [1, 0] · Score log 2", "Weight 1/2 · Value [2, 0]"],
    "source-2": ["Source 2", "Key [0, 1] · Score 0", "Weight 1/4 · Value [0, 2]"],
    "source-3": ["Source 3", "Key [0, 0] · Score 0", "Weight 1/4 · Value [0, 0]"],
    "weighted-sum": ["Weighted sum", "[1, 1/2] · Value mix"],
}


def test_vertical_card_wraps_live_output_note_without_dropping_text(tmp_path: Path) -> None:
    designer = DeterministicP12Designer()
    service = TarsimService(Path(__file__).resolve().parents[1], tmp_path, designer=designer)
    project = service.create_project(p12_request())
    project = service.confirm_brief(project.project_id, "Test Author")
    plan = designer.design(project)
    note = (
        "The coordinates are aggregated value features, not vocabulary probabilities. "
        "Each coordinate is computed by summing the corresponding features across the "
        "allowed source values using their exact normalized attention weights."
    )
    plan.elements[-1].label = None
    plan.elements[-1].text = note
    card = resolve_scene(plan, WEB).objects[-1]

    assert len(card.text_runs) > 3
    assert " ".join(run.text for run in card.text_runs) == note
    assert card.text_runs[0].bold
    for run in card.text_runs:
        assert run.x + measure_text(run.text, run.font_size, bold=bool(run.bold)) <= (
            card.bounds.x + card.bounds.width - 16
        )
        assert run.y < card.bounds.y + card.bounds.height


def test_p12_exact_attention_through_newsletter_revision_and_export(tmp_path: Path) -> None:
    repository = Path(__file__).resolve().parents[1]
    service = TarsimService(repository, tmp_path / "projects", designer=DeterministicP12Designer())
    workflow = PrototypeWorkflow(service, tmp_path / "checkpoint.sqlite")
    chat = ProjectConversation(workflow)
    request = p12_request()
    project_id = service.create_project(request, project_id="p12-review").project_id

    def send(text: str, **options):
        return chat.send(project_id, TurnRequest(text=text, **options))

    assert send(request.prompt)["workflow"]["interrupt"]["kind"] == "confirm-intake"
    concept = send("Confirm brief")
    assert concept["messages"][-1]["concept_path"]
    draft = send("Adopt concept")["project"]
    plan = draft.current_plan
    assert plan is not None
    assert {element.id: element.evidence_ids for element in plan.elements} == {
        "query": ["inputs", "operator"],
        "source-1": ["inputs", "scores"],
        "source-2": ["inputs", "scores"],
        "source-3": ["inputs", "scores"],
        "weighted-sum": ["operator", "output", "features"],
    }
    directory = service.store.project_dir(project_id)
    for evidence in plan.evidence:
        assert isinstance(evidence.locator, LineRangeLocator)
        assert evidence.locator.excerpt in resolve_line_locator(directory, plan.sources, evidence.locator)
    assert all(item.calculation for item in plan.evidence if item.kind == "computation")
    # The √2 in the query cancels the √dₖ. The remaining scores are
    # integer multiples of log 2, so softmax can be evaluated exactly.
    keys = ((1, 0), (0, 1), (0, 0))
    values = ((2, 0), (0, 2), (0, 0))
    score_coefficients = tuple(sum(q * k for q, k in zip((1, 0), key, strict=True)) for key in keys)
    assert score_coefficients == (1, 0, 0)
    exponentials = tuple(2 ** score for score in score_coefficients)
    weights = tuple(Fraction(weight, sum(exponentials)) for weight in exponentials)
    assert weights == (Fraction(1, 2), Fraction(1, 4), Fraction(1, 4))
    assert tuple(sum(w * v for w, v in zip(weights, axis, strict=True)) for axis in zip(*values)) == (1, Fraction(1, 2))

    first_newsletter = draft.variants[NEWSLETTER].preview_png_path
    for placement in (WEB, NEWSLETTER):
        service.approve(project_id, placement, "Test Author")
    approved = service.load(project_id)
    chat = ProjectConversation(PrototypeWorkflow(service, workflow.database_path))
    revised = send("Put the weighted sum on its own line in the Newsletter body layout.")["project"]
    assert revised.current_plan == plan
    assert revised.current_brief_revision == draft.current_brief_revision + 1
    assert revised.current_brief.placement_detail_own_line == {NEWSLETTER: ["weighted-sum"]}
    assert revised.approvals == {WEB: approved.approvals[WEB]}
    assert revised.variants[WEB] == approved.variants[WEB]
    assert revised.variants[NEWSLETTER].preview_png_path != first_newsletter
    with pytest.raises(WorkflowError, match="requires approval"):
        service.export(project_id, NEWSLETTER, OutputFormat.PNG)
    stale = send("Approve", placement=NEWSLETTER, approve_preview=first_newsletter)
    assert "superseded" in stale["messages"][-1]["text"]

    for variant in (*draft.variants.values(), revised.variants[NEWSLETTER]):
        assert variant.scene.width == 360
        assert variant.renderer_id == "pillow"
        assert not variant.findings
        objects = variant.scene.objects
        assert {obj.element_id: [run.text for run in obj.text_runs] for obj in objects} == EXPECTED_TEXT
        assert [obj.element_id for obj in objects[1:4]] == ["source-1", "source-2", "source-3"]
        assert len({tuple(run.x for run in obj.text_runs) for obj in objects[1:4]}) == 1
        for obj in objects:
            for index, run in enumerate(obj.text_runs):
                bold = run.bold if run.bold is not None else index == 0
                assert run.x + measure_text(run.text, run.font_size, bold=bold) <= obj.bounds.x + obj.bounds.width
                assert obj.bounds.y < run.y < obj.bounds.y + obj.bounds.height
        label, detail = objects[-1].text_runs
        if variant == revised.variants[NEWSLETTER]:
            assert detail.y > label.y and detail.x == label.x
        else:
            assert detail.y == label.y
            assert detail.x > label.x + measure_text(label.text, label.font_size, bold=True)

    finished = send(
        "Approve", placement=NEWSLETTER, approve_preview=revised.variants[NEWSLETTER].preview_png_path,
    )
    assert finished["workflow"]["phase"] == "exported"
    final = service.load(project_id)
    assert {(asset.placement, asset.format) for asset in final.exports} == {
        (WEB, OutputFormat.SVG), (WEB, OutputFormat.PNG), (NEWSLETTER, OutputFormat.PNG),
    }
    for asset in final.exports:
        variant = revised.variants[asset.placement]
        exported = directory / asset.path
        if asset.format == OutputFormat.SVG:
            assert exported.read_bytes() == (directory / variant.preview_svg_path).read_bytes()
            root = ElementTree.parse(exported).getroot()
            assert [node.text for node in root.findall(".//{*}text")] == [
                text for lines in EXPECTED_TEXT.values() for text in lines
            ]
        else:
            assert exported.read_bytes() == (directory / variant.preview_png_path).read_bytes()
            with Image.open(exported) as image:
                image.load()
                assert image.width == 1200
        assert "aggregated value features" in (directory / asset.caption_path).read_text()
