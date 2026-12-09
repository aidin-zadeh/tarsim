"""Start and resume the workflow with durable SQLite checkpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from ..service import TarsimService, WorkflowError
from .graph import build_graph


class PrototypeWorkflow:
    def __init__(self, service: TarsimService, database_path: Path) -> None:
        self.service = service
        self.database_path = database_path
        self.database_path.parent.mkdir(parents=True, exist_ok=True)

    def status(self, project_id: str) -> dict[str, Any] | None:
        project = self.service.load(project_id)
        config = {"configurable": {"thread_id": project.thread_id}}
        with SqliteSaver.from_conn_string(str(self.database_path)) as checkpointer:
            graph = build_graph(self.service, checkpointer)
            snapshot = graph.get_state(config)
            if not snapshot.values:
                return None
            return workflow_result({
                **snapshot.values,
                "__interrupt__": snapshot.interrupts,
                "can_retry": bool(snapshot.next and not snapshot.interrupts),
            })

    def retry(self, project_id: str) -> dict[str, Any]:
        project = self.service.load(project_id)
        config = {"configurable": {"thread_id": project.thread_id}}
        with SqliteSaver.from_conn_string(str(self.database_path)) as checkpointer:
            graph = build_graph(self.service, checkpointer)
            snapshot = graph.get_state(config)
            if not snapshot.next or snapshot.interrupts:
                raise WorkflowError("there is no failed workflow step to retry")
            return graph.invoke(None, config)

    def start(
        self,
        project_id: str,
        *,
        author: str,
        concept_provider: str = "reference",
        live_designer: bool = False,
    ) -> dict[str, Any]:
        project = self.service.load(project_id)
        config = {"configurable": {"thread_id": project.thread_id}}
        with SqliteSaver.from_conn_string(str(self.database_path)) as checkpointer:
            checkpointer.setup()
            graph = build_graph(self.service, checkpointer)
            return graph.invoke(
                {
                    "project_id": project_id,
                    "author": author,
                    "concept_provider": concept_provider,
                    "live_designer": live_designer,
                    "phase": "intake-proposed",
                },
                config,
            )

    def resume(self, project_id: str, decision: dict[str, Any]) -> dict[str, Any]:
        project = self.service.load(project_id)
        expected = decision.get("expected_previews")
        if expected is not None and expected != {
            placement.value: variant.preview_png_path
            for placement, variant in project.variants.items()
        }:
            raise WorkflowError("a preview changed; review the current renders before approval")
        config = {"configurable": {"thread_id": project.thread_id}}
        with SqliteSaver.from_conn_string(str(self.database_path)) as checkpointer:
            checkpointer.setup()
            graph = build_graph(self.service, checkpointer)
            return graph.invoke(Command(resume=decision), config)


def workflow_result(result: dict[str, Any]) -> dict[str, Any]:
    serialized = {key: value for key, value in result.items() if key != "__interrupt__"}
    interrupts = result.get("__interrupt__", ())
    if interrupts:
        serialized["interrupt"] = interrupts[0].value
    return serialized
