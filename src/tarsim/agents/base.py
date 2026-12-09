"""Shared Figure Designer interface."""

from __future__ import annotations

from typing import Protocol

from ..contracts import FigurePlan, Placement, ProposedEdit, RenderVariant, TarsimProject


class DesignerError(RuntimeError):
    pass


class FigureDesigner(Protocol):
    def design(self, project: TarsimProject) -> FigurePlan: ...

    def review(
        self,
        project: TarsimProject,
        placement: Placement,
        variant: RenderVariant,
    ) -> ProposedEdit | None: ...
