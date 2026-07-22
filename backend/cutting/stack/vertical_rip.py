"""Pure lane planning for the landscape vertical-rip cutting strategy."""

from __future__ import annotations

from collections import defaultdict

from .constants import BOARD_HEIGHT, MAX_STACK, SAW_KERF, T0_WIDTH
from .primitives import _r1


LANDSCAPE_ORIENTATION = "landscape_long_axis"


def _vertical_lane(
    lane_width: float,
    parts: list[dict],
    color: str,
    usable_cross_length: float,
) -> dict:
    used_cross_length = sum(_r1(part["cut_width"]) for part in parts)
    cut_widths = "+".join(str(_r1(part["cut_width"])) for part in parts)
    return {
        "lane_width": _r1(lane_width),
        "strip_width": _r1(lane_width),
        "parts": list(parts),
        "pattern_key": f"{_r1(lane_width)}|{cut_widths}",
        "usable_cross_length": _r1(usable_cross_length),
        "used_cross_length": _r1(used_cross_length),
        "color": color,
        "source": None,
        "source_board_type": None,
        "t0_strip_position": None,
    }


def build_vertical_lanes(parts: list[dict], color: str, trim_loss: float) -> tuple[list[dict], list[dict]]:
    """Pack cross-cuts into lanes ripped along the landscape X axis."""
    usable_cross_length = T0_WIDTH - 2 * trim_loss
    by_lane_width: dict[float, list[dict]] = defaultdict(list)
    oversized: list[dict] = []
    for part in parts:
        lane_width = _r1(part["cut_length"])
        cross_length = _r1(part["cut_width"])
        if lane_width > BOARD_HEIGHT or cross_length > usable_cross_length:
            oversized.append(part)
        else:
            by_lane_width[lane_width].append(part)

    lanes: list[dict] = []
    for lane_width in sorted(by_lane_width, reverse=True):
        current: list[dict] = []
        used = 0.0
        for part in sorted(by_lane_width[lane_width], key=lambda item: (-_r1(item["cut_width"]), item["part_id"])):
            needed = _r1(part["cut_width"]) + (SAW_KERF if current else 0.0)
            if current and used + needed > usable_cross_length + 1e-6:
                lanes.append(_vertical_lane(lane_width, current, color, usable_cross_length))
                current, used, needed = [], 0.0, _r1(part["cut_width"])
            current.append(part)
            used += needed
        if current:
            lanes.append(_vertical_lane(lane_width, current, color, usable_cross_length))
    return lanes, oversized


def _available_t1_sources(
    lane_width: float,
    inventory: dict,
    remaining: dict[str, int],
) -> list[tuple[float, str]]:
    candidates: list[tuple[float, str]] = []
    for board_type, info in inventory.items():
        if str(board_type).upper().startswith("T0"):
            continue
        if remaining.get(board_type, 0) <= 0:
            continue
        width = _r1(info.get("Width", 0))
        height = _r1(info.get("Height", 0))
        if width + 1e-6 >= lane_width and height + 1e-6 >= T0_WIDTH:
            candidates.append((width, board_type))
    return sorted(candidates, key=lambda candidate: (candidate[0] != lane_width, candidate[0], candidate[1]))


def allocate_vertical_lanes(
    lanes: list[dict],
    inventory: dict,
    force_t0_start: bool,
) -> tuple[list[dict], list[dict], dict[str, int]]:
    """Allocate exact T1 first, then rip from the narrowest wider T1 stock."""
    remaining = {board_type: int(info.get("qty", 0)) for board_type, info in inventory.items()}
    inventory_lanes: list[dict] = []
    t0_lanes: list[dict] = []
    used_inventory: dict[str, int] = {}

    for lane in lanes:
        allocated = None
        if not force_t0_start:
            sources = _available_t1_sources(lane["lane_width"], inventory, remaining)
            if sources:
                source_width, board_type = sources[0]
                allocated = {**lane, "source": "inventory", "source_board_type": board_type}
                if source_width > lane["lane_width"] + 1e-6:
                    allocated["rip_from"] = _r1(source_width)
                    allocated["rip_leftover"] = _r1(max(0.0, source_width - lane["lane_width"] - SAW_KERF))
                remaining[board_type] -= 1
                used_inventory[board_type] = used_inventory.get(board_type, 0) + 1
                inventory_lanes.append(allocated)
        if allocated is None:
            t0_lanes.append({**lane, "source": "T0", "source_board_type": "T0"})

    return inventory_lanes, t0_lanes, used_inventory


def _new_t0_sheet(usable_x: float) -> dict:
    return {
        "layout_orientation": LANDSCAPE_ORIENTATION,
        "x_axis_mm": BOARD_HEIGHT,
        "y_axis_mm": T0_WIDTH,
        "lanes": [],
        "remaining_x": _r1(usable_x),
        "t0_sheet_stack": 1,
    }


def pack_vertical_t0_lanes(lanes: list[dict], trim_loss: float) -> list[dict]:
    """Rip T0 sheets along X, preserving the supplied lane order."""
    usable_x = BOARD_HEIGHT - 2 * trim_loss
    sheets: list[dict] = []
    for lane in lanes:
        lane_width = _r1(lane["lane_width"])
        if not sheets:
            sheets.append(_new_t0_sheet(usable_x))
        sheet = sheets[-1]
        needed = lane_width + (SAW_KERF if sheet["lanes"] else 0.0)
        if needed > sheet["remaining_x"] + 1e-6:
            sheet = _new_t0_sheet(usable_x)
            sheets.append(sheet)
            needed = lane_width
        position = 0.0 if not sheet["lanes"] else sheet["lanes"][-1]["t0_strip_position"] + sheet["lanes"][-1]["lane_width"] + SAW_KERF
        placed_lane = {**lane, "source": "T0", "source_board_type": lane.get("source_board_type") or "T0",
                       "t0_strip_position": _r1(position)}
        sheet["lanes"].append(placed_lane)
        sheet["remaining_x"] = _r1(sheet["remaining_x"] - needed)
    return sheets


def _sheet_signature(sheet: dict) -> tuple[str, ...]:
    return tuple(str(lane["pattern_key"]) for lane in sheet["lanes"])


def stack_identical_vertical_sheets(sheets: list[dict], max_stack: int = MAX_STACK) -> list[dict]:
    """Merge identical lane layouts into machine passes no larger than ``max_stack``."""
    by_signature: dict[tuple[str, ...], list[dict]] = defaultdict(list)
    for sheet in sheets:
        by_signature[_sheet_signature(sheet)].append(sheet)

    stacked: list[dict] = []
    for matching_sheets in by_signature.values():
        for index in range(0, len(matching_sheets), max_stack):
            group = matching_sheets[index:index + max_stack]
            representative = {**group[0], "t0_sheet_stack": len(group)}
            if len(group) > 1:
                representative["t0_stacked_layers"] = [sheet["lanes"] for sheet in group[1:]]
            stacked.append(representative)
    return stacked
