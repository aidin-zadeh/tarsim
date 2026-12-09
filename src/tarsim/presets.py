"""Publication preset loading and deterministic intake precedence."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

from .contracts import OutputFormat, Placement, PresentationSettings


class PresetModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LabelSizeCheck(PresetModel):
    minimum_css_px: float = Field(gt=0)
    severity: str


class PresetChecks(PresetModel):
    preview_width_css_px: int = Field(ge=240)
    label_size: LabelSizeCheck


class PresetProfile(PresetModel):
    formats: list[OutputFormat] = Field(min_length=1)


class PublicationPreset(PresetModel):
    id: str
    defaults: dict[str, Any]
    checks: PresetChecks
    profiles: dict[Placement, PresetProfile]

    def presentation_for(
        self,
        placement: Placement,
        *,
        orientation: str = "adaptive",
    ) -> PresentationSettings:
        profile = self.profiles[placement]
        return PresentationSettings(
            orientation=orientation,
            review_width_css_px=self.checks.preview_width_css_px,
            export_width_px=int(self.defaults["export_width_px"]),
            output_formats=profile.formats,
            label_style=self.defaults["labels"],
        )


def load_preset(path: Path) -> PublicationPreset:
    return PublicationPreset.model_validate(
        yaml.safe_load(path.read_text(encoding="utf-8"))
    )


def default_preset(project_root: Path) -> PublicationPreset:
    return load_preset(project_root / "presets" / "web-articles-and-newsletters.yaml")
