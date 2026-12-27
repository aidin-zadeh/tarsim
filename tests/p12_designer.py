"""Scripted Designer for the P12 acceptance trial."""

import base64
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from tarsim.agents.base import DesignerError
from tarsim.contracts import (
    ElementStyle,
    ElementType,
    EvidenceKind,
    EvidenceRecord,
    EvidenceStatus,
    FigureElement,
    FigurePlan,
    LineRangeLocator,
    TarsimProject,
)
from tarsim.projects import ProjectRequest


def p12_request(*, latex: bool = False, table: bool = False) -> ProjectRequest:
    source = Path(__file__).parent / "fixtures" / "p12" / "p12-source.md"
    sketch = Image.new("RGB", (360, 220), "#fbf8f0")
    draw = ImageDraw.Draw(sketch)
    for y, label in enumerate(("Query and assumptions", "Source row", "Source row", "Source row", "Weighted sum")):
        top = 10 + 42 * y
        draw.rounded_rectangle((16, top, 344, top + 32), radius=6, fill="#e4f0e8")
        draw.text((28, top + 9), label, fill="#172e2b")
    image = BytesIO()
    sketch.save(image, format="PNG")
    request = ProjectRequest(
        title="Scaled dot-product attention",
        prompt=(
            "Show the one-query worked example in P12 §4.2. Reserve space for the query, "
            "three aligned source cards, and an output card labeled Weighted sum with the short result "
            "beside its label. Keep each key, scaled score, weight and value together in its source card. "
            "Arrange the cards in reading order from query to Source 1, Source 2, Source 3 and Weighted sum, "
            "then explain the output coordinates in a short note. Use no connector arrows between cards. "
            "Use exact notation from the passage with Unicode symbols and fractions such as 1/2. "
            "Show the key dimension, bias, allowed sources, and explain that the output coordinates are "
            "aggregated value features. Use at most three short detail lines per card for a 360 px display. "
            "Record the exact score, softmax and weighted-sum calculations in the linked evidence."
        ),
        source_text=source.read_text(encoding="utf-8"),
        reference_image=base64.b64encode(image.getvalue()).decode("ascii"),
    )
    if latex:
        request.prompt = (
            "Design the one-query P12 §4.2 worked example from the attached passage. Use exactly seven vertical "
            "cards in this order: Query, Scaled scores, Source 1, Source 2, Source 3, Weighted values, Weighted sum. "
            "Each card must be one element with one latex field, a short label and optional prose. Do not split "
            "a card into separate elements. Use no connections. On Query write q with its full radical in LaTeX "
            "and give the key dimension, zero bias and allowed-source assumption in short prose. On Scaled scores "
            "write the zero-bias rule as a stacked fraction with a radical denominator, and mention softmax "
            "in prose. In each source card put the key, score, weight and value on the same short math line "
            "using indexed k, s, a and v, with a stacked fraction for the weight (use \\tfrac). "
            "Put the three weighted value terms on Weighted values. On Weighted sum set inline_detail, give "
            "the exact two-coordinate output vector with the fraction stacked, and explain in prose that its "
            "coordinates are aggregated value features. Use natural log notation \\ln 2, no TeX delimiters, "
            "and short expressions within a 272 px content width. Record the exact calculations as evidence."
        )
    if table:
        request.prompt = (
            "Design the P12 §4.2 worked example from the attached chapter passage. Use the reference image "
            "for visual direction: a warm editorial background, query and score rule above a compact table, "
            "then the weighted value terms and output below. Title the figure Scaled dot-product attention. "
            "Use the vertical layout and its table field after the Scaled scores element. The table has five "
            "columns labeled Source, Key, Score, Weight and Value, in that order. Emphasize the Weight column. "
            "Use three data rows, numbered 1, 2 and 3. Use separate evidence-linked elements as table cells. "
            "Keep math cells to bare LaTeX with brackets around vectors, natural log \\ln 2, stacked weights "
            "using \\tfrac, and no repeated labels such as k_1= within the cells. "
            "Show the query with the radical, two-dimensional keys, zero bias, and all three sources allowed. "
            "Use the zero-bias score rule s_i = q k_i^T divided by sqrt(d_k) in a stacked fraction. "
            "Keep the score and weighted values labels brief. Show the exact three weighted sums as the "
            "Weighted values formula, then put the exact output beside the label Weighted sum using "
            "style.inline_detail. Explain in a short line that the coordinates are aggregated value features. "
            "Use dark green with light text on the Weighted sum card, and no arrows between elements. "
            "Record the exact score, softmax, and weighted sum calculations as evidence."
        )
    return request


