from pathlib import Path
from xml.etree import ElementTree

import pytest
from PIL import Image

from p12_designer import DeterministicP12Designer, p12_request
from tarsim.contracts import Placement
from tarsim.math_typesetting import MathTypesettingError, typeset
from tarsim.render import ChromiumRasterizer
from tarsim.service import TarsimService, WorkflowError
from tarsim.workflow import PrototypeWorkflow
from tarsim.workflow.conversation import ProjectConversation, TurnRequest

ROOT = Path(__file__).resolve().parents[1]
WEB, NEWSLETTER = Placement.WEB_ARTICLE_INLINE, Placement.NEWSLETTER_BODY
FORMULA = r"[1,\tfrac{1}{2}]"


class TypesetP12Designer(DeterministicP12Designer):
    def design(self, project):
        plan = super().design(project)
        plan.elements[0].latex = r"q=[\sqrt{2}\,\ln 2,0]"
        plan.elements[-1].text = "Aggregated value features"
        plan.elements[-1].latex = FORMULA
        return plan


def test_latex_uses_only_local_vector_geometry() -> None:
    script = ROOT / "web" / "typeset.cjs"
    view_box, paths = typeset(r"s_i=\frac{q\,k_i^{\mathsf T}}{\sqrt{d_k}}", script)
    assert view_box[1] < 0
    assert any(path.d.startswith("M") and "h-" in path.d for path in paths)
    for bad in (r"\frac{1}{", r"\href{https://example.invalid/}{x}", r"\require{html}x"):
        with pytest.raises(MathTypesettingError):
            typeset(bad, script)


def test_formula_revision_and_confirmed_edit_use_the_shared_scene(tmp_path, monkeypatch) -> None:
    def rasterize(_self, svg, output, width):
        assert ElementTree.fromstring(svg).find(".//{*}svg/{*}path") is not None
        Image.new("RGB", (width, 200), "#fff").save(output)

    monkeypatch.setattr(ChromiumRasterizer, "render", rasterize)
    service = TarsimService(ROOT, tmp_path / "projects", designer=TypesetP12Designer())
    request = p12_request(latex=True)
    project_id = service.create_project(request).project_id
    chat = ProjectConversation(PrototypeWorkflow(service, tmp_path / "checkpoint.sqlite"))

    def send(text, **kwargs):
        return chat.send(project_id, TurnRequest(text=text, **kwargs))["project"]

    send(request.prompt)
    send("Confirm brief")
    draft = send("Adopt concept")
    for placement in (WEB, NEWSLETTER):
        service.approve(project_id, placement, "Verifier")
    approved = service.load(project_id)
    revised = send("Put the weighted sum on its own line in the Newsletter body.")
    assert revised.current_plan == draft.current_plan
    assert revised.approvals == {WEB: approved.approvals[WEB]}
    assert revised.variants[WEB] == approved.variants[WEB]
    previous = approved.variants[NEWSLETTER].scene.objects[-1]
    current = revised.variants[NEWSLETTER].scene.objects[-1]
    assert previous.math_run.paths == current.math_run.paths
    assert previous.math_run.view_box == current.math_run.view_box
    assert previous.math_run.bounds.x > current.math_run.bounds.x
    assert current.math_run.bounds.y > current.text_runs[0].y
    assert current.text_runs[1].y > current.math_run.bounds.y + current.math_run.bounds.height

    preview = revised.variants[NEWSLETTER].preview_png_path
    with pytest.raises(WorkflowError, match="superseded"):
        service.edit_formula(project_id, NEWSLETTER, "weighted-sum", FORMULA, "earlier.png")
    with pytest.raises(MathTypesettingError):
        service.edit_formula(project_id, NEWSLETTER, "weighted-sum", r"\frac{1}{", preview)
    assert service.load(project_id).current_plan == revised.current_plan
    assert service.load(project_id).approvals == revised.approvals

    replacement = r"\left[1,\frac{1}{2}\right]"
    updated = send("Apply checked LaTeX.", placement=NEWSLETTER, formula_edit={
        "element_id": "weighted-sum", "latex": replacement, "expected_preview": preview,
    })
    assert updated.current_plan.revision == draft.current_plan.revision + 1
    assert updated.current_plan.elements[-1].latex == replacement
    assert updated.current_plan.elements[-1].evidence_ids == draft.current_plan.elements[-1].evidence_ids
    assert updated.approvals == {}
    assert updated.variants[NEWSLETTER].scene.objects[-1].math_run.accessible_label == replacement
