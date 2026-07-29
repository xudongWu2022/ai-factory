"""Pure lane planning for the landscape vertical-rip cutting strategy."""

from __future__ import annotations

import json
import os
from collections import Counter, defaultdict

from cutting.efficient import (
    DEFAULT_BOX_COLOR,
    _validate_cut_result,
    load_inventory,
    load_parts,
    normalize_thickness,
    rebalance_for_cross_cut_stacks,
)
from cutting.t0 import plan_shared_rip_stacks
from cutting.grain import annotate_grain_output, assert_grain_result, is_grain_locked

from .constants import BOARD_HEIGHT, MAX_STACK, SAW_KERF, T0_WIDTH
from .crosscut_rebalance import rebalance_crosscut_strips_in_place
from .primitives import (
    _assert_stack_caps,
    _cut_length,
    _cut_width,
    _is_stretcher_width,
    _material_tag,
    _normalize_part,
    _r1,
    _stamp_stack_meta,
    _strip_thickness,
    _t0_board_type,
)
from .stretcher_board import plan_sequential_stretcher_boards
from .strips import _board_from_strip, _refresh_strip_pattern
from .t0_packer import (
    _build_material_inventory,
    _bundle_into_stacks,
    _finalize_t0_sheets,
)


LANDSCAPE_ORIENTATION = "landscape_long_axis"
PORTRAIT_ORIENTATION = "portrait_width_axis"
ENGINE_FINGERPRINT = "vertical-rip-stack/v5"


def _is_stretcher(part: dict) -> bool:
    return _is_stretcher_width(_r1(part.get("cut_width") or part.get("Width") or 0))


def _unplaced_stretcher_issue(part: dict) -> dict:
    return {
        "part_id": part.get("part_id", "?"),
        "cab_id": part.get("cab_id", "?"),
        "component": part.get("component", "Stretcher"),
        "Height": part.get("Height"),
        "Width": part.get("Width"),
        "color": part.get("color", DEFAULT_BOX_COLOR),
        "deferred": True,
        "reason": "拉条长度超过专用大板扫边后的可用长度",
    }


def _rebalance_vertical_stretcher_strips(
    strips: list[dict],
    color: str,
    trim_loss: float,
) -> list[dict]:
    """Build dynamic portrait cross-cut takes after dedicated T0 ripping."""
    rebalance_crosscut_strips_in_place(
        strips,
        axis_length=_cut_length,
        lane_fill_width=_cut_width,
        board_length=BOARD_HEIGHT,
        trim_loss=trim_loss,
        pool_key=lambda strip: (
            str(strip.get("t0_sheet_id", "")),
            _r1(strip.get("strip_width", 0)),
            str(strip.get("color", color)),
            bool(strip.get("no_trim")),
            _r1(strip.get("usable_length", BOARD_HEIGHT)),
        ),
        refresh_strip=_refresh_strip_pattern,
    )
    _bundle_into_stacks(strips, pattern_prefix=f"VRS-STRETCHER-{color}-")
    return strips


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


def _min_sheet_count(parts: list[dict], lanes_per_sheet: int, usable_cross: float) -> int:
    """Feasible minimum number of sheets, each holding at most ``lanes_per_sheet`` lanes."""
    sheets: list[list[list]] = []  # sheet -> lanes -> [parts, used_cross]
    for part in parts:
        width = _r1(part["cut_width"])
        placed = False
        for sheet in sheets:
            for lane in sheet:
                if lane[1] + width + SAW_KERF <= usable_cross + 1e-6:
                    lane[0].append(part)
                    lane[1] += width + SAW_KERF
                    placed = True
                    break
            if placed:
                break
            if len(sheet) < lanes_per_sheet:
                sheet.append([[part], width])
                placed = True
                break
        if not placed:
            sheets.append([[[part], width]])
    return max(1, len(sheets))


def _even_split_into_lanes(parts: list[dict], lane_count: int, usable_cross: float) -> list[list[dict]] | None:
    """Spread parts across ``lane_count`` lanes, widest-first onto the lightest lane.

    This longest-processing-time balance turns an identical part set into an
    identical lane split, so the sheets built from equal groups share a
    signature and stack.  Returns ``None`` if a part cannot be placed.
    """
    lanes: list[list[dict]] = [[] for _ in range(lane_count)]
    used = [0.0] * lane_count
    for part in sorted(parts, key=lambda item: (-_r1(item["cut_width"]), item["part_id"])):
        width = _r1(part["cut_width"])
        for lane_index in sorted(range(lane_count), key=lambda idx: used[idx]):
            extra = width + (SAW_KERF if lanes[lane_index] else 0.0)
            if used[lane_index] + extra <= usable_cross + 1e-6:
                lanes[lane_index].append(part)
                used[lane_index] += extra
                break
        else:
            return None
    return [lane for lane in lanes if lane]


def _sheet_lane_signature(sheet: list[list[dict]]) -> tuple[str, ...]:
    keys = []
    for lane_parts in sheet:
        widths = "+".join(str(_r1(part["cut_width"])) for part in lane_parts)
        keys.append(widths)
    return tuple(keys)


def _stack_plan_score(sheets: list[list[list[dict]]]) -> tuple[int, int]:
    """Stack value first (×1 contributes 0), then fewer sheets."""
    counts = Counter(_sheet_lane_signature(sheet) for sheet in sheets)
    stack_value = 0
    for count in counts.values():
        remaining = count
        while remaining >= 2:
            chunk = min(MAX_STACK, remaining)
            stack_value += chunk * chunk
            remaining -= chunk
    return (stack_value, -len(sheets))


def _split_sheet_from_parts(
    parts: list[dict],
    lanes_per_sheet: int,
    usable_cross: float,
) -> list[list[dict]] | None:
    for lane_count in range(1, lanes_per_sheet + 1):
        candidate = _even_split_into_lanes(parts, lane_count, usable_cross)
        if candidate is not None and len(candidate) <= lanes_per_sheet:
            return candidate
    return None


