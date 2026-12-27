import json
from pathlib import Path

import deepagents
import pytest

from p12_designer import DeterministicP12Designer, p12_request
from tarsim.agents.base import DesignerError
from tarsim.contracts import AttachmentRole, FigureProposal
from tarsim.service import TarsimService


@pytest.mark.parametrize("target", ["evidence", "visual-reference", "invented-source"])
def test_live_proposal_binds_only_canonical_evidence(tmp_path: Path, monkeypatch, target: str) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    service = TarsimService(Path(__file__).resolve().parents[1], tmp_path)
    project = service.create_project(p12_request())
    project = service.confirm_brief(project.project_id, "Test Author")
    project = service.generate_concept(project.project_id)
    evidence_source = next(item for item in project.intake.attachments if item.role == AttachmentRole.EVIDENCE)
    reference = next(item for item in project.intake.attachments if item.role == AttachmentRole.VISUAL_REFERENCE)
    draft = DeterministicP12Designer().design(project)
    requested_id = {"evidence": evidence_source.id, "visual-reference": reference.id}.get(target, target)

    class FakeAgent:
        def invoke(self, request, config):
            message = request["messages"][0]["content"]
            instructions, payload = message[0]["text"].split("\n", 1)
            data = json.loads(payload)
            assert "copy source_id exactly" in instructions
            assert "source_ids" not in data["brief"]
            assert [item["source_id"] for item in data["evidence_sources"]] == [evidence_source.id]
            assert "path" not in data["evidence_sources"][0]
            assert any(part["type"] == "image_url" for part in message[1:])
            proposal = draft.model_dump(include=FigureProposal.model_fields.keys())
            proposal["evidence"][0]["locator"]["source_id"] = requested_id
            return {"structured_response": FigureProposal.model_validate(proposal)}

    def create_agent(**kwargs):
        assert kwargs["response_format"] is FigureProposal
        assert "sources" not in FigureProposal.model_fields
        assert "figure_id" not in FigureProposal.model_fields
        return FakeAgent()

    monkeypatch.setattr(deepagents, "create_deep_agent", create_agent)
    if target != "evidence":
        with pytest.raises(DesignerError, match="outside the attached evidence"):
            service.design(project.project_id, live=True)
        assert service.load(project.project_id).current_plan is None
    else:
        saved = service.design(project.project_id, live=True).current_plan
        assert saved == draft
        assert saved.sources == [evidence_source]
