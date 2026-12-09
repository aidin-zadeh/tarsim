"""Deterministic geometry resolution from semantic FigurePlan objects."""

from __future__ import annotations

import textwrap
from .render import font_fingerprints, measure_text

from .contracts import (
    Bounds,
    FigureElement,
    FigurePlan,
    Placement,
    Point,
    ResolvedScene,
    SceneConnection,
    SceneObject,
    TextRun,
)


RENDERER_ID = "tarsim-layout"
RENDERER_VERSION = "0.2.0"
FONT_FAMILY = "DejaVu Sans"


def _ordered_elements(plan: FigurePlan) -> list[str]:
    element_ids = [element.id for element in plan.elements]
    incoming = {element_id: 0 for element_id in element_ids}
    outgoing: dict[str, list[str]] = {element_id: [] for element_id in element_ids}
    for relationship in plan.relationships:
        incoming[relationship.target_id] += 1
        outgoing[relationship.source_id].append(relationship.target_id)
    queue = [element_id for element_id in element_ids if incoming[element_id] == 0]
    ordered: list[str] = []
    while queue:
        current = queue.pop(0)
        ordered.append(current)
        for target in sorted(outgoing[current], key=element_ids.index):
            incoming[target] -= 1
            if incoming[target] == 0:
                queue.append(target)
    return ordered if len(ordered) == len(element_ids) else element_ids


def _text_runs(
    label: str | None,
    detail: str | None,
    bounds: Bounds,
    font_size: float | None,
) -> list[TextRun]:
    runs: list[TextRun] = []
    base_size = font_size or 14
    y = bounds.y + 27
    if label:
        for line in textwrap.wrap(label, width=30) or [label]:
            runs.append(
                TextRun(
                    text=line,
                    x=bounds.x + 16,
                    y=y,
                    font_family=FONT_FAMILY,
                    font_size=max(base_size, 14),
                )
            )
            y += 18
    if detail:
        y += 4
        for line in textwrap.wrap(detail, width=38)[:3]:
            runs.append(
                TextRun(
                    text=line,
                    x=bounds.x + 16,
                    y=y,
                    font_family=FONT_FAMILY,
                    font_size=base_size,
                )
            )
            y += 16
    return runs


def _wrap_pixels(text: str, width: float, size: float, *, bold: bool = False) -> list[str]:
    lines: list[str] = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}".strip()
        if line and measure_text(candidate, size, bold=bold) > width:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    return lines


def _editorial_runs(element: FigureElement, x: float, y: float, width: float) -> tuple[list[TextRun], float]:
    size = element.style.font_size_css_px or 14
    label_size = max(size, 14)
    baseline = y + 12 + label_size
    runs: list[TextRun] = []
    # All label lines use the same styling as the first line.
    for line in _wrap_pixels(element.label or "", width - 16, label_size, bold=True):
        runs.append(TextRun(text=line, x=x + 8, y=baseline, font_family=FONT_FAMILY, font_size=label_size, bold=True))
        baseline += label_size + 3
    for line in _wrap_pixels(element.text or "", width - 16, size):
        runs.append(TextRun(text=line, x=x + 8, y=baseline, font_family=FONT_FAMILY, font_size=size, bold=False))
        baseline += size + 3
    return runs, max(48, baseline - y + 4)


