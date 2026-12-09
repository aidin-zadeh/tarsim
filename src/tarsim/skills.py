"""Discover Agent Skills from disk on every Designer run."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field


class SkillMetadata(BaseModel):
    model_config = ConfigDict(extra="allow")

    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    path: Path


def discover_skills(root: Path) -> list[SkillMetadata]:
    skills: list[SkillMetadata] = []
    for path in sorted(root.glob("*/SKILL.md")):
        text = path.read_text(encoding="utf-8")
        if not text.startswith("---\n"):
            continue
        _, frontmatter, _ = text.split("---", 2)
        data = yaml.safe_load(frontmatter)
        if not isinstance(data, dict):
            continue
        skills.append(SkillMetadata.model_validate({**data, "path": path}))
    return skills
