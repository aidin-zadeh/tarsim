"""SVG and raster adapters that consume the same resolved scene."""

from __future__ import annotations

import base64
import html
import hashlib
import json
import math
from pathlib import Path
from functools import lru_cache
from typing import Protocol

from PIL import Image, ImageColor, ImageDraw, ImageFont, __version__ as pillow_version

from .contracts import FigurePlan, ResolvedScene


class RasterFallback(Protocol):
    def render(self, svg: str, output: Path, width: int) -> None: ...


def _paint(value: str | None, default: str) -> str:
    color = value or default
    # An SVG paint value can otherwise carry a remote url() reference.
    ImageColor.getrgb(color)
    return html.escape(color)


def scene_svg(scene: ResolvedScene, plan: FigurePlan, *, draft: bool = False) -> str:
    metadata = html.escape(
        json.dumps(
            {
                "figure_id": plan.figure_id,
                "plan_revision": plan.revision,
                "placement": scene.placement.value,
                "evidence": [item.model_dump(mode="json") for item in plan.evidence],
            },
            sort_keys=True,
        )
    )
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {scene.width:g} {scene.height:g}" '
        f'width="{scene.width:g}" height="{scene.height:g}" role="img" '
        'aria-labelledby="figure-title figure-description">',
        f'<title id="figure-title">{html.escape(plan.title)}</title>',
        f'<desc id="figure-description">{html.escape(plan.alt_text)}</desc>',
        f"<metadata>{metadata}</metadata>",
        _svg_font_styles(),
        "<defs><marker id=\"arrow\" viewBox=\"0 0 10 10\" refX=\"9\" refY=\"5\" "
        "markerWidth=\"7\" markerHeight=\"7\" orient=\"auto-start-reverse\">"
        "<path d=\"M 0 0 L 10 5 L 0 10 z\" fill=\"#445964\"/></marker></defs>",
        f'<rect width="100%" height="100%" fill="{_paint(scene.background, "#ffffff")}"/>',
    ]
    for run in scene.heading:
        parts.append(
            f'<text x="{run.x:g}" y="{run.y:g}" font-family="{html.escape(run.font_family)}" '
            f'font-weight="700" font-size="{run.font_size:g}" fill="#172e2b">{html.escape(run.text)}</text>'
        )
    if scene.table:
        table = scene.table
        bounds = table.bounds
        parts.append(
            f'<rect x="{bounds.x:g}" y="{bounds.y:g}" width="{bounds.width:g}" '
            f'height="{table.row_rules[0] - bounds.y:g}" fill="#eef1e9"/>'
        )
        for run in table.headers:
            parts.append(
                f'<text x="{run.x:g}" y="{run.y:g}" font-family="{html.escape(run.font_family)}" '
                f'font-weight="700" font-size="{run.font_size:g}" fill="#172e2b">{html.escape(run.text)}</text>'
            )
    for connection in scene.connections:
        points = " ".join(f"{point.x:g},{point.y:g}" for point in connection.points)
        parts.append(
            f'<polyline id="{html.escape(connection.id)}" points="{points}" fill="none" '
            'stroke="#445964" stroke-width="2" marker-end="url(#arrow)"/>'
        )
    for item in scene.objects:
        bounds = item.bounds
        fill = _paint(item.style.fill, "#f7f8fb")
        stroke = _paint(item.style.stroke, "#52616b")
        dash = ' stroke-dasharray="6 4"' if item.style.dashed_outline else ""
        stroke_width = item.style.stroke_width if item.style.stroke_width is not None else 1.5
        parts.append(f'<g id="{html.escape(item.id)}" data-element-id="{html.escape(item.element_id)}">')
        parts.append(
            f'<rect x="{bounds.x:g}" y="{bounds.y:g}" width="{bounds.width:g}" '
            f'height="{bounds.height:g}" rx="{item.corner_radius:g}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{stroke_width:g}"{dash}/>'
        )
        for index, run in enumerate(item.text_runs):
            weight = "700" if (run.bold if run.bold is not None else index == 0) else "400"
            color = _paint(item.style.text_color, "#14212b")
            parts.append(
                f'<text x="{run.x:g}" y="{run.y:g}" font-family="{html.escape(run.font_family)}" '
                f'font-size="{run.font_size:g}" font-weight="{weight}" '
                f'fill="{color}">{html.escape(run.text)}</text>'
            )
        if item.math_run:
            formula = item.math_run
            bounds = formula.bounds
            view_box = " ".join(f"{value:g}" for value in formula.view_box)
            parts.append(
                f'<svg x="{bounds.x:g}" y="{bounds.y:g}" width="{bounds.width:g}" '
                f'height="{bounds.height:g}" viewBox="{view_box}" role="img" '
                f'aria-label="{html.escape(formula.accessible_label)}" fill="{_paint(item.style.text_color, "#14212b")}">'
            )
            parts.extend(f'<path d="{path.d}" transform="{path.transform}"/>' for path in formula.paths)
            parts.append("</svg>")
        parts.append("</g>")
    if scene.table:
        table = scene.table
        bounds = table.bounds
        parts.append(
            f'<rect x="{bounds.x:g}" y="{bounds.y:g}" width="{bounds.width:g}" height="{bounds.height:g}" '
            'fill="none" stroke="#b6c5b8" pointer-events="none"/>'
        )
        parts.extend(
            f'<line x1="{bounds.x:g}" y1="{y:g}" x2="{bounds.x + bounds.width:g}" y2="{y:g}" stroke="#c7d2c8"/>'
            for y in table.row_rules
        )
    if draft:
        parts.append(
            f'<text x="{scene.width / 2:g}" y="{scene.height - 14:g}" text-anchor="middle" '
            'font-family="DejaVu Sans" font-size="12" fill="#9b2c2c">DRAFT — REVIEW PENDING</text>'
        )
    parts.append("</svg>")
    return "\n".join(parts)


