"""LangGraph construction for the Tarsim author workflow."""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from ..service import TarsimService
from .nodes import WorkflowNodes
from .state import WorkflowState


def build_graph(service: TarsimService, checkpointer: Any):
    nodes = WorkflowNodes(service)
    builder = StateGraph(WorkflowState)
    builder.add_node("intake_review", nodes.intake_review)
    builder.add_node("prepare_concept", nodes.prepare_concept)
    builder.add_node("concept_review", nodes.concept_review)
    builder.add_node("design_and_render", nodes.design_and_render)
    builder.add_node("author_review", nodes.author_review)
    builder.add_node("finalize", nodes.finalize)
    builder.add_edge(START, "intake_review")
    builder.add_edge("intake_review", "prepare_concept")
    builder.add_edge("prepare_concept", "concept_review")
    builder.add_edge("concept_review", "design_and_render")
    builder.add_edge("design_and_render", "author_review")
    builder.add_edge("author_review", "finalize")
    builder.add_edge("finalize", END)
    return builder.compile(checkpointer=checkpointer)
