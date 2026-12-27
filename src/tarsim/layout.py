"""Deterministic geometry resolution from semantic FigurePlan objects."""

from __future__ import annotations

from pathlib import Path

from .math_typesetting import MathTypesettingError, typeset
from .render import font_fingerprints, measure_text

from .contracts import (
    Bounds,
    FigureElement,
    FigurePlan,
    FigureTable,
    MathRun,
    Placement,
    Point,
    ResolvedScene,
    ResolvedTable,
    SceneConnection,
    SceneObject,
    TextRun,
)


RENDERER_ID = "tarsim-layout"
RENDERER_VERSION = "0.5.0"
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
    *,
    inline_detail: bool = False,
) -> list[TextRun]:
    runs: list[TextRun] = []
    base_size = font_size or 14
    label_size = max(base_size, 14)
    available_width = bounds.width - 32
    y = bounds.y + max(27, label_size + 10)
    if inline_detail and label and detail and len(detail.splitlines()) == 1:
        offset = measure_text(label, label_size, bold=True) + 10
        if offset + measure_text(detail, base_size) <= available_width:
            x = bounds.x + 16
            return [
                TextRun(text=label, x=x, y=y, font_family=FONT_FAMILY, font_size=label_size, bold=True),
                TextRun(text=detail, x=x + offset, y=y, font_family=FONT_FAMILY, font_size=base_size, bold=False),
            ]
    if label:
        label_lines = _wrap_pixels(label, available_width, label_size, bold=True)
        for index, line in enumerate(label_lines):
            runs.append(
                TextRun(
                    text=line,
                    x=bounds.x + 16,
                    y=y,
                    font_family=FONT_FAMILY,
                    font_size=label_size,
                    bold=index == 0,
                )
            )
            y += max(18, label_size + 3)
    if detail:
        y += 4
        for paragraph in detail.splitlines():
            # The first detail run is the heading when a card has no label.
            # Measure that paragraph in bold so the heading fits at render time.
            for line in _wrap_pixels(paragraph, available_width, base_size, bold=not runs):
                runs.append(TextRun(
                    text=line, x=bounds.x + 16, y=y, font_family=FONT_FAMILY,
                    font_size=base_size, bold=not runs,
                ))
                y += max(16, base_size + 2)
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


def _formula_card(
    element: FigureElement, bounds: Bounds, script: Path, inline: bool,
) -> tuple[list[TextRun], MathRun]:
    label = _text_runs(element.label, None, bounds, element.style.font_size_css_px)
    assert element.latex is not None
    try:
        view_box, paths = typeset(element.latex, script)
    except MathTypesettingError as error:
        raise MathTypesettingError(f"{element.label or element.id}: {error}") from error
    _, top, natural_width, natural_height = view_box
    available_width = bounds.width - 32
    x = bounds.x + 16
    scale = min(0.018, available_width / natural_width)
    if scale < 0.012:
        raise MathTypesettingError(f"{element.label or element.id}: split the formula to fit this card.")
    width, height = natural_width * scale, natural_height * scale
    y = label[-1].y + 8 if label else bounds.y + 12
    if inline and len(label) == 1:
        offset = measure_text(label[0].text, label[0].font_size, bold=True) + 10
        if offset + width <= available_width:
            x += offset
            y = max(bounds.y + 8, label[0].y + top * scale)
            label[0].y = y - top * scale
    formula = MathRun(
        bounds=Bounds(x=x, y=y, width=width, height=height),
        view_box=view_box, paths=list(paths), accessible_label=element.latex,
    )
    detail = _text_runs(None, element.text, bounds, element.style.font_size_css_px)
    if detail:
        shift = max(y + height, label[-1].y if label else y) + 18 - detail[0].y
        for run in detail:
            run.y += shift
            run.bold = False
    return [*label, *detail], formula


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


