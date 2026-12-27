from pathlib import Path
from xml.etree import ElementTree

import pytest
from pydantic import ValidationError

from tarsim.contracts import FigureElement, FigurePlan, FigureTable, Placement, TableColumn
from tarsim.layout import resolve_scene
from tarsim.render import scene_svg, write_pillow_png


def inventory_plan() -> FigurePlan:
    return FigurePlan(
        figure_id="inventory", revision=1, brief_revision=1, title="Survey inventory",
        caption="Measurements by region", alt_text="Two regions with sample sizes and coverage estimates.",
        elements=[
            FigureElement(id="intro", type="text", semantic_role="layout", label="Survey results"),
            *[
                FigureElement(id=cell_id, type="text", semantic_role="measurement", text=value)
                for cell_id, value in (
                    ("north", "Northern coast"), ("north-count", "140"), ("north-share", "70%"),
                    ("south", "Southern upland"), ("south-count", "60"), ("south-share", "30%"),
                )
            ],
            FigureElement(id="summary", type="text", semantic_role="layout", label="Sample size", text="200"),
        ],
        table=FigureTable(
            after_element_id="intro",
            columns=[TableColumn(label="Region"), TableColumn(label="Count"), TableColumn(label="Coverage", emphasis=True)],
            rows=[["north", "north-count", "north-share"], ["south", "south-count", "south-share"]],
        ),
    )


@pytest.mark.parametrize("rows,expected", [
    ([["north", "north-count"]], "one cell per column"),
    ([["north", "north-count", "elsewhere"]], "distinct existing elements"),
    ([["north", "north-count", "north-count"]], "distinct existing elements"),
    ([["intro", "north-count", "north-share"]], "non-cell element"),
])
def test_table_rejects_ambiguous_cell_associations(rows, expected):
    payload = inventory_plan().model_dump()
    payload["table"]["rows"] = rows
    with pytest.raises(ValidationError, match=expected):
        FigurePlan.model_validate(payload)


def test_text_table_shares_order_and_alignment_without_p12_specific_rules(tmp_path: Path):
    plan = inventory_plan()
    scene = resolve_scene(plan, Placement.NEWSLETTER_BODY)
    assert [obj.element_id for obj in scene.objects] == [
        "intro", "north", "north-count", "north-share", "south", "south-count", "south-share", "summary",
    ]
    header = scene.table
    assert header and [run.text for run in header.headers] == ["Region", "Count", "Coverage"]
    first, second = scene.objects[1:4], scene.objects[4:7]
    for north, south in zip(first, second, strict=True):
        assert north.bounds.x == south.bounds.x
        assert north.bounds.width == south.bounds.width
        assert north.bounds.y + north.bounds.height == south.bounds.y
        assert north.corner_radius == south.corner_radius == 0
    assert first[-1].style.fill != first[0].style.fill
    assert scene.objects[0].bounds.y < header.bounds.y
    assert scene.objects[-1].bounds.y > header.bounds.y + header.bounds.height

    root = ElementTree.fromstring(scene_svg(scene, plan))
    assert [node.text for node in root.findall(".//{*}text")][1:4] == ["Region", "Count", "Coverage"]
    assert len(root.findall(".//{*}line")) == len(header.row_rules)
    png = tmp_path / "inventory.png"
    write_pillow_png(scene, png)
    assert png.stat().st_size > 1000
