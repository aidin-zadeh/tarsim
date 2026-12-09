"""Safe resolution of evidence locators into project source snapshots."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from zipfile import ZipFile

from .contracts import LineRangeLocator, SourceAsset


class SourceResolutionError(ValueError):
    """Raised when a source or locator cannot be resolved safely."""


def _project_path(project_root: Path, relative_path: str) -> Path:
    root = project_root.resolve()
    candidate = (root / relative_path).resolve()
    if not candidate.is_relative_to(root):
        raise SourceResolutionError("source path escapes the project root")
    if not candidate.is_file():
        raise SourceResolutionError(f"source file does not exist: {relative_path}")
    return candidate


def read_source_text(project_root: Path, source: SourceAsset) -> str:
    path = _project_path(project_root, source.path)
    if source.archive_member is None:
        return path.read_text(encoding="utf-8")

    member = PurePosixPath(source.archive_member)
    if member.is_absolute() or ".." in member.parts:
        raise SourceResolutionError("archive member path is unsafe")
    try:
        with ZipFile(path) as archive:
            return archive.read(member.as_posix()).decode("utf-8")
    except KeyError as error:
        raise SourceResolutionError(
            f"archive member does not exist: {source.archive_member}"
        ) from error


def resolve_line_locator(
    project_root: Path,
    sources: list[SourceAsset],
    locator: LineRangeLocator,
) -> str:
    source_map = {source.id: source for source in sources}
    source = source_map.get(locator.source_id)
    if source is None:
        raise SourceResolutionError(f"unknown source: {locator.source_id}")

    lines = read_source_text(project_root, source).splitlines()
    if locator.end_line > len(lines):
        raise SourceResolutionError(
            f"line range {locator.start_line}-{locator.end_line} exceeds {len(lines)} lines"
        )
    resolved = "\n".join(lines[locator.start_line - 1 : locator.end_line])
    if locator.excerpt and locator.excerpt not in resolved:
        raise SourceResolutionError("recorded excerpt does not match the resolved source range")
    return resolved
