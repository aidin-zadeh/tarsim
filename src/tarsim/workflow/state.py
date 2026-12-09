"""Persistent state carried between Tarsim workflow nodes."""

from typing import TypedDict


class WorkflowState(TypedDict, total=False):
    project_id: str
    author: str
    concept_provider: str
    live_designer: bool
    generate_concept: bool
    concept_adopted: bool
    approved: bool
    phase: str
