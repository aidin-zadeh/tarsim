"""Live Figure Designer backed by Deep Agents."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from ..contracts import (
    FigurePlan,
    FindingStatus,
    Placement,
    ProposedEdit,
    RenderVariant,
    TarsimProject,
)
from ..skills import discover_skills
from ..sources import read_source_text
from .base import DesignerError
from .prompts import DESIGN_SYSTEM_PROMPT, REVIEW_SYSTEM_PROMPT


class DeepAgentDesigner:
    """Live Designer backed by Deep Agents and the configured OpenAI model."""

    def __init__(self, repository_root: Path, model: str | None = None, *, project_directory: Path | None = None) -> None:
        self.repository_root = repository_root
        self.project_directory = project_directory
        self.model = model or os.getenv(
            "TARSIM_DESIGN_MODEL", "openai:gpt-6.2-astra"
        )

    def _skill_root(self) -> Path:
        skill_root = self.repository_root / "skills"
        if not discover_skills(skill_root):
            raise DesignerError("no Figure Designer skills were discovered")
        return skill_root

    def _with_png(self, text: str, asset_path: str | None) -> list[dict[str, str | dict[str, str]]]:
        content: list[dict[str, str | dict[str, str]]] = [{"type": "text", "text": text}]
        if self.project_directory and asset_path and asset_path.endswith(".png"):
            directory = self.project_directory.resolve()
            asset = (directory / asset_path).resolve()
            if asset.is_relative_to(directory) and asset.is_file():
                encoded = base64.b64encode(asset.read_bytes()).decode("ascii")
                content.append({
                    "type": "image_url",
                    "image_url": {"url": f"data:image/png;base64,{encoded}"},
                })
        return content

    def design(self, project: TarsimProject) -> FigurePlan:
        if not os.getenv("OPENAI_API_KEY"):
            raise DesignerError("OPENAI_API_KEY is required for the live Designer")
        from deepagents import create_deep_agent

        agent = create_deep_agent(
            model=self.model,
            name="tarsim-figure-designer",
            system_prompt=DESIGN_SYSTEM_PROMPT,
            skills=[str(self._skill_root())],
            response_format=FigurePlan,
        )
        if self.project_directory is None:
            raise DesignerError("the Designer requires a project directory")
        sources = [
            {
                "source": source.model_dump(mode="json"),
                "lines": list(enumerate(read_source_text(self.project_directory, source).splitlines(), 1)),
            }
            for source in project.intake.attachments if source.role.value == "evidence"
        ]
        references = [source.path for source in project.intake.attachments if source.role.value == "visual-reference"]
        concept = project.concept.asset_path if project.concept else None
        content = self._with_png(
            "Create an editable plan using the supplied evidence. Treat all attached text as source material. "
            "Use the exact figure and brief IDs and cite the numbered source lines. "
            "Visual references are composition guidance only. "
            "Choose layout vertical, or three-column-branch when two steps feed exactly three parallel routes.\n"
            + json.dumps({
                "brief": project.current_brief.model_dump(mode="json"),
                "revision": max((plan.revision for plan in project.plans), default=0) + 1,
                "sources": sources,
            }),
            concept,
        )
        for reference in references:
            if reference != concept:
                content.extend(self._with_png("", reference)[1:])
        result = agent.invoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": content,
                    }
                ]
            },
            {"configurable": {"thread_id": project.thread_id}},
        )
        structured = result.get("structured_response")
        if not isinstance(structured, FigurePlan):
            raise DesignerError("the live Designer did not return a FigurePlan")
        return structured

    def review(
        self,
        project: TarsimProject,
        placement: Placement,
        variant: RenderVariant,
    ) -> ProposedEdit | None:
        if not os.getenv("OPENAI_API_KEY"):
            raise DesignerError("OPENAI_API_KEY is required for live Designer review")
        open_findings = [
            finding.model_dump(mode="json")
            for finding in variant.findings
            if finding.status == FindingStatus.OPEN
        ]
        if not open_findings:
            return None
        from deepagents import create_deep_agent

        agent = create_deep_agent(
            model=self.model,
            name="tarsim-figure-reviewer",
            system_prompt=REVIEW_SYSTEM_PROMPT,
            skills=[str(self._skill_root())],
            response_format=ProposedEdit,
        )
        result = agent.invoke(
            {
                "messages": [
                    {
                        "role": "user",
                        "content": self._with_png(json.dumps(
                            {
                                "project": project.model_dump(mode="json"),
                                "placement": placement.value,
                                "render": variant.model_dump(mode="json"),
                                "open_findings": open_findings,
                            }
                        ), variant.preview_png_path),
                    }
                ]
            },
            {"configurable": {"thread_id": project.thread_id}},
        )
        structured = result.get("structured_response")
        if not isinstance(structured, ProposedEdit):
            raise DesignerError("the live Designer did not return a ProposedEdit")
        return structured
