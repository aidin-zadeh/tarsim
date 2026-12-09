"""Deterministic review checks for evidence, geometry, and publication safety."""

from __future__ import annotations

from .contracts import (
    EvidenceStatus,
    FindingSeverity,
    FigurePlan,
    RenderVariant,
    ReviewFinding,
)


def _overlaps(first: tuple[float, float, float, float], second: tuple[float, float, float, float]) -> bool:
    return not (
        first[2] <= second[0]
        or second[2] <= first[0]
        or first[3] <= second[1]
        or second[3] <= first[1]
    )


def review_variant(plan: FigurePlan, variant: RenderVariant) -> list[ReviewFinding]:
    findings: list[ReviewFinding] = []
    evidence_map = {item.id: item for item in plan.evidence}
    for element in plan.elements:
        if not element.evidence_ids and element.semantic_role not in {"decoration", "layout"}:
            findings.append(
                ReviewFinding(
                    id=f"missing-evidence-{element.id}",
                    rule_id="evidence-coverage",
                    severity=FindingSeverity.BLOCKS_FINAL_EXPORT,
                    message=f"Element {element.id!r} has no evidence or visible qualifier.",
                    element_ids=[element.id],
                )
            )
        for evidence_id in element.evidence_ids:
            evidence = evidence_map[evidence_id]
            if evidence.status == EvidenceStatus.NEEDS_SUPPORT:
                findings.append(
                    ReviewFinding(
                        id=f"unsupported-{element.id}",
                        rule_id="evidence-coverage",
                        severity=FindingSeverity.BLOCKS_FINAL_EXPORT,
                        message=f"Element {element.id!r} relies on unsupported evidence.",
                        element_ids=[element.id],
                        evidence_ids=[evidence_id],
                    )
                )
    for relationship in plan.relationships:
        if not relationship.evidence_ids:
            findings.append(
                ReviewFinding(
                    id=f"missing-evidence-{relationship.id}",
                    rule_id="relationship-evidence",
                    severity=FindingSeverity.BLOCKS_FINAL_EXPORT,
                    message=f"Relationship {relationship.id!r} has no evidence.",
                    evidence_ids=[],
                )
            )
        for evidence_id in relationship.evidence_ids:
            if evidence_map[evidence_id].status == EvidenceStatus.NEEDS_SUPPORT:
                findings.append(
                    ReviewFinding(
                        id=f"unsupported-evidence-{relationship.id}-{evidence_id}",
                        rule_id="relationship-evidence",
                        severity=FindingSeverity.BLOCKS_FINAL_EXPORT,
                        message=f"Relationship {relationship.id!r} relies on unsupported evidence.",
                        evidence_ids=[evidence_id],
                    )
                )

    for item in variant.scene.objects:
        bounds = item.bounds
        if (
            bounds.x < 0
            or bounds.y < 0
            or bounds.x + bounds.width > variant.scene.width
            or bounds.y + bounds.height > variant.scene.height
        ):
            findings.append(
                ReviewFinding(
                    id=f"out-of-bounds-{item.element_id}",
                    rule_id="geometry-bounds",
                    severity=FindingSeverity.BLOCKS_ALL_EXPORT,
                    message=f"Element {item.element_id!r} is outside the publication bounds.",
                    element_ids=[item.element_id],
                )
            )
        if any(run.font_size < 14 for run in item.text_runs):
            findings.append(
                ReviewFinding(
                    id=f"label-size-{item.element_id}",
                    rule_id="label-size",
                    severity=FindingSeverity.ADVISORY,
                    message=f"Element {item.element_id!r} contains text below the 14 CSS px target.",
                    element_ids=[item.element_id],
                )
            )

    objects = variant.scene.objects
    for index, first in enumerate(objects):
        first_box = (
            first.bounds.x,
            first.bounds.y,
            first.bounds.x + first.bounds.width,
            first.bounds.y + first.bounds.height,
        )
        for second in objects[index + 1 :]:
            second_box = (
                second.bounds.x,
                second.bounds.y,
                second.bounds.x + second.bounds.width,
                second.bounds.y + second.bounds.height,
            )
            if _overlaps(first_box, second_box):
                findings.append(
                    ReviewFinding(
                        id=f"overlap-{first.element_id}-{second.element_id}",
                        rule_id="geometry-overlap",
                        severity=FindingSeverity.BLOCKS_ALL_EXPORT,
                        message=f"Elements {first.element_id!r} and {second.element_id!r} overlap.",
                        element_ids=[first.element_id, second.element_id],
                    )
                )
    return findings