class DeterministicP12Designer:
    def design(self, project: TarsimProject) -> FigurePlan:
        brief = project.current_brief
        if brief.status != "confirmed":
            raise DesignerError("the working brief must be confirmed before design")
        source = next(item for item in project.intake.attachments if item.id == "source")
        evidence = [
            EvidenceRecord(
                id=evidence_id, kind=kind, statement=statement,
                status=EvidenceStatus.LOCATED,
                locator=LineRangeLocator(source_id=source.id, start_line=line, end_line=line, excerpt=excerpt),
                calculation=calculation,
            )
            for evidence_id, kind, statement, line, excerpt, calculation in (
                ("operator", EvidenceKind.FACT, "Scale scores, normalize over allowed sources, and mix values.",
                 3, "S = QKᵀ/√dₖ + B", None),
                ("inputs", EvidenceKind.FACT, "One two-dimensional query uses three allowed sources with zero bias.",
                 5, "with all three sources allowed and zero bias", None),
                ("scores", EvidenceKind.COMPUTATION, "The scores and weights are exact.",
                 5, r"$[\log2,0,0]$", "Cancel √2, exponentiate [log 2, 0, 0], then divide [2, 1, 1] by 4."),
                ("output", EvidenceKind.COMPUTATION, "The weighted sum is [1, 1/2].",
                 5, "$[1,1/2]$", "1/2 × [2, 0] + 1/4 × [0, 2] + 1/4 × [0, 0] = [1, 1/2]."),
                ("features", EvidenceKind.FACT, "Output coordinates are aggregated value features.",
                 7, "aggregated value features", None),
            )
        ]
        style = ElementStyle(fill="#e4f0e8", stroke="#90a99a", text_color="#172e2b")
        elements = [
            FigureElement(
                id="query", type=ElementType.SHAPE, semantic_role="input", label="Query: [√2 log 2, 0]",
                text="dₖ = 2 · zero score bias\nAll three sources allowed\nScale by 1/√dₖ, then apply softmax",
                evidence_ids=["inputs", "operator"], style=style,
            ),
            *[
                FigureElement(
                    id=f"source-{index}", type=ElementType.SHAPE, semantic_role="source-row",
                    label=f"Source {index}",
                    text=f"Key {key} · Score {score}\nWeight {weight} · Value {value}",
                    evidence_ids=["inputs", "scores"], style=style,
                )
                for index, (key, score, weight, value) in enumerate((
                    ("[1, 0]", "log 2", "1/2", "[2, 0]"),
                    ("[0, 1]", "0", "1/4", "[0, 2]"),
                    ("[0, 0]", "0", "1/4", "[0, 0]"),
                ), start=1)
            ],
            FigureElement(
                id="weighted-sum", type=ElementType.SHAPE, semantic_role="output",
                label="Weighted sum", text="[1, 1/2] · Value mix",
                evidence_ids=["operator", "output", "features"],
                style=ElementStyle(fill="#183f35", stroke="#183f35", text_color="#fffdf8", inline_detail=True),
            ),
        ]
        return FigurePlan(
            figure_id=brief.figure_id, revision=max((plan.revision for plan in project.plans), default=0) + 1,
            brief_revision=brief.revision, title="Scaled dot-product attention",
            caption="P12 §4.2. The weighted sum [1, 1/2] contains aggregated value features.",
            alt_text="Three sources have scores log 2, 0, 0 and weights 1/2, 1/4, 1/4. Their weighted value sum is [1, 1/2].",
            sources=[source], evidence=evidence, elements=elements,
        )

    def review(self, project, placement, variant):
        return None