def _divide_into_identical_groups(parts: list[dict], stack_n: int) -> list[list[dict]] | None:
    """Split parts into ``stack_n`` groups with identical cut-width multisets."""
    by_width: dict[float, list[dict]] = defaultdict(list)
    for part in parts:
        by_width[_r1(part["cut_width"])].append(part)
    if any(len(group) % stack_n for group in by_width.values()):
        return None
    groups: list[list[dict]] = [[] for _ in range(stack_n)]
    for width in sorted(by_width, reverse=True):
        pool = sorted(by_width[width], key=lambda item: item["part_id"])
        chunk = len(pool) // stack_n
        for index in range(stack_n):
            groups[index].extend(pool[index * chunk:(index + 1) * chunk])
    return groups


def _lpt_length_sheets(
    parts: list[dict],
    lanes_per_sheet: int,
    usable_cross: float,
) -> list[list[list[dict]]] | None:
    ordered = sorted(parts, key=lambda item: (-_r1(item["cut_width"]), item["part_id"]))
    sheet_count = _min_sheet_count(ordered, lanes_per_sheet, usable_cross)
    buckets: list[list[dict]] = [[] for _ in range(sheet_count)]
    loads = [0.0] * sheet_count
    for part in ordered:
        target = min(range(sheet_count), key=lambda idx: loads[idx])
        buckets[target].append(part)
        loads[target] += _r1(part["cut_width"])

    sheets: list[list[list[dict]]] = []
    for bucket in buckets:
        split = _split_sheet_from_parts(bucket, lanes_per_sheet, usable_cross)
        if split is None:
            return None
        sheets.append(split)
    sheets.sort(key=lambda sheet: -len(sheet))
    return sheets