def _table_geometry(
    table: FigureTable, elements: dict[str, FigureElement], x: float, y: float, width: float, script: Path,
) -> tuple[ResolvedTable, list[SceneObject]]:
    padding = 7.0
    size = 14.0
    cells = [[elements[element_id] for element_id in row] for row in table.rows]
    formulas = {cell.id: typeset(cell.latex, script) for row in cells for cell in row if cell.latex}
    def longest_word(text: str, *, bold: bool = False) -> float:
        return max((measure_text(word, size, bold=bold) for word in text.split()), default=0)

    minimum_widths = []
    for column, column_cells in zip(table.columns, zip(*cells), strict=True):
        content_minimum = max(
            (formulas[cell.id][0][2] * 0.012 if cell.id in formulas else longest_word(cell.label or cell.text or ""))
            for cell in column_cells
        )
        minimum_widths.append(max(
            32.0, content_minimum + 2 * padding,
            longest_word(column.label, bold=True) + 2 * padding,
        ))
    if sum(minimum_widths) > width:
        raise ValueError("The table is too wide. Shorten headings or split the table into fewer columns.")
    extra = (width - sum(minimum_widths)) / len(minimum_widths)
    column_widths = [minimum + extra for minimum in minimum_widths]
    xs = [x]
    for column_width in column_widths:
        xs.append(xs[-1] + column_width)

    def lines(text: str, column: int, *, bold: bool = False) -> list[str]:
        return _wrap_pixels(text, column_widths[column] - 2 * padding, size, bold=bold)

    def centered(lines: list[str], column: int, top: float, *, bold: bool = False) -> list[TextRun]:
        return [
            TextRun(
                text=line, x=xs[column] + (column_widths[column] - measure_text(line, size, bold=bold)) / 2,
                y=top + size + index * 17, font_family=FONT_FAMILY, font_size=size, bold=bold,
            )
            for index, line in enumerate(lines)
        ]

    header_lines = [lines(column.label, index, bold=True) for index, column in enumerate(table.columns)]
    header_height = max(34, max(len(line) for line in header_lines) * 17 + 12)
    headers = [
        run for index, text in enumerate(header_lines)
        for run in centered(text, index, y + (header_height - len(text) * 17) / 2, bold=True)
    ]
    top = y + header_height
    rules = [top]
    objects = []
    scale = min(
        [0.016] + [
            (column_widths[index] - 2 * padding) / formulas[cell.id][0][2]
            for row in cells for index, cell in enumerate(row) if cell.id in formulas
        ]
    )
    for row in cells:
        heights = []
        cell_lines = []
        for index, cell in enumerate(row):
            text = [] if cell.id in formulas else lines(cell.label or cell.text or "", index)
            cell_lines.append(text)
            heights.append(formulas[cell.id][0][3] * scale if cell.id in formulas else len(text) * 17)
        height = max(34, max(heights) + 14)
        for index, cell in enumerate(row):
            formula = None
            content_top = top + (height - heights[index]) / 2
            if cell.id in formulas:
                view_box, paths = formulas[cell.id]
                formula_width = view_box[2] * scale
                formula = MathRun(
                    bounds=Bounds(
                        x=xs[index] + (column_widths[index] - formula_width) / 2,
                        y=content_top, width=formula_width, height=heights[index],
                    ),
                    view_box=view_box, paths=list(paths), accessible_label=cell.latex or "",
                )
            objects.append(SceneObject(
                id=f"scene-{cell.id}", element_id=cell.id, type=cell.type,
                bounds=Bounds(x=xs[index], y=top, width=column_widths[index], height=height),
                text_runs=centered(cell_lines[index], index, content_top), math_run=formula, corner_radius=0,
                style=cell.style.model_copy(update={
                    "fill": cell.style.fill or ("#e4eee6" if table.columns[index].emphasis else "#fffdf8"),
                    "stroke_width": 0, "dashed_outline": False,
                }),
            ))
        top += height
        rules.append(top)
    return ResolvedTable(
        bounds=Bounds(x=x, y=y, width=width, height=top - y),
        headers=headers, row_rules=rules[:-1],
    ), objects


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
    detail_own_line: list[str] | None = None,
    math_script: Path | None = None,
) -> ResolvedScene:
    """Resolve a plan into placement-specific geometry without changing semantics."""

    gap = {"compact": 26.0, "comfortable": 34.0, "spacious": 50.0}[spacing]
    has_formulas = any(element.latex for element in plan.elements)
    if plan.layout == "three-column-branch":
        if has_formulas:
            raise MathTypesettingError("Choose a vertical card layout to typeset LaTeX.")
        editorial = _editorial_scene(plan, placement, gap, first_route)
        if editorial is None:
            raise ValueError("three-column-branch requires a two-step stem feeding exactly three branch cards")
        return editorial
    ordered = _ordered_elements(plan)
    element_map = {element.id: element for element in plan.elements}
    margin = 16.0 if plan.table else 28.0
    width = 360.0
    card_width = width - 2 * margin
    if has_formulas or plan.table:
        gap = {"compact": 10.0, "comfortable": 16.0, "spacious": 24.0}[spacing]

    objects: list[SceneObject] = []
    bounds_by_id: dict[str, Bounds] = {}
    y = margin
    heading = []
    resolved_table = None
    script = math_script or Path(__file__).resolve().parents[2] / "web" / "typeset.cjs"
    blocks: list[str | None] = list(ordered)
    if plan.table:
        cell_ids = {cell for row in plan.table.rows for cell in row}
        blocks = [element_id for element_id in ordered if element_id not in cell_ids]
        anchor = plan.table.after_element_id
        blocks.insert(blocks.index(anchor) + 1 if anchor else 0, None)
        for line in _wrap_pixels(plan.title, card_width, 24, bold=True):
            heading.append(TextRun(text=line, x=margin, y=y + 24, font_family=FONT_FAMILY, font_size=24, bold=True))
            y += 28
        y += 12
    for element_id in blocks:
        if element_id is None:
            assert plan.table is not None
            resolved_table, cells = _table_geometry(plan.table, element_map, margin, y, card_width, script)
            objects.extend(cells)
            y += resolved_table.bounds.height + gap
            continue
        element = element_map[element_id]
        minimum_card_height = 48.0 if element.latex else 94.0
        bounds = Bounds(
            x=margin,
            y=y,
            width=card_width,
            height=minimum_card_height,
        )
        inline_detail = element.style.inline_detail and element_id not in (detail_own_line or ())
        formula = None
        if element.latex:
            runs, formula = _formula_card(element, bounds, script, inline_detail)
        else:
            runs = _text_runs(
                element.label, element.text, bounds, element.style.font_size_css_px,
                inline_detail=inline_detail,
            )
        bottom = max(runs[-1].y if runs else y, formula.bounds.y + formula.bounds.height if formula else y)
        bounds.height = max(minimum_card_height, bottom - y + 12)
        y += bounds.height + gap
        bounds_by_id[element_id] = bounds
        objects.append(
            SceneObject(
                id=f"scene-{element.id}",
                element_id=element.id,
                type=element.type,
                bounds=bounds,
                text_runs=runs,
                math_run=formula,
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

    height = y - gap + margin
    return ResolvedScene(
        figure_id=plan.figure_id,
        plan_revision=plan.revision,
        placement=placement,
        width=width,
        height=height,
        background="#fbf8f0" if plan.table else "#ffffff",
        heading=heading,
        table=resolved_table,
        objects=objects,
        connections=connections,
        renderer_id=RENDERER_ID,
        font_fingerprints=font_fingerprints(),
    )
