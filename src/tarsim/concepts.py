"""Build renderable intake-concept instructions from confirmed contracts."""

from __future__ import annotations

from .contracts import AdapterCapabilityProfile, WorkingBrief


def build_concept_prompt(
    brief: WorkingBrief,
    capabilities: AdapterCapabilityProfile,
    source_backed_content: list[str],
) -> str:
    primitives = ", ".join(item.value for item in capabilities.primitives)
    effects = ", ".join(capabilities.supported_effects) or "none declared"
    unsupported = ", ".join(capabilities.unsupported_effects) or "none declared"
    content = "\n".join(f"- {item}" for item in source_backed_content)
    fonts = ", ".join(capabilities.text.font_families)
    return (
        "Create a visual concept for an editable technical figure.\n"
        f"Purpose: {brief.purpose}\n"
        f"Audience: {brief.audience}\n"
        f"Placement: {brief.placement.value}\n"
        f"Review width: {brief.presentation.review_width_css_px} CSS px\n"
        f"Planned adapter: {capabilities.adapter_id} ({capabilities.display_name})\n"
        f"Supported primitives: {primitives}\n"
        f"Supported effects: {effects}\n"
        f"Unsupported effects: {unsupported}\n"
        f"Available fonts: {fonts}\n"
        f"Editable LaTeX formulas: {'supported' if capabilities.text.math_text else 'unsupported'}\n"
        f"Aligned tables with evidence-linked cells: {'supported' if capabilities.table_layout else 'unsupported'}\n"
        "Use only supported primitives and effects. Keep typography, spacing, and density "
        "legible at the review width. Reserve space for exact labels or formulas; do not "
        "render approximate notation into the concept. Treat this as visual direction, not "
        "factual evidence.\n"
        "Source-backed content:\n"
        f"{content}"
    )