def _stack_first_length_sheets(
    parts: list[dict],
    lanes_per_sheet: int,
    usable_cross: float,
) -> list[list[list[dict]]] | None:
    """Prefer a plan with real ×N stacks when that beats plain LPT density."""
    baseline = _lpt_length_sheets(parts, lanes_per_sheet, usable_cross)
    if baseline is None:
        return None
    best = baseline
    best_score = _stack_plan_score(baseline)
    baseline_sheets = len(baseline)
    ordered = sorted(parts, key=lambda item: (-_r1(item["cut_width"]), item["part_id"]))

    for rem_count in range(0, len(ordered) - 1):
        core = ordered[:len(ordered) - rem_count]
        remainder = ordered[len(ordered) - rem_count:] if rem_count else []
        max_stack_n = min(MAX_STACK, len(core) // 2)
        for stack_n in range(max_stack_n, 1, -1):
            if len(core) % stack_n:
                continue
            groups = _divide_into_identical_groups(core, stack_n)
            if groups is None:
                continue
            core_sheets: list[list[list[dict]]] = []
            signature = None
            feasible = True
            for group in groups:
                split = _split_sheet_from_parts(group, lanes_per_sheet, usable_cross)
                if split is None:
                    feasible = False
                    break
                sig = _sheet_lane_signature(split)
                if signature is None:
                    signature = sig
                elif sig != signature:
                    feasible = False
                    break
                core_sheets.append(split)
            if not feasible:
                continue
            rem_sheets: list[list[list[dict]]] = []
            if remainder:
                rem_plan = _lpt_length_sheets(remainder, lanes_per_sheet, usable_cross)
                if rem_plan is None:
                    continue
                rem_sheets = rem_plan
            candidate = core_sheets + rem_sheets
            # Never spend an extra T0 just to manufacture a stack signature.
            if len(candidate) > baseline_sheets:
                continue
            score = _stack_plan_score(candidate)
            if score > best_score:
                best = candidate
                best_score = score
    best.sort(key=lambda sheet: -len(sheet))
    return best


def _balanced_length_sheets(
    parts: list[dict],
    lanes_per_sheet: int,
    usable_cross: float,
) -> list[list[list[dict]]] | None:
    """Deal one length group into stack-first sheets of identical lanes.

    Tries LPT balance, then stack-first extractions that set leftover parts
    aside when doing so raises stack value (×N identical sheets) without
    increasing the sheet count over the denser baseline.
    """
    return _stack_first_length_sheets(parts, lanes_per_sheet, usable_cross)


def _dense_length_lanes(
    lane_width: float,
    parts: list[dict],
    color: str,
    usable_cross: float,
) -> list[dict]:
    """Original greedy fill — a correctness-preserving fallback."""
    lanes: list[dict] = []
    current: list[dict] = []
    used = 0.0
    for part in sorted(parts, key=lambda item: (-_r1(item["cut_width"]), item["part_id"])):
        needed = _r1(part["cut_width"]) + (SAW_KERF if current else 0.0)
        if current and used + needed > usable_cross + 1e-6:
            lanes.append(_vertical_lane(lane_width, current, color, usable_cross))
            current, used, needed = [], 0.0, _r1(part["cut_width"])
        current.append(part)
        used += needed
    if current:
        lanes.append(_vertical_lane(lane_width, current, color, usable_cross))
    return lanes


def build_vertical_lanes(parts: list[dict], color: str, trim_loss: float) -> tuple[list[dict], list[dict]]:
    """Pack cross-cuts into balanced, stackable lanes ripped along the X axis.

    Same-length parts are dealt into balanced sheets rather than greedily
    over-filling one lane and stranding a half-empty remainder.  Equal groups
    then emerge as identical sheets that stack ×2/×4 downstream.
    """
    usable_cross_length = T0_WIDTH - 2 * trim_loss
    usable_lane_width = BOARD_HEIGHT - 2 * trim_loss
    by_lane_width: dict[float, list[dict]] = defaultdict(list)
    oversized: list[dict] = []
    for part in parts:
        lane_width = _r1(part["cut_length"])
        cross_length = _r1(part["cut_width"])
        if lane_width > usable_lane_width or cross_length > usable_cross_length:
            oversized.append(part)
        else:
            by_lane_width[lane_width].append(part)

    lanes: list[dict] = []
    for lane_width in sorted(by_lane_width, reverse=True):
        group = by_lane_width[lane_width]
        lanes_per_sheet = max(1, int((usable_lane_width + SAW_KERF) // (lane_width + SAW_KERF)))
        sheets = _balanced_length_sheets(group, lanes_per_sheet, usable_cross_length)
        if sheets is None:
            lanes.extend(_dense_length_lanes(lane_width, group, color, usable_cross_length))
            continue
        for sheet in sheets:
            for lane_index, lane_parts in enumerate(sheet):
                lane = _vertical_lane(lane_width, lane_parts, color, usable_cross_length)
                if lane_index == 0:
                    lane["_sheet_start"] = True
                lanes.append(lane)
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
        # T1 strips inherit grain along their 2438.4mm height. This landscape
        # strategy maps lane_width to the stock's short width, so using T1 for
        # a locked grain part would put its required cut_length across grain.
        if not force_t0_start and not any(is_grain_locked(part) for part in lane.get("parts", [])):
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


def _vertical_cross_length(part: dict) -> float:
    return float(part.get("cut_width") or part.get("Width") or 0)


def _vertical_lane_width(part: dict) -> float:
    return float(part.get("cut_length") or part.get("Height") or 0)


def _refresh_vertical_lane(lane: dict, color: str, usable_cross: float) -> None:
    refreshed = _vertical_lane(
        lane["lane_width"],
        lane.get("parts", []),
        color,
        usable_cross,
    )
    for key in (
        "pattern_key",
        "used_cross_length",
        "usable_cross_length",
        "color",
    ):
        lane[key] = refreshed[key]


def _rebalance_vertical_t0_sheet_lanes(
    sheets: list[dict],
    color: str,
    trim_loss: float,
) -> list[dict]:
    """Dynamically average compatible T1 lanes inside each packed T0."""
    usable_cross = T0_WIDTH - 2 * trim_loss
    for sheet in sheets:
        rebalance_crosscut_strips_in_place(
            sheet.get("lanes", []),
            axis_length=_vertical_cross_length,
            lane_fill_width=_vertical_lane_width,
            board_length=T0_WIDTH,
            trim_loss=trim_loss,
            pool_key=lambda lane: (
                _r1(lane.get("lane_width", 0)),
                str(lane.get("color", color)),
                LANDSCAPE_ORIENTATION,
            ),
            refresh_strip=lambda lane: _refresh_vertical_lane(
                lane,
                color,
                usable_cross,
            ),
        )
    return sheets


def _rebalance_vertical_inventory_lanes(
    lanes: list[dict],
    color: str,
    trim_loss: float,
) -> list[dict]:
    """Dynamically equalize compatible T1 lanes after inventory allocation."""
    by_context: dict[tuple, list[dict]] = defaultdict(list)
    for lane in lanes:
        context = (
            _r1(lane["lane_width"]),
            str(lane.get("source_board_type", "")),
            lane.get("rip_from"),
            lane.get("rip_leftover"),
        )
        by_context[context].append(lane)

    rebalanced: list[dict] = []
    usable_cross = T0_WIDTH - 2 * trim_loss
    for context in sorted(by_context, key=str):
        matching = by_context[context]
        layouts = rebalance_for_cross_cut_stacks(
            matching,
            _vertical_cross_length,
            _vertical_lane_width,
            T0_WIDTH,
            trim_loss=trim_loss,
        )
        sample = matching[0]
        for layout in layouts:
            lane = _vertical_lane(
                sample["lane_width"],
                layout["parts"],
                color,
                usable_cross,
            )
            lane.update({
                "source": sample.get("source"),
                "source_board_type": sample.get("source_board_type"),
            })
            for key in ("rip_from", "rip_leftover"):
                if sample.get(key) is not None:
                    lane[key] = sample[key]
            rebalanced.append(lane)
    return rebalanced


def _new_t0_sheet(usable_x: float) -> dict:
    return {
        "layout_orientation": LANDSCAPE_ORIENTATION,
        "x_axis_mm": BOARD_HEIGHT,
        "y_axis_mm": T0_WIDTH,
        "lanes": [],
        "remaining_x": _r1(usable_x),
        "t0_sheet_stack": 1,
    }


def _strip_sheet_meta(lane: dict) -> dict:
    return {k: v for k, v in lane.items() if k != "_sheet_start"}


def _lane_x_needed(lane: dict, sheet_has_lanes: bool) -> float:
    return _r1(lane["lane_width"]) + (SAW_KERF if sheet_has_lanes else 0.0)


def _place_lane_on_sheet(sheet: dict, lane: dict) -> None:
    needed = _lane_x_needed(lane, bool(sheet["lanes"]))
    position = (
        0.0
        if not sheet["lanes"]
        else sheet["lanes"][-1]["t0_strip_position"] + sheet["lanes"][-1]["lane_width"] + SAW_KERF
    )
    placed_lane = _strip_sheet_meta(lane)
    placed_lane.update({
        "source": "T0",
        "source_board_type": lane.get("source_board_type") or "T0",
        "t0_strip_position": _r1(position),
    })
    sheet["lanes"].append(placed_lane)
    sheet["remaining_x"] = _r1(sheet["remaining_x"] - needed)


def _split_sheet_units(lanes: list[dict]) -> list[list[dict]]:
    """Group lanes into the balanced sheet units marked by ``_sheet_start``."""
    units: list[list[dict]] = []
    current: list[dict] = []
    for lane in lanes:
        if lane.get("_sheet_start") and current:
            units.append(current)
            current = []
        current.append(lane)
    if current:
        units.append(current)
    return units


def _unit_signature(unit: list[dict]) -> tuple[str, ...]:
    return tuple(str(lane["pattern_key"]) for lane in unit)


def _fill_stack_residuals(
    locked_units: list[list[dict]],
    orphan_lanes: list[dict],
) -> list[dict]:
    """Fill stack-group leftover X with orphan lanes, full ×N first then partial.

    Full fill (same lane on every copy) keeps the ×N signature.  When fewer
    than N matching orphans remain, fill only that subset so leftover space
    still absorbs stackable rips and avoids an extra orphan board.
    """
    if not locked_units or not orphan_lanes:
        return orphan_lanes

    remaining_orphans = list(orphan_lanes)
    # Worklist of mutually identical unit groups (rebuilt after partial fills).
    pending_groups: list[list[list[dict]]] = []
    by_signature: dict[tuple[str, ...], list[list[dict]]] = defaultdict(list)
    for unit in locked_units:
        by_signature[_unit_signature(unit)].append(unit)
    pending_groups.extend(group for group in by_signature.values() if len(group) >= 1)

    while pending_groups and remaining_orphans:
        group = pending_groups.pop(0)
        stack_n = len(group)
        residual = group[0][0].get("_unit_residual_x")
        if residual is None or residual <= SAW_KERF + 1e-6:
            continue

        by_pattern: dict[str, list[dict]] = defaultdict(list)
        for lane in remaining_orphans:
            by_pattern[str(lane["pattern_key"])].append(lane)

        best_pattern = None
        best_use = 0
        best_score = None
        for pattern, candidates in by_pattern.items():
            lane = candidates[0]
            needed = _lane_x_needed(lane, sheet_has_lanes=True)
            if needed > residual + 1e-6:
                continue
            use = min(len(candidates), stack_n)
            if use < 1:
                continue
            # Full-group fill first, then larger partial fills, then wider lanes.
            score = (use == stack_n, use, _r1(lane["lane_width"]))
            if best_score is None or score > best_score:
                best_pattern = pattern
                best_use = use
                best_score = score

        if best_pattern is None:
            continue

        chosen = by_pattern[best_pattern][:best_use]
        chosen_ids = {id(lane) for lane in chosen}
        remaining_orphans = [lane for lane in remaining_orphans if id(lane) not in chosen_ids]
        needed = _lane_x_needed(chosen[0], sheet_has_lanes=True)
        filled = group[:best_use]
        untouched = group[best_use:]
        for unit, lane in zip(filled, chosen):
            unit.append(dict(lane))
            unit[0]["_unit_residual_x"] = _r1(unit[0]["_unit_residual_x"] - needed)
        # Filled copies may accept more of the same pattern; untouched keep
        # their prior signature and can fill independently.
        if len(filled) >= 1:
            pending_groups.append(filled)
        if len(untouched) >= 1:
            pending_groups.append(untouched)

    return remaining_orphans


def _pack_lanes_ffd(lanes: list[dict], usable_x: float) -> list[dict]:
    """First-fit decreasing by lane width into shared T0 sheets."""
    ordered = sorted(
        (_strip_sheet_meta(lane) for lane in lanes),
        key=lambda lane: (-_r1(lane["lane_width"]), str(lane["pattern_key"])),
    )
    sheets: list[dict] = []
    for lane in ordered:
        placed = False
        for sheet in sheets:
            needed = _lane_x_needed(lane, bool(sheet["lanes"]))
            if needed <= sheet["remaining_x"] + 1e-6:
                _place_lane_on_sheet(sheet, lane)
                placed = True
                break
        if not placed:
            sheet = _new_t0_sheet(usable_x)
            _place_lane_on_sheet(sheet, lane)
            sheets.append(sheet)
    return sheets


def _pack_locked_stack_units(units: list[list[dict]], usable_x: float) -> list[dict]:
    """Keep identical multi-copy units on dedicated sheets, fill residuals, FFD orphans."""
    signature_counts = Counter(_unit_signature(unit) for unit in units)
    locked_units: list[list[dict]] = []
    orphan_units: list[list[dict]] = []
    for unit in units:
        clean = [_strip_sheet_meta(lane) for lane in unit]
        if signature_counts[_unit_signature(unit)] >= 2:
            used = sum(
                _r1(lane["lane_width"]) + (SAW_KERF if index else 0.0)
                for index, lane in enumerate(clean)
            )
            clean[0]["_unit_residual_x"] = _r1(usable_x - used)
            locked_units.append(clean)
        else:
            orphan_units.append(clean)

    orphan_lanes = [lane for unit in orphan_units for lane in unit]
    orphan_lanes = _fill_stack_residuals(locked_units, orphan_lanes)

    sheets: list[dict] = []
    for unit in locked_units:
        sheet = _new_t0_sheet(usable_x)
        for lane in unit:
            placed = {k: v for k, v in lane.items() if k != "_unit_residual_x"}
            _place_lane_on_sheet(sheet, placed)
        sheets.append(sheet)

    sheets.extend(_pack_lanes_ffd(orphan_lanes, usable_x))
    return sheets


def pack_vertical_t0_lanes(lanes: list[dict], trim_loss: float) -> list[dict]:
    """Rip T0 sheets along X, preferring fewer physical boards over empty stacks.

    Identical multi-copy units may lock onto their own sheets so ×N stacking
    survives — but only when that plan uses no more raw T0s than a plain
    density-first FFD of every lane.  Mixed-length leftovers that fit on the
    same board no longer force an extra sheet.
    """
    usable_x = BOARD_HEIGHT - 2 * trim_loss
    units = _split_sheet_units(lanes)
    if not units:
        return []

    locked_plan = _pack_locked_stack_units(units, usable_x)
    dense_plan = _pack_lanes_ffd(
        [lane for unit in units for lane in unit],
        usable_x,
    )
    # Sheet count wins. On a tie keep the lock plan so real ×N stacks survive.
    if len(dense_plan) < len(locked_plan):
        return dense_plan
    return locked_plan


def _sheet_signature(sheet: dict) -> tuple[str, ...]:
    return tuple(str(lane["pattern_key"]) for lane in sheet["lanes"])


def _sheet_rip_signature(sheet: dict) -> tuple[float, ...]:
    """Canonical T0 rip widths; cross-cut patterns are optimized separately."""
    return tuple(sorted((_r1(lane["lane_width"]) for lane in sheet["lanes"]), reverse=True))


def _rebuild_vertical_sheet(
    parts: list[dict],
    rip_widths: tuple[float, ...],
    color: str,
    trim_loss: float,
) -> dict | None:
    """Repack one averaged part layer onto an unchanged T0 rip layout."""
    usable_x = BOARD_HEIGHT - 2 * trim_loss
    usable_cross = T0_WIDTH - 2 * trim_loss
    width_counts = Counter(rip_widths)
    lanes: list[dict] = []
    for lane_width in sorted(width_counts, reverse=True):
        matching_parts = [
            part for part in parts
            if _r1(_vertical_lane_width(part)) == lane_width
        ]
        split = _even_split_into_lanes(
            matching_parts,
            width_counts[lane_width],
            usable_cross,
        )
        if split is None or len(split) != width_counts[lane_width]:
            return None
        lanes.extend(
            _vertical_lane(lane_width, lane_parts, color, usable_cross)
            for lane_parts in split
        )

    sheet = _new_t0_sheet(usable_x)
    for lane in lanes:
        _place_lane_on_sheet(sheet, lane)
    return sheet


def rebalance_vertical_sheets_for_stacks(
    sheets: list[dict],
    trim_loss: float,
) -> list[dict]:
    """Average cross-cut demand across equal T0 rip layouts before stacking.

    Raw sheets are only candidates when their rip-width sequence is the same.
    Within a 2–4 sheet candidate, every complete part-size quantity must divide
    evenly.  Each averaged layer is then physically re-packed into the original
    number of lanes; a failed fit falls back to the untouched sheets.
    """
    by_rip_layout: dict[tuple[float, ...], list[dict]] = defaultdict(list)
    for sheet in sheets:
        by_rip_layout[_sheet_rip_signature(sheet)].append(sheet)

    optimized: list[dict] = []
    for rip_widths in sorted(by_rip_layout, reverse=True):
        matching = by_rip_layout[rip_widths]
        if len(matching) < 2:
            optimized.extend(matching)
            continue

        containers = [
            {
                "parts": [
                    part
                    for lane in sheet["lanes"]
                    for part in lane["parts"]
                ]
            }
            for sheet in matching
        ]
        layouts = rebalance_for_cross_cut_stacks(
            containers,
            _vertical_cross_length,
            _vertical_lane_width,
            T0_WIDTH,
            trim_loss=trim_loss,
        )
        color = next(
            (
                str(lane.get("color"))
                for sheet in matching
                for lane in sheet["lanes"]
                if lane.get("color")
            ),
            DEFAULT_BOX_COLOR,
        )
        rebuilt = [
            _rebuild_vertical_sheet(layout["parts"], rip_widths, color, trim_loss)
            for layout in layouts
        ]
        if any(sheet is None for sheet in rebuilt):
            optimized.extend(matching)
        else:
            optimized.extend(sheet for sheet in rebuilt if sheet is not None)
    return optimized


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


def _stack_inventory_lanes(lanes: list[dict], color: str) -> None:
    """Stamp compatible inventory lanes with normal stack metadata."""
    by_pattern: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for lane in lanes:
        by_pattern[(str(lane.get("source_board_type", "")), str(lane["pattern_key"]))].append(lane)

    group_index = 1
    for matching_lanes in by_pattern.values():
        for start in range(0, len(matching_lanes), MAX_STACK):
            group = matching_lanes[start:start + MAX_STACK]
            stack_group_id = f"VRS-INV-{color}-{group_index:03d}"
            for layer, lane in enumerate(group):
                _stamp_stack_meta(
                    lane,
                    stack_group_id=stack_group_id,
                    layers=len(group),
                    gang=1,
                    layer_index=layer,
                )
            group_index += 1


def _board_from_vertical_lane(lane: dict, board_type: str, index: int, trim_loss: float) -> dict:
    lane_width = _r1(lane["lane_width"])
    parts = lane["parts"]
    parts_total_length = sum(float(part.get("cut_width") or part.get("Width") or 0) for part in parts)
    parts_total_area = sum(
        float(part.get("cut_length") or part.get("Height") or 0)
        * float(part.get("cut_width") or part.get("Width") or 0)
        for part in parts
    )
    kerf_total = max(0, len(parts) - 1) * SAW_KERF
    usable_length = T0_WIDTH - 2 * trim_loss
    board_area = lane_width * T0_WIDTH
    waste = usable_length * lane_width - parts_total_area - kerf_total * lane_width
    color = lane.get("color", DEFAULT_BOX_COLOR)
    thickness = _strip_thickness(lane)

    board = {
        "board_id": f"{board_type}-{_material_tag(color, thickness)}-V{index:03d}",
        "board": board_type,
        "board_type": board_type,
        "board_size": f"{lane_width} × {T0_WIDTH}",
        "strip_width": lane_width,
        "rip_width": lane_width,
        "color": color,
        "thickness": thickness,
        "parts": [_normalize_part(part, color) for part in parts],
        "trim_loss": trim_loss,
        "saw_kerf": SAW_KERF,
        "cuts": len(parts),
        "parts_total_length": round(parts_total_length, 1),
        "parts_total_area": round(parts_total_area, 1),
        "board_area": round(board_area, 1),
        "kerf_total": round(kerf_total, 1),
        "usable_length": round(usable_length, 1),
        "waste": round(max(0.0, waste), 1),
        "utilization": round(parts_total_area / board_area if board_area > 0 else 0, 4),
        "source": lane["source"],
        "t0_sheet_id": lane.get("t0_sheet_id"),
        "t0_strip_position": lane.get("t0_strip_position"),
        "stack_group_id": lane["stack_group_id"],
        "stack_size": lane["stack_size"],
        "stack_layers": lane.get("stack_layers", lane["stack_size"]),
        "stack_gang": lane.get("stack_gang", 1),
        "stack_layer": lane["stack_layer"],
        "layout_orientation": LANDSCAPE_ORIENTATION,
        "stack_pattern_key": lane.get("stack_pattern_key") or lane.get("pattern_key"),
    }
    for key in ("rip_from", "rip_leftover"):
        if key in lane:
            board[key] = lane[key]
    return board


def _oversized_issue(part: dict) -> dict:
    return {
        "part_id": part.get("part_id", "?"),
        "cab_id": part.get("cab_id", "?"),
        "component": part.get("component", "?"),
        "Height": part.get("Height"),
        "Width": part.get("Width"),
        "color": part.get("color", DEFAULT_BOX_COLOR),
        "reason": (
            f"尺寸 {part.get('Height')}×{part.get('Width')}mm 超过纵向开料范围 "
            f"{BOARD_HEIGHT}×{T0_WIDTH}mm"
        ),
    }


def _validate_landscape_result(
    output: dict,
    cabinet_breakdown: dict | None,
    total_parts_required: int,
    oversized_parts: list[dict],
) -> None:
    """Project landscape axes onto the portrait validator, then restore output."""
    part_dimensions: list[tuple[dict, float, float]] = []
    board_geometry: list[tuple[dict, float, float]] = []
    scale = T0_WIDTH / BOARD_HEIGHT
    for board in output["boards"]:
        if board.get("layout_orientation") != LANDSCAPE_ORIENTATION:
            continue
        position = board.get("t0_strip_position")
        if position is not None:
            board_geometry.append((board, position, board["strip_width"]))
            board["t0_strip_position"] = position * scale
            board["strip_width"] = board["strip_width"] * scale
        for part in board["parts"]:
            cut_length = part["cut_length"]
            cut_width = part["cut_width"]
            part_dimensions.append((part, cut_length, cut_width))
            part["cut_length"] = cut_width
            part["cut_width"] = cut_length

    try:
        _validate_cut_result(output, cabinet_breakdown, total_parts_required, oversized_parts)
    finally:
        for part, cut_length, cut_width in part_dimensions:
            part["cut_length"] = cut_length
            part["cut_width"] = cut_width
        for board, position, strip_width in board_geometry:
            board["t0_strip_position"] = position
            board["strip_width"] = strip_width


def run_engine(
    parts_path: str,
    inventory_path: str | None = None,
    output_path: str = "output/cut_result.json",
    cabinet_breakdown: dict | None = None,
    force_t0_start: bool = False,
    trim_loss_mm: float = 5,
):
    """Run the landscape long-axis vertical-rip strategy."""
    trim_loss = max(0.0, float(trim_loss_mm))
    parts, skipped_rows = load_parts(parts_path)
    grain_expected_parts = list(parts)
    inventory_by_material = load_inventory(inventory_path)
    if not inventory_by_material:
        raise RuntimeError("Inventory is empty")

    # Partition by (color, thickness) — see cutting.stack.engine for why the
    # two must never share a sheet, a stack, or an inventory row.
    parts_by_material: dict[tuple[str, float], list[dict]] = defaultdict(list)
    for part in parts:
        material = (part.get("color", DEFAULT_BOX_COLOR), normalize_thickness(part.get("thickness")))
        parts_by_material[material].append(part)

    boards: list[dict] = []
    t0_plan_sheets: list[dict] = []
    rip_stack_groups: list[dict] = []
    oversized_parts: list[dict] = []
    unplaced_stretchers: list[dict] = []
    inventory_used: dict[str, int] = {}
    inventory_shortage: list[dict] = []
    board_type_counts: dict[str, int] = defaultdict(int)
    by_color: dict[str, dict] = {}
    by_material: list[dict] = []
    sheet_index = 1
    board_index = 1

    for (color, thickness), color_parts in parts_by_material.items():
        material_tag = _material_tag(color, thickness)
        color_inventory = _build_material_inventory(color, thickness, inventory_by_material)
        stretcher_parts = [part for part in color_parts if _is_stretcher(part)]
        normal_parts = [part for part in color_parts if not _is_stretcher(part)]
        lanes, color_oversized = build_vertical_lanes(normal_parts, color, trim_loss)
        oversized_parts.extend(color_oversized)
        inventory_lanes, t0_lanes, color_inventory_used = allocate_vertical_lanes(
            lanes,
            color_inventory,
            force_t0_start=force_t0_start,
        )
        inventory_lanes = _rebalance_vertical_inventory_lanes(
            inventory_lanes,
            color,
            trim_loss,
        )
        _stack_inventory_lanes(inventory_lanes, color)

        color_boards: list[dict] = []
        for lane in inventory_lanes:
            board_type = lane["source_board_type"]
            board = _board_from_vertical_lane(lane, board_type, board_index, trim_loss)
            boards.append(board)
            color_boards.append(board)
            board_type_counts[board_type] += 1
            board_index += 1

        for board_type, count in color_inventory_used.items():
            key = f"{board_type}|{color}|{thickness}mm"
            inventory_used[key] = inventory_used.get(key, 0) + count

        t0_board_type = _t0_board_type(color_inventory)
        normal_t0_sheets = pack_vertical_t0_lanes(t0_lanes, trim_loss)
        normal_t0_sheets = _rebalance_vertical_t0_sheet_lanes(
            normal_t0_sheets,
            color,
            trim_loss,
        )
        normal_t0_sheets = rebalance_vertical_sheets_for_stacks(
            normal_t0_sheets,
            trim_loss,
        )
        dedicated_stretcher_sheets, color_unplaced_stretchers = plan_sequential_stretcher_boards(
            stretcher_parts, color, trim_loss
        )
        unplaced_stretchers.extend(color_unplaced_stretchers)
        stacked_sheets = stack_identical_vertical_sheets(normal_t0_sheets, max_stack=MAX_STACK)
        color_physical_t0 = 0
        color_landscape_sheets: list[dict] = []
        for sheet in stacked_sheets:
            stack_count = int(sheet.get("t0_sheet_stack", 1))
            color_physical_t0 += stack_count
            sheet_id = f"{t0_board_type}-{color}-{sheet_index:03d}"
            sheet_index += 1
            layer_lanes = [sheet["lanes"], *sheet.get("t0_stacked_layers", [])]
            for layer_index, physical_lanes in enumerate(layer_lanes):
                for lane_index, lane in enumerate(physical_lanes):
                    lane["t0_sheet_id"] = sheet_id
                    lane["source_board_type"] = t0_board_type
                    lane["board_type"] = t0_board_type
                    lane["strip_label"] = t0_board_type
                    lane["stack_group_id"] = f"VRS-{sheet_id}-L{lane_index + 1:02d}"
                    _stamp_stack_meta(
                        lane,
                        stack_group_id=lane["stack_group_id"],
                        layers=stack_count,
                        gang=1,
                        layer_index=layer_index,
                        pattern_key=str(lane.get("pattern_key") or ""),
                    )
                    board = _board_from_vertical_lane(lane, t0_board_type, board_index, trim_loss)
                    boards.append(board)
                    color_boards.append(board)
                    board_type_counts[t0_board_type] += 1
                    board_index += 1

            lane_width_total = sum(float(lane["lane_width"]) for lane in sheet["lanes"])
            sheet_entry = {
                "sheet_id": sheet_id,
                "color": color,
                "thickness": thickness,
                "t0_size": f"{BOARD_HEIGHT} × {T0_WIDTH}",
                "layout_orientation": LANDSCAPE_ORIENTATION,
                "x_axis_mm": BOARD_HEIGHT,
                "y_axis_mm": T0_WIDTH,
                "t0_sheet_stack": stack_count,
                "trim_loss": trim_loss,
                "lanes": sheet["lanes"],
                "strips": sheet["lanes"],
                "strip_widths": [lane["lane_width"] for lane in sheet["lanes"]],
                "strip_count": len(sheet["lanes"]),
                "strips_total_width": round(lane_width_total, 1),
                "kerf_loss": round(max(0, len(sheet["lanes"]) - 1) * SAW_KERF, 1),
                "remaining_width": sheet["remaining_x"],
                "waste_width": sheet["remaining_x"],
                "utilization": round(lane_width_total / BOARD_HEIGHT, 4),
                "recovered_strips": [],
            }
            t0_plan_sheets.append(sheet_entry)
            color_landscape_sheets.append(sheet_entry)

        # ── 共同叠切 (shared rip): lane layouts that differ only in their
        # cross-cut contents still rip identically along the long axis, so the
        # raw sheets pile for that one pass and separate for the T1→T2 cuts.
        rip_stack_groups.extend(plan_shared_rip_stacks(
            color_landscape_sheets,
            material_tag,
            group_prefix="VRS-T0-RIP",
        ))

        # Every stretcher stays on a dedicated portrait sheet.  Sheets and
        # lanes are kept in sequential fill order, and this phase deliberately
        # bypasses both T0-sheet merging and cross-cut stack bundling.
        if dedicated_stretcher_sheets:
            dedicated_pack = _finalize_t0_sheets(
                dedicated_stretcher_sheets,
                color,
                color_inventory,
                trim_loss,
                sheet_index - 1,
                thickness,
            )
            _rebalance_vertical_stretcher_strips(
                dedicated_pack["t0_strips"],
                color,
                trim_loss,
            )
            for sheet_entry in dedicated_pack["t0_sheets"]:
                sheet_entry["layout_orientation"] = PORTRAIT_ORIENTATION
                t0_plan_sheets.append(sheet_entry)
                sheet_index += 1
            for strip in dedicated_pack["t0_strips"]:
                board = _board_from_strip(
                    strip, dedicated_pack["t0_board_type"], "T0", board_index, trim_loss
                )
                board["layout_orientation"] = PORTRAIT_ORIENTATION
                boards.append(board)
                color_boards.append(board)
                board_type_counts[dedicated_pack["t0_board_type"]] += 1
                board_index += 1
            color_physical_t0 += sum(
                int(sheet.get("t0_sheet_stack", 1))
                for sheet in dedicated_pack["t0_sheets"]
            )

        t0_stock = int(color_inventory.get(t0_board_type, {}).get("qty", 0))
        if color_physical_t0 > t0_stock:
            inventory_shortage.append({
                "board_type": t0_board_type,
                "color": color,
                "thickness": thickness,
                "needed": color_physical_t0,
                "stock": t0_stock,
                "shortage": color_physical_t0 - t0_stock,
            })

        color_parts_placed = sum(len(board["parts"]) for board in color_boards)
        color_parts_area = sum(board["parts_total_area"] for board in color_boards)
        color_t1_area = sum(
            board["board_area"] for board in color_boards if board["source"] == "inventory"
        )
        color_total_area = color_physical_t0 * BOARD_HEIGHT * T0_WIDTH + color_t1_area
        by_material.append({
            "color": color,
            "thickness": thickness,
            "parts_total": len(color_parts),
            "parts_placed": color_parts_placed,
            "total_parts_placed": color_parts_placed,
            "boards_used": len(color_boards),
            "t0_sheets_used": color_physical_t0,
            "t0_recovered_strips": 0,
            "overall_utilization": round(
                color_parts_area / color_total_area if color_total_area > 0 else 0,
                4,
            ),
            "parts_area": color_parts_area,
            "board_area": color_total_area,
        })

    # Roll material partitions up per colour so the UI colour filter keeps
    # working; single-thickness orders come out exactly as before.
    color_areas: dict[str, list[float]] = {}
    for entry in by_material:
        entry_color = entry["color"]
        if entry_color not in by_color:
            by_color[entry_color] = {
                k: v for k, v in entry.items()
                if k not in ("color", "thickness", "parts_area", "board_area")
            }
            by_color[entry_color]["thicknesses"] = [entry["thickness"]]
            color_areas[entry_color] = [entry["parts_area"], entry["board_area"]]
            continue
        target = by_color[entry_color]
        for key in ("parts_total", "parts_placed", "total_parts_placed",
                    "boards_used", "t0_sheets_used", "t0_recovered_strips"):
            target[key] += entry[key]
        target["thicknesses"].append(entry["thickness"])
        color_areas[entry_color][0] += entry["parts_area"]
        color_areas[entry_color][1] += entry["board_area"]
    for entry_color, (parts_area, board_area) in color_areas.items():
        by_color[entry_color]["overall_utilization"] = round(parts_area / board_area, 4) if board_area > 0 else 0
        by_color[entry_color]["thicknesses"] = sorted(set(by_color[entry_color]["thicknesses"]))

    total_parts_placed = sum(len(board["parts"]) for board in boards)
    total_parts_required = len(parts)
    total_parts_unmatched = len(oversized_parts) + len(unplaced_stretchers)
    total_physical_t0 = sum(int(sheet.get("t0_sheet_stack", 1)) for sheet in t0_plan_sheets)
    total_board_area = (
        total_physical_t0 * BOARD_HEIGHT * T0_WIDTH
        + sum(board["board_area"] for board in boards if board["source"] == "inventory")
    )
    total_parts_area = sum(board["parts_total_area"] for board in boards)
    cross_kerf_area = sum(board["kerf_total"] * board["strip_width"] for board in boards)
    rip_kerf_area = sum(
        sheet["kerf_loss"] * T0_WIDTH * int(sheet.get("t0_sheet_stack", 1))
        for sheet in t0_plan_sheets
    )
    total_waste = max(0.0, total_board_area - total_parts_area - cross_kerf_area - rip_kerf_area)
    stack_groups: dict[str, int] = {}
    for board in boards:
        # Track machine pile height (叠切), matching Text Cut Plan / Worker UI.
        pile = int(board.get("stack_layers") or board.get("stack_size", 1))
        stack_groups.setdefault(board["stack_group_id"], pile)
    stack_size_breakdown: dict[str, int] = defaultdict(int)
    for stack_size in stack_groups.values():
        stack_size_breakdown[str(stack_size)] += 1

    summary = {
        "total_parts_required": total_parts_required,
        "total_parts_placed": total_parts_placed,
        "total_parts_unmatched": total_parts_unmatched,
        "all_parts_cut": total_parts_placed == total_parts_required and total_parts_unmatched == 0,
        "strips_used": len(boards),
        "boards_used": len(boards),
        "t0_sheets_used": total_physical_t0,
        "t0_recovered_strips": 0,
        "inventory_used": inventory_used,
        "inventory_shortage": inventory_shortage,
        "board_type_breakdown": dict(board_type_counts),
        "by_color": by_color,
        "by_material": by_material,
        "thicknesses_used": sorted({entry["thickness"] for entry in by_material}),
        "total_parts_length": round(sum(board["parts_total_length"] for board in boards), 1),
        "total_trim_loss": round(sum(board["trim_loss"] for board in boards), 1),
        "total_kerf_loss": round(sum(board["kerf_total"] for board in boards), 1),
        "total_waste": round(total_waste, 1),
        "overall_utilization": round(total_parts_area / total_board_area if total_board_area > 0 else 0, 4),
        "config_trim_loss_mm": trim_loss,
        "config_saw_kerf_mm": SAW_KERF,
        "cut_mode": "t0_start" if force_t0_start else "inventory_first",
        "cut_algorithm": "vertical_rip_stack",
        "engine_fingerprint": ENGINE_FINGERPRINT,
        "max_stack": MAX_STACK,
        "stack_groups": len(stack_groups),
        "stack_passes": len(stack_groups),
        "stack_size_breakdown": dict(
            sorted(stack_size_breakdown.items(), key=lambda item: int(item[0]), reverse=True)
        ),
        "width_rip_count": sum(1 for board in boards if board.get("rip_from") is not None),
        "width_rip_recovered_count": 0,
        "production_flow": [
            "pack_regular_vertical_lanes",
            "pack_all_stretchers_on_dedicated_sheets",
            "fill_one_stretcher_sheet_before_next",
            "stretcher_layout_without_stacking",
        ],
    }
    if oversized_parts or unplaced_stretchers:
        summary["oversized_count"] = len(oversized_parts)
        summary["unplaced_stretcher_count"] = len(unplaced_stretchers)
        summary["warning"] = f"{total_parts_unmatched} parts could not be placed"

    issues = {
        "skipped_rows": [
            {"file": "parts.xlsx", "source": f"Row {row['row']}: {row['reason']}"}
            for row in skipped_rows
        ],
        "unmatched_parts": [_unplaced_stretcher_issue(part) for part in unplaced_stretchers],
        "oversized_parts": [_oversized_issue(part) for part in oversized_parts],
    }
    t0_plan = {
        "t0_sheets_needed": total_physical_t0,
        "t0_sheets": t0_plan_sheets,
        "rip_stack_groups": rip_stack_groups,
        "total_utilization": round(
            sum(sheet["utilization"] * int(sheet.get("t0_sheet_stack", 1)) for sheet in t0_plan_sheets)
            / total_physical_t0
            if total_physical_t0 > 0 else 0,
            4,
        ),
        "by_color": {
            color: {
                "t0_sheets_needed": data["t0_sheets_used"],
                "t0_recovered_strips": 0,
            }
            for color, data in by_color.items()
            if data["t0_sheets_used"] > 0
        },
    }
    output = {
        "summary": summary,
        "engine_fingerprint": ENGINE_FINGERPRINT,
        "issues": issues,
        "boards": boards,
        "t0_plan": t0_plan,
        "used_inventory": inventory_used,
        "recovered_inventory": [],
        "cabinet_breakdown": cabinet_breakdown or {},
        "cut_mode": "t0_start" if force_t0_start else "inventory_first",
        "cut_algorithm": "vertical_rip_stack",
    }

    valid_parts_required = total_parts_required - len(oversized_parts)
    _assert_stack_caps(boards, t0_plan_sheets)
    annotate_grain_output(output)
    _validate_landscape_result(output, cabinet_breakdown, valid_parts_required, oversized_parts)
    assert_grain_result(grain_expected_parts, output["boards"])

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(output, handle, indent=2, ensure_ascii=False)
    return output