def _editorial_scene(plan: FigurePlan, placement: Placement, gap: float, first_route: str | None) -> ResolvedScene | None:
    ordered = _ordered_elements(plan)
    if len(ordered) != 5 or len(plan.relationships) != 4:
        return None
    root, checkpoint, *routes = ordered
    links = {(edge.source_id, edge.target_id) for edge in plan.relationships}
    if links != {(root, checkpoint), *((checkpoint, route) for route in routes)}:
        return None
    if first_route in routes:
        routes.remove(first_route)
        routes.insert(0, first_route)

    width, margin, gutter = 360.0, 16.0, 8.0
    inner_width = width - 2 * margin
    column_width = (inner_width - 2 * gutter) / 3
    elements = {element.id: element for element in plan.elements}
    heading = [
        TextRun(text=line, x=margin, y=margin + 30 + index * 34, font_family=FONT_FAMILY, font_size=30, bold=True)
        for index, line in enumerate(_wrap_pixels(plan.title, inner_width, 30, bold=True))
    ]
    y = heading[-1].y + 18 if heading else margin
    objects: list[SceneObject] = []
    bounds: dict[str, Bounds] = {}
    for row in ([root], [checkpoint], routes):
        card_width = inner_width if len(row) == 1 else column_width
        row_cards = []
        for index, element_id in enumerate(row):
            x = margin + index * (card_width + gutter)
            element = elements[element_id]
            runs, height = _editorial_runs(element, x, y, card_width)
            row_cards.append((x, element, runs, height))
        row_height = max(card[3] for card in row_cards)
        for x, element, runs, _ in row_cards:
            box = Bounds(x=x, y=y, width=card_width, height=row_height)
            bounds[element.id] = box
            objects.append(SceneObject(
                id=f"scene-{element.id}", element_id=element.id, type=element.type,
                bounds=box, text_runs=runs, style=element.style,
            ))
        y += row_height + gap

    connections = []
    for edge in plan.relationships:
        start, end = bounds[edge.source_id], bounds[edge.target_id]
        start_x = start.x + start.width / 2
        start_y = start.y + start.height
        end_x = end.x + end.width / 2
        midpoint = (start_y + end.y) / 2
        points = [Point(x=start_x, y=start_y)]
        if abs(start_x - end_x) > 0.01:
            points.extend([Point(x=start_x, y=midpoint), Point(x=end_x, y=midpoint)])
        points.append(Point(x=end_x, y=end.y))
        connections.append(SceneConnection(id=f"scene-{edge.id}", relationship_id=edge.id, points=points))
    return ResolvedScene(
        figure_id=plan.figure_id, plan_revision=plan.revision, placement=placement,
        width=width, height=y - gap + margin, background="#fbf8f0", heading=heading,
        objects=objects, connections=connections, renderer_id=RENDERER_ID,
        font_fingerprints=font_fingerprints(),
    )


def resolve_scene(
    plan: FigurePlan, placement: Placement, *, spacing: str = "comfortable",
    first_route: str | None = None,
) -> ResolvedScene:
    """Resolve a plan into placement-specific geometry without changing semantics."""

    gap = {"compact": 26.0, "comfortable": 34.0, "spacious": 50.0}[spacing]
    if plan.layout == "three-column-branch":
        editorial = _editorial_scene(plan, placement, gap, first_route)
        if editorial is None:
            raise ValueError("three-column-branch requires a two-step stem feeding exactly three branch cards")
        return editorial
    ordered = _ordered_elements(plan)
    element_map = {element.id: element for element in plan.elements}
    margin = 28.0
    card_width = 304.0
    card_height = 94.0
    width = 360.0

    objects: list[SceneObject] = []
    bounds_by_id: dict[str, Bounds] = {}
    for index, element_id in enumerate(ordered):
        element = element_map[element_id]
        bounds = Bounds(
            x=margin,
            y=margin + index * (card_height + gap),
            width=card_width,
            height=card_height,
        )
        bounds_by_id[element_id] = bounds
        objects.append(
            SceneObject(
                id=f"scene-{element.id}",
                element_id=element.id,
                type=element.type,
                bounds=bounds,
                text_runs=_text_runs(
                    element.label,
                    element.text,
                    bounds,
                    element.style.font_size_css_px,
                ),
                style=element.style,
            )
        )

    connections: list[SceneConnection] = []
    outgoing_count: dict[str, int] = {}
    for relationship in plan.relationships:
        outgoing_count[relationship.source_id] = outgoing_count.get(relationship.source_id, 0) + 1
    for relationship in plan.relationships:
        start = bounds_by_id[relationship.source_id]
        end = bounds_by_id[relationship.target_id]
        if outgoing_count[relationship.source_id] > 1:
            branch_x = margin - 12
            points = [
                Point(x=start.x + start.width / 2, y=start.y + start.height),
                Point(x=start.x + start.width / 2, y=start.y + start.height + 18),
                Point(x=branch_x, y=start.y + start.height + 18),
                Point(x=branch_x, y=end.y + end.height / 2),
                Point(x=end.x, y=end.y + end.height / 2),
            ]
        else:
            points = [
                Point(x=start.x + start.width / 2, y=start.y + start.height),
                Point(x=end.x + end.width / 2, y=end.y),
            ]
        connections.append(
            SceneConnection(
                id=f"scene-{relationship.id}",
                relationship_id=relationship.id,
                points=points,
            )
        )

    height = margin * 2 + len(objects) * card_height + max(0, len(objects) - 1) * gap
    return ResolvedScene(
        figure_id=plan.figure_id,
        plan_revision=plan.revision,
        placement=placement,
        width=width,
        height=height,
        objects=objects,
        connections=connections,
        renderer_id=RENDERER_ID,
        font_fingerprints=font_fingerprints(),
    )
