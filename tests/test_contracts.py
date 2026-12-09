from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import anyio
import httpx
import pytest
from pydantic import ValidationError

from tarsim.api import app
from tarsim.concepts import build_concept_prompt
from tarsim.contracts import (
    AdapterCapabilityProfile,
    ElementType,
    FigurePlan,
    OutputFormat,
    Placement,
    PresentationSettings,
    TextCapabilities,
    WorkingBrief,
)
from tarsim.sources import resolve_line_locator


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(name: str) -> dict[str, object]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_valid_plan_and_source_locator_resolve_real_p01_source() -> None:
    plan = FigurePlan.model_validate(load_fixture("valid_figure_plan.json"))
    evidence_id = plan.elements[0].evidence_ids[0]
    evidence = next(record for record in plan.evidence if record.id == evidence_id)
    locator = evidence.locator
    assert locator is not None and locator.kind == "line-range"

    excerpt = resolve_line_locator(ROOT, plan.sources, locator)

    assert "produces one shared checkpoint" in excerpt
    assert evidence_id == "shared-learning"


def test_malformed_plan_reports_dangling_endpoint() -> None:
    with pytest.raises(ValidationError, match="unknown endpoint"):
        FigurePlan.model_validate(load_fixture("malformed_figure_plan.json"))


def test_contract_api_accepts_valid_and_reports_malformed_plan() -> None:
    async def exercise_api() -> tuple[httpx.Response, httpx.Response]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            accepted = await client.post(
                "/api/v1/contracts/figure-plan/validate",
                json=load_fixture("valid_figure_plan.json"),
            )
            rejected = await client.post(
                "/api/v1/contracts/figure-plan/validate",
                json=load_fixture("malformed_figure_plan.json"),
            )
        return accepted, rejected

    accepted, rejected = anyio.run(exercise_api)

    assert accepted.status_code == 200
    assert accepted.json()["valid"] is True
    assert rejected.status_code == 422
    assert "unknown endpoint" in rejected.text


def test_concept_prompt_reads_adapter_capabilities() -> None:
    brief = WorkingBrief(
        figure_id="p01-pretraining-adaptation",
        revision=1,
        status="confirmed",
        purpose="Explain how one shared checkpoint supports several adaptation routes.",
        audience="Technical readers",
        placement=Placement.NEWSLETTER_BODY,
        source_ids=["p01-chapter"],
        presentation=PresentationSettings(output_formats=[OutputFormat.PNG]),
        confirmed_by="Aidin Zadeh",
        confirmed_at=datetime.now(UTC),
    )
    capabilities = AdapterCapabilityProfile(
        adapter_id="pillow-svg-scene",
        display_name="Pillow and SVG shared scene",
        output_formats=[OutputFormat.PNG, OutputFormat.SVG],
        primitives=[ElementType.SHAPE, ElementType.TEXT, ElementType.CONNECTOR],
        text=TextCapabilities(
            font_families=["Inter"], exact_line_breaks=True, math_text=False
        ),
        supported_effects=["solid-fill", "rounded-corners"],
        unsupported_effects=["mesh-gradient"],
        vector_output=True,
        raster_output=True,
    )

    prompt = build_concept_prompt(
        brief,
        capabilities,
        ["Broad pretraining produces a shared model for reuse."],
    )

    assert "pillow-svg-scene" in prompt
    assert "shape, text, connector" in prompt
    assert "360 CSS px" in prompt
    assert "mesh-gradient" in prompt
    assert "visual direction, not factual evidence" in prompt


def test_generated_json_schema_exposes_figure_contract() -> None:
    schema = FigurePlan.model_json_schema()

    assert schema["properties"]["schema_version"]["const"] == "tarsim.figure-plan.v1"
    assert "FigureElement" in schema["$defs"]
