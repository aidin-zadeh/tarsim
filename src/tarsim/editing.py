"""Revision-safe application of author and Designer edits."""

from __future__ import annotations

from .contracts import FigurePlan, ProposedEdit


class EditConflictError(ValueError):
    pass


def apply_proposed_edit(plan: FigurePlan, edit: ProposedEdit) -> FigurePlan:
    if edit.figure_id != plan.figure_id:
        raise EditConflictError("edit targets another figure")
    if edit.base_revision != plan.revision:
        raise EditConflictError(
            f"edit targets revision {edit.base_revision}, current revision is {plan.revision}"
        )

    payload = plan.model_dump(mode="python")
    for operation in edit.operations:
        parts = [part for part in operation.path.split("/") if part]
        if len(parts) == 3 and parts[0] == "elements" and parts[2] in {"label", "text", "latex"}:
            if parts[2] == "latex" and edit.change_kind != "content":
                raise EditConflictError("LaTeX edits require content review.")
            element = next(
                (item for item in payload["elements"] if item["id"] == parts[1]),
                None,
            )
            if element is None:
                raise EditConflictError(f"unknown element: {parts[1]}")
            if operation.op == "remove":
                element[parts[2]] = None
            else:
                element[parts[2]] = operation.value
            continue
        if (
            len(parts) == 4
            and parts[0] == "elements"
            and parts[2] == "style"
            and parts[3] in {"font_size_css_px", "dashed_outline"}
            and operation.op in {"add", "replace"}
        ):
            element = next(
                (item for item in payload["elements"] if item["id"] == parts[1]),
                None,
            )
            if element is None:
                raise EditConflictError(f"unknown element: {parts[1]}")
            element["style"][parts[3]] = operation.value
            continue
        if parts == ["elements", "order"] and operation.op == "replace":
            requested_order = operation.value
            if not isinstance(requested_order, list):
                raise EditConflictError("element order must be a list of IDs")
            by_id = {item["id"]: item for item in payload["elements"]}
            if set(requested_order) != set(by_id):
                raise EditConflictError("element order must contain every element exactly once")
            payload["elements"] = [by_id[item_id] for item_id in requested_order]
            continue
        raise EditConflictError(f"unsupported edit path: {operation.path}")

    payload["revision"] = plan.revision + 1
    return FigurePlan.model_validate(payload)