def write_svg(scene: ResolvedScene, plan: FigurePlan, output: Path, *, draft: bool = False) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(scene_svg(scene, plan, draft=draft), encoding="utf-8")


@lru_cache(maxsize=32)
def _font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf", size=size)


def font_path(*, bold: bool = False) -> Path:
    return Path(_font(14, bold=bold).path)


def measure_text(text: str, size: float, *, bold: bool = False) -> float:
    return _font(round(size), bold=bold).getlength(text)


def font_fingerprints() -> dict[str, str]:
    return {
        face: hashlib.sha256(font_path(bold=bold).read_bytes()).hexdigest()
        for face, bold in (("DejaVu Sans Regular", False), ("DejaVu Sans Bold", True))
    }


@lru_cache(maxsize=1)
def _svg_font_styles_for(fingerprints: tuple[str, ...]) -> str:
    styles = []
    for bold in (False, True):
        data = base64.b64encode(font_path(bold=bold).read_bytes()).decode("ascii")
        styles.append(
            "@font-face{font-family:'DejaVu Sans';"
            f"font-weight:{700 if bold else 400};"
            f"src:url(data:font/ttf;base64,{data}) format('truetype');}}"
        )
    return "<style>" + "".join(styles) + "</style>"


def _svg_font_styles() -> str:
    return _svg_font_styles_for(tuple(font_fingerprints().values()))


def raster_renderer_version(adapter: str) -> str:
    if adapter == "pillow":
        return pillow_version
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        with_path = Path(playwright.chromium.executable_path)
        return with_path.parent.parent.name


