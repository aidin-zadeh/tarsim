"""Resolve a bounded LaTeX expression into self-contained SVG geometry."""

from __future__ import annotations

import json
import math
import os
import subprocess
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree

from .contracts import MathPath


class MathTypesettingError(ValueError):
    pass


@lru_cache(maxsize=256)
def typeset(latex: str, script: Path) -> tuple[tuple[float, float, float, float], tuple[MathPath, ...]]:
    if not latex.strip() or len(latex) > 1000:
        raise MathTypesettingError("LaTeX must contain 1–1000 characters.")
    try:
        result = subprocess.run(
            ["node", str(script)], input=json.dumps(latex), capture_output=True,
            text=True, timeout=10, check=False,
            env={key: os.environ[key] for key in ("PATH", "SystemRoot") if key in os.environ},
        )
    except FileNotFoundError as error:
        raise MathTypesettingError("Install Node.js and the web dependencies to typeset LaTeX.") from error
    except subprocess.TimeoutExpired as error:
        raise MathTypesettingError("LaTeX typesetting timed out.") from error
    if result.returncode:
        if "MODULE_NOT_FOUND" in result.stderr:
            raise MathTypesettingError("Install the web dependencies to typeset LaTeX.")
        raise MathTypesettingError(f"Cannot typeset LaTeX: {result.stderr[:300]}")
    try:
        root = ElementTree.fromstring(result.stdout)
        x, y, width, height = map(float, root.attrib["viewBox"].split())
        if not all(map(math.isfinite, (x, y, width, height))) or min(width, height) <= 0:
            raise ValueError("empty formula")
        paths: list[MathPath] = []

        def collect(node: ElementTree.Element, transform: str = "") -> None:
            tag = node.tag.rsplit("}", 1)[-1]
            own_transform = node.get("transform", "")
            transform = " ".join(value for value in (transform, own_transform) if value)
            if tag in {"svg", "g"}:
                for child in node:
                    collect(child, transform)
            elif tag == "path":
                if node.get("d"):
                    paths.append(MathPath(d=node.attrib["d"], transform=transform))
            elif tag == "rect":
                rx, ry, w, h = (float(node.get(key, "0")) for key in ("x", "y", "width", "height"))
                paths.append(MathPath(
                    d=f"M{rx:g} {ry:g}h{w:g}v{h:g}h{-w:g}Z", transform=transform,
                ))
            else:
                raise ValueError(f"unsupported formula geometry: {tag}")

        collect(root)
        if not paths:
            raise ValueError("empty formula")
        return (x, y, width, height), tuple(paths)
    except (ElementTree.ParseError, KeyError, ValueError) as error:
        raise MathTypesettingError("LaTeX did not produce supported vector geometry.") from error
