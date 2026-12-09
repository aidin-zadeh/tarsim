"""Application nodes for the durable author workflow."""

from __future__ import annotations

from langgraph.types import interrupt

from ..contracts import OutputFormat, Placement
from ..service import TarsimService
from .state import WorkflowState


class WorkflowNodes:
    def __init__(self, service: TarsimService) -> None:
        self.service = service

    def intake_review(self, state: WorkflowState) -> WorkflowState:
        project = self.service.load(state["project_id"])
        decision = interrupt(
            {
                "kind": "confirm-intake",
                "message": "Confirm the proposed working brief before design.",
                "brief": project.current_brief.model_dump(mode="json"),
            }
        )
        if not decision.get("confirmed"):
            return {"phase": "intake-declined"}
        return {
            "phase": "intake-confirmed",
            "generate_concept": bool(decision.get("generate_concept", True)),
        }

    def prepare_concept(self, state: WorkflowState) -> WorkflowState:
        self.service.confirm_brief(state["project_id"], state["author"])
        self.service.generate_concept(
            state["project_id"],
            provider=state.get("concept_provider", "reference"),
            skip=not state.get("generate_concept", True),
        )
        return {"phase": "concept-ready"}

    def concept_review(self, state: WorkflowState) -> WorkflowState:
        project = self.service.load(state["project_id"])
        decision = interrupt(
            {
                "kind": "review-concept",
                "message": "Adopt, revise, or skip the proposed visual direction.",
                "concept": (
                    project.concept.model_dump(mode="json") if project.concept else None
                ),
            }
        )
        return {
            "phase": "concept-reviewed",
            "concept_adopted": bool(decision.get("adopted", False)),
        }

    def design_and_render(self, state: WorkflowState) -> WorkflowState:
        self.service.design(
            state["project_id"], live=state.get("live_designer", False)
        )
        self.service.render_and_repair(state["project_id"], live=state.get("live_designer", False))
        return {"phase": "author-review"}

    def author_review(self, state: WorkflowState) -> WorkflowState:
        project = self.service.load(state["project_id"])
        decision = interrupt(
            {
                "kind": "author-review",
                "message": "Review both publication variants and their findings.",
                "variants": {
                    placement.value: variant.model_dump(mode="json")
                    for placement, variant in project.variants.items()
                },
            }
        )
        return {
            "phase": "author-reviewed",
            "approved": bool(decision.get("approved")),
        }

    def finalize(self, state: WorkflowState) -> WorkflowState:
        if not state.get("approved"):
            return {"phase": "revision-requested"}
        project_id = state["project_id"]
        author = state["author"]
        project = self.service.load(project_id)
        for placement in (Placement.WEB_ARTICLE_INLINE, Placement.NEWSLETTER_BODY):
            if placement not in project.approvals:
                project = self.service.approve(project_id, placement, author)
        self.service.export(project_id, Placement.WEB_ARTICLE_INLINE, OutputFormat.SVG)
        self.service.export(project_id, Placement.WEB_ARTICLE_INLINE, OutputFormat.PNG)
        self.service.export(project_id, Placement.NEWSLETTER_BODY, OutputFormat.PNG)
        return {"phase": "exported"}
