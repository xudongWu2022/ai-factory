"""Shared grain-direction normalization and result guards.

T0 face grain always follows the 2438.4 mm long edge.  Cutting engines use
``cut_length`` on that physical axis, so LG parts stay in their input
orientation while SG parts are rotated exactly once before optimization.
"""

from __future__ import annotations

from collections import Counter


GRAIN_LG = "LG"
GRAIN_SG = "SG"
GRAIN_NONE = "NONE"
VALID_GRAIN_DIRECTIONS = {GRAIN_LG, GRAIN_SG, GRAIN_NONE}


def normalize_grain_direction(value, *, default: str = GRAIN_NONE) -> str:
    raw = "" if value is None else str(value).strip().upper()
    if not raw or raw == "NAN":
        return default
    return raw if raw in VALID_GRAIN_DIRECTIONS else default


def is_grain_locked(part: dict) -> bool:
    return bool(part.get("grain_locked")) and normalize_grain_direction(
        part.get("grain_direction")
    ) in {GRAIN_LG, GRAIN_SG}


def orient_part_for_grain(part: dict) -> dict:
    """Return a packing copy with its required grain axis on ``cut_length``.

    The calculator records ``grain_axis`` relative to the un-oriented part.
    This helper is intentionally idempotent because all engines share the same
    loader and some tests pass already-normalized part dictionaries directly.
    """
    oriented = dict(part)
    direction = normalize_grain_direction(oriented.get("grain_direction"))
    axis = str(oriented.get("grain_axis") or "none").strip().lower()
    locked = bool(oriented.get("grain_locked")) and direction in {GRAIN_LG, GRAIN_SG}

    oriented.update({
        "grain_direction": direction,
        "grain_axis": axis if locked else "none",
        "grain_locked": locked,
        "grain_rotated": bool(oriented.get("grain_rotated", False)),
        "has_grain": bool(oriented.get("has_grain", locked)),
    })
    if not locked or oriented.get("grain_oriented"):
        return oriented

    if axis == "width":
        height = oriented.get("Height")
        width = oriented.get("Width")
        cut_length = oriented.get("cut_length", height)
        cut_width = oriented.get("cut_width", width)
        oriented.update({
            "Height": width,
            "Width": height,
            "cut_length": cut_width,
            "cut_width": cut_length,
            "rotated": not bool(oriented.get("rotated", False)),
            "auto_swapped": True,
            "grain_rotated": True,
        })
    elif axis != "length":
        raise ValueError(
            f"Part {oriented.get('part_id', '?')} has invalid locked grain_axis {axis!r}"
        )

    oriented["grain_oriented"] = True
    return oriented


def _grain_signature(part: dict) -> tuple:
    return (
        str(part.get("part_id", "?")),
        round(float(part.get("cut_length") or part.get("Height") or 0), 1),
        round(float(part.get("cut_width") or part.get("Width") or 0), 1),
        normalize_grain_direction(part.get("grain_direction")),
        str(part.get("grain_axis") or "none").lower(),
        bool(part.get("grain_rotated")),
        bool(part.get("rotated")),
        bool(part.get("dynamic_rotated")),
    )


def assert_grain_result(expected_parts: list[dict], boards: list[dict]) -> None:
    """Fail production when a locked part is missing or was rotated again."""
    expected = Counter(
        _grain_signature(part) for part in expected_parts if is_grain_locked(part)
    )
    placed = Counter(
        _grain_signature(part)
        for board in boards
        for part in board.get("parts", [])
        if is_grain_locked(part)
    )
    if expected == placed:
        return

    missing = list((expected - placed).elements())
    unexpected = list((placed - expected).elements())
    details = []
    if missing:
        details.append("missing/changed " + ", ".join(sig[0] for sig in missing[:8]))
    if unexpected:
        details.append("unexpected " + ", ".join(sig[0] for sig in unexpected[:8]))
    raise RuntimeError("Grain constraint violation: " + "; ".join(details))


def annotate_grain_output(output: dict) -> None:
    """Stamp board/sheet metadata used by the frontend grain overlay."""
    boards = output.get("boards") or []
    sheet_has_grain: dict[str, bool] = {}
    locked_count = 0
    for board in boards:
        locked_parts = [part for part in board.get("parts", []) if is_grain_locked(part)]
        has_grain = bool(locked_parts)
        locked_count += len(locked_parts)
        board["has_grain"] = has_grain
        board["sheet_grain_axis"] = "long_edge" if has_grain else "none"
        sheet_id = board.get("t0_sheet_id")
        if sheet_id:
            sheet_has_grain[str(sheet_id)] = sheet_has_grain.get(str(sheet_id), False) or has_grain

    t0_plan = output.get("t0_plan")
    if isinstance(t0_plan, dict):
        for sheet in t0_plan.get("t0_sheets") or []:
            has_grain = sheet_has_grain.get(str(sheet.get("sheet_id")), False)
            sheet["has_grain"] = has_grain
            sheet["sheet_grain_axis"] = "long_edge" if has_grain else "none"

    output.setdefault("summary", {})["grain_locked_parts"] = locked_count
