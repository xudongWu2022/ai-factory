"""
Shared primitives for the stack-efficiency cutting engine.

Cut-dimension accessors, width classifiers, board-type lookups, and part
normalization.
"""

from __future__ import annotations

from cutting.efficient import DEFAULT_BOARD_THICKNESS, normalize_thickness

from .constants import (
    FALLBACK_T0,
    FALLBACK_T1_BY_WIDTH,
    MAX_STACK,
    STANDARD_WIDTHS,
    STRETCHER_WIDTH,
    T0_WIDTH,
)


def _r1(value: float) -> float:
    return round(float(value), 1)


def _material_tag(color: str, thickness: float = DEFAULT_BOARD_THICKNESS) -> str:
    """Identifier scope for one (color, thickness) cutting partition.

    Every stack/rip group id and cross-cut context key is namespaced with this
    instead of the bare colour. Two partitions of the same colour but different
    thickness would otherwise mint the same group id, and the shop floor would
    be told to pile 15mm on top of 18mm. 18mm returns the bare colour so
    single-thickness orders keep producing the ids they always have.
    """
    thickness = normalize_thickness(thickness)
    if abs(thickness - DEFAULT_BOARD_THICKNESS) < 0.05:
        return color
    return f"{color}-{thickness:g}mm"


def _strip_thickness(strip: dict) -> float:
    """Board thickness of a strip, taken from the parts riding on it."""
    if strip.get("thickness") is not None:
        return normalize_thickness(strip.get("thickness"))
    for part in strip.get("parts") or []:
        if part.get("thickness") is not None:
            return normalize_thickness(part.get("thickness"))
    return DEFAULT_BOARD_THICKNESS


def _clamp_stack_layers(layers: int) -> int:
    """Machine 叠切 pile height is always in 1..MAX_STACK."""
    return max(1, min(MAX_STACK, int(layers or 1)))


def _stamp_stack_meta(
    target: dict,
    *,
    stack_group_id: str,
    layers: int,
    gang: int = 1,
    layer_index: int = 0,
    pattern_key: str | None = None,
    member_count: int | None = None,
) -> None:
    """Stamp the shared stack contract used by both engines and the frontend.

    - ``stack_layers``: pile height the operator stacks (≤ MAX_STACK)
    - ``stack_gang``: side-by-side lanes in one layer
    - ``stack_size``: total members in the group (layers × gang when uniform)
    """
    pile = _clamp_stack_layers(layers)
    side = max(1, int(gang or 1))
    total = int(member_count) if member_count is not None else pile * side
    target["stack_group_id"] = stack_group_id
    target["stack_layers"] = pile
    target["stack_gang"] = side
    target["stack_size"] = max(total, pile)  # never below pile height
    target["stack_layer"] = int(layer_index or 0)
    if pattern_key is not None:
        target["stack_pattern_key"] = pattern_key


def _assert_stack_caps(boards: list[dict], t0_sheets: list[dict] | None = None) -> None:
    """Fail fast if any emitted stack exceeds the machine max."""
    for board in boards:
        layers = int(board.get("stack_layers") or 0)
        if layers and layers > MAX_STACK:
            raise AssertionError(
                f"{board.get('board_id', '?')} stack_layers={layers} > MAX_STACK={MAX_STACK}"
            )
        t0_stack = int(board.get("t0_sheet_stack") or 0)
        if t0_stack and t0_stack > MAX_STACK:
            raise AssertionError(
                f"{board.get('board_id', '?')} t0_sheet_stack={t0_stack} > MAX_STACK={MAX_STACK}"
            )
    for sheet in t0_sheets or []:
        t0_stack = int(sheet.get("t0_sheet_stack") or 1)
        if t0_stack > MAX_STACK:
            raise AssertionError(
                f"{sheet.get('sheet_id', '?')} t0_sheet_stack={t0_stack} > MAX_STACK={MAX_STACK}"
            )


def _cut_length(part: dict) -> float:
    return float(part.get("cut_length") or part.get("Height") or 0)


def _cut_width(part: dict) -> float:
    return float(part.get("cut_width") or part.get("Width") or 0)


def _is_standard_width(width: float) -> bool:
    return _r1(width) in STANDARD_WIDTHS


def _is_stretcher_width(width: float) -> bool:
    return abs(_r1(width) - STRETCHER_WIDTH) < 0.05


def _standard_board_type(width: float, inventory: dict) -> str:
    target = _r1(width)
    for board_type, info in inventory.items():
        if str(board_type).upper().startswith("T0"):
            continue
        if _r1(info.get("Width", 0)) == target:
            return board_type
    return FALLBACK_T1_BY_WIDTH[target]


def _t0_board_type(inventory: dict) -> str:
    for board_type, info in inventory.items():
        if str(board_type).upper().startswith("T0") or _r1(info.get("Width", 0)) == _r1(T0_WIDTH):
            return board_type
    return FALLBACK_T0


def _inventory_stock_for_width(width: float, inventory: dict) -> tuple[str, int]:
    target = _r1(width)
    for candidate, info in inventory.items():
        if str(candidate).upper().startswith("T0"):
            continue
        if _r1(info.get("Width", 0)) == target:
            return candidate, int(info.get("qty", 0))
    if target in FALLBACK_T1_BY_WIDTH:
        return FALLBACK_T1_BY_WIDTH[target], 0
    return f"T1-{target}x2438.4", 0


def _t0_stock(inventory: dict) -> tuple[str, int]:
    board_type = _t0_board_type(inventory)
    for candidate, info in inventory.items():
        if candidate == board_type:
            return candidate, int(info.get("qty", 0))
    return board_type, 0


def _normalize_part(part: dict, color: str) -> dict:
    return {
        "part_id": part["part_id"],
        "Height": part["Height"],
        "Width": part["Width"],
        "cut_length": part.get("cut_length", part["Height"]),
        "cut_width": part.get("cut_width", part["Width"]),
        "component": part.get("component", ""),
        "cab_id": part.get("cab_id", ""),
        "cab_type": part.get("cab_type", ""),
        "color": part.get("color", color),
        "thickness": normalize_thickness(part.get("thickness")),
        "rotated": part.get("rotated", False),
        "auto_swapped": part.get("auto_swapped", False),
        "has_grain": part.get("has_grain", False),
        "grain_direction": part.get("grain_direction", "NONE"),
        "grain_axis": part.get("grain_axis", "none"),
        "grain_locked": part.get("grain_locked", False),
        "grain_rotated": part.get("grain_rotated", False),
        "grain_oriented": part.get("grain_oriented", False),
    }