def write_pillow_png(
    scene: ResolvedScene,
    output: Path,
    *,
    target_width: int | None = None,
    draft: bool = False,
) -> None:
    if any(item.math_run for item in scene.objects):
        raise ValueError("Pillow cannot render formula outlines.")
    scale = (target_width or int(scene.width)) / scene.width
    width = round(scene.width * scale)
    height = round(scene.height * scale)
    image = Image.new("RGB", (width, height), scene.background)
    draw = ImageDraw.Draw(image)
    for run in scene.heading:
        draw.text(
            (round(run.x * scale), round(run.y * scale)), run.text, anchor="ls",
            font=_font(round(run.font_size * scale), bold=True), fill="#172e2b",
        )
    if scene.table:
        table = scene.table
        bounds = table.bounds
        draw.rectangle(tuple(round(value * scale) for value in (
            bounds.x, bounds.y, bounds.x + bounds.width, table.row_rules[0],
        )), fill="#eef1e9")
        for run in table.headers:
            draw.text(
                (round(run.x * scale), round(run.y * scale)), run.text, anchor="ls",
                font=_font(round(run.font_size * scale), bold=True), fill="#172e2b",
            )
    for connection in scene.connections:
        points = [(round(point.x * scale), round(point.y * scale)) for point in connection.points]
        draw.line(points, fill="#445964", width=max(2, round(2 * scale)))
        x, y = points[-1]
        size = max(5, round(6 * scale))
        previous_x, previous_y = points[-2]
        angle = math.atan2(y - previous_y, x - previous_x)
        back_x = x - math.cos(angle) * size
        back_y = y - math.sin(angle) * size
        side_x = math.sin(angle) * size * 0.75
        side_y = -math.cos(angle) * size * 0.75
        draw.polygon(
            [
                (x, y),
                (round(back_x + side_x), round(back_y + side_y)),
                (round(back_x - side_x), round(back_y - side_y)),
            ],
            fill="#445964",
        )
    for item in scene.objects:
        bounds = item.bounds
        box = tuple(
            round(value * scale)
            for value in (bounds.x, bounds.y, bounds.x + bounds.width, bounds.y + bounds.height)
        )
        stroke_width = item.style.stroke_width if item.style.stroke_width is not None else 1.5
        draw.rounded_rectangle(
            box,
            radius=round(item.corner_radius * scale),
            fill=item.style.fill or "#f7f8fb",
            outline=(item.style.stroke or "#52616b") if stroke_width else None,
            width=max(1, round(stroke_width * scale)),
        )
        for index, run in enumerate(item.text_runs):
            size = max(10, round(run.font_size * scale))
            draw.text(
                (round(run.x * scale), round(run.y * scale)),
                run.text,
                fill=item.style.text_color or "#14212b",
                font=_font(size, bold=run.bold if run.bold is not None else index == 0),
                anchor="ls",
            )
    if scene.table:
        table = scene.table
        bounds = table.bounds
        left, right = round(bounds.x * scale), round((bounds.x + bounds.width) * scale)
        rule_width = max(1, round(scale))
        draw.rectangle(
            (left, round(bounds.y * scale), right, round((bounds.y + bounds.height) * scale)),
            outline="#b6c5b8", width=rule_width,
        )
        for y in table.row_rules:
            line_y = round(y * scale)
            draw.line((left, line_y, right, line_y), fill="#c7d2c8", width=rule_width)
    if draft:
        message = "DRAFT — REVIEW PENDING"
        font = _font(max(12, round(12 * scale)))
        draw.text((width / 2, height - 18 * scale), message, fill="#9b2c2c", font=font, anchor="mm")
    output.parent.mkdir(parents=True, exist_ok=True)
    image.save(output, format="PNG", optimize=True)


class ChromiumRasterizer:
    """Rasterize an SVG through Playwright when Pillow cannot reproduce the scene."""

    def render(self, svg: str, output: Path, width: int) -> None:
        from playwright.sync_api import sync_playwright

        output.parent.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": width, "height": max(200, width)})
            page.set_content(f"<html><body style='margin:0'>{svg}</body></html>")
            locator = page.locator("body > svg")
            locator.evaluate("(svg, width) => { svg.style.width = width + 'px'; svg.style.height = 'auto'; svg.style.display = 'block'; }", width)
            page.evaluate("document.fonts.ready")
            locator.screenshot(path=str(output))
            browser.close()


def write_png_with_fallback(
    scene: ResolvedScene,
    plan: FigurePlan,
    output: Path,
    *,
    target_width: int,
    required_effects: set[str] | None = None,
    pillow_effects: set[str] | None = None,
    fallback: RasterFallback | None = None,
    draft: bool = False,
) -> str:
    required = set(required_effects or ())
    if any(item.math_run for item in scene.objects):
        required.add("math-paths")
    supported = pillow_effects or {"solid-fill", "rounded-corners", "straight-connectors"}
    if required <= supported:
        write_pillow_png(scene, output, target_width=target_width, draft=draft)
        return "pillow"
    if fallback is None:
        raise ValueError(f"Pillow cannot reproduce effects: {sorted(required - supported)}")
    fallback.render(scene_svg(scene, plan, draft=draft), output, target_width)
    return "chromium"
