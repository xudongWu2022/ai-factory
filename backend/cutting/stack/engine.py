"""
Per-color orchestrator and main `run_engine` entry point for the
stack-efficiency cutting strategy.

This engine prioritizes repeatable stack cuts over raw material utilization:

1. T1 is used first when cut_width exactly matches an available inventory width.
2. Production is staged: rip T0 standard-width strips first, then length-cut
   standard strips together with matching T1 inventory as one stack pool.
3. T0 Sheet mode ignores existing T1; standard-width strips cut from T0 serve
   the current order first.
4. Stretchers always go on dedicated T0 sheets, never into template packing,
   so stacked layers stay identical and the rip is one input value per sheet.
5. T0 sheets are packed as identical ×4/×2 groups (叠切 by construction);
   whatever sheet width is left after stacking is job waste — this strategy
   does not rip recovery strips (see WIDTH_RESIDUAL_RECOVERY).
"""

from __future__ import annotations

import json
import os
from collections import defaultdict
from typing import Any

from cutting.efficient import (
    DEFAULT_BOARD_THICKNESS,
    DEFAULT_BOX_COLOR,
    _validate_cut_result,
    load_inventory,
    load_parts,
    normalize_thickness,
)
from cutting.t0 import plan_shared_rip_stacks
from cutting.grain import annotate_grain_output, assert_grain_result

from .allocation import _allocate_strip_sources
from .constants import (
    BOARD_HEIGHT,
    MAX_STACK,
    SAW_KERF,
    T0_WIDTH,
)
from .crosscut_rebalance import rebalance_crosscut_strips_in_place
from .primitives import _assert_stack_caps, _cut_width, _material_tag, _r1, _t0_stock
from .stretcher_board import plan_stretcher_boards, split_stretchers
from .strips import (
    _board_from_strip,
    _build_stack_first_strips,
    _orient_parts_for_packing,
    _parts_fit_or_rotate,
    _refresh_strip_pattern,
    _repack_t0_strips_by_width,
)
from .t0_packer import (
    _build_material_inventory,
    _build_stacked_t0_sheet_pack,
    _bundle_into_stacks,
    _finalize_t0_sheets,
    _merge_stackable_t0_sheets,
)


def _physical_t0_count(sheets: list[dict]) -> int:
    """Count physical raw T0 sheets, accounting for stacked entries."""
    return sum(int(sheet.get("t0_sheet_stack", 1)) for sheet in sheets)


def _strip_used_length_from_board(board: dict) -> float:
    parts = board.get("parts", [])
    return sum(float(part.get("cut_length") or part.get("Height") or 0) for part in parts) + max(0, len(parts) - 1) * SAW_KERF


def _waste_candidate_entry(
    *,
    waste_id: str,
    source_board_id: str,
    color: str,
    width: float,
    length: float,
    origin: str,
    kind: str,
    source_board_type: str | None = None,
) -> dict | None:
    width = _r1(width)
    length = _r1(length)
    if width < 90 or width > 24 * 25.4 or length <= 0.5:
        return None
    return {
        "id": waste_id,
        "source": "waste",
        "origin": origin,
        "kind": kind,
        "source_board_id": source_board_id,
        "source_board_type": source_board_type,
        "board_type": f"WASTE-{width}x{length}",
        "color": color,
        "width": width,
        "length": length,
        "label": f"Waste {width}×{length}mm",
    }


def _collect_board_waste_candidates(boards: list[dict], color: str) -> list[dict]:
    candidates: list[dict] = []
    for board in boards:
        if str(board.get("source", "")).lower() == "recovery":
            continue
        board_id = board.get("board_id", "?")
        board_type = board.get("board") or board.get("board_type")
        length_waste = float(board.get("usable_length", 0)) - _strip_used_length_from_board(board)
        entry = _waste_candidate_entry(
            waste_id=f"WASTE-{board_id}-L",
            source_board_id=board_id,
            source_board_type=board_type,
            color=board.get("color", color),
            width=float(board.get("strip_width", 0)),
            length=length_waste,
            origin="length_waste",
            kind="length",
        )
        if entry:
            candidates.append(entry)

        if board.get("t0_sheet_id") or board.get("rip_leftover_recovered"):
            continue
        width_waste = float(board.get("rip_leftover") or 0)
        entry = _waste_candidate_entry(
            waste_id=f"WASTE-{board_id}-W",
            source_board_id=board_id,
            source_board_type=board_type,
            color=board.get("color", color),
            width=width_waste,
            length=BOARD_HEIGHT,
            origin="width_waste",
            kind="width",
        )
        if entry:
            candidates.append(entry)
    return candidates


def _rebalance_stack_cut_sources(
    inventory_strips: list[tuple[dict, str]],
    t0_strips: list[dict],
    trim_loss: float,
) -> None:
    """Dynamically average T1 cross-cut layouts within compatible sources."""
    rebalance_crosscut_strips_in_place(
        t0_strips,
        axis_length=lambda part: float(part.get("cut_length") or part.get("Height") or 0),
        lane_fill_width=lambda part: float(part.get("cut_width") or part.get("Width") or 0),
        board_length=BOARD_HEIGHT,
        trim_loss=trim_loss,
        pool_key=lambda strip: (
            strip.get("stack_context_key"),
            _r1(strip.get("strip_width", 0)),
            str(strip.get("color", "")),
            bool(strip.get("no_trim")),
            _r1(strip.get("usable_length", BOARD_HEIGHT)),
        ),
        refresh_strip=_refresh_strip_pattern,
    )

    by_board_type: dict[str, list[dict]] = defaultdict(list)
    for strip, board_type in inventory_strips:
        by_board_type[str(board_type)].append(strip)
    for board_type in sorted(by_board_type):
        rebalance_crosscut_strips_in_place(
            by_board_type[board_type],
            axis_length=lambda part: float(part.get("cut_length") or part.get("Height") or 0),
            lane_fill_width=lambda part: float(part.get("cut_width") or part.get("Width") or 0),
            board_length=BOARD_HEIGHT,
            trim_loss=trim_loss,
            pool_key=lambda strip: (
                board_type,
                _r1(strip.get("strip_width", 0)),
                str(strip.get("color", "")),
                bool(strip.get("no_trim")),
                _r1(strip.get("usable_length", BOARD_HEIGHT)),
                strip.get("rip_from"),
                strip.get("source_stock_width"),
                strip.get("source_stock_board_type"),
            ),
            refresh_strip=_refresh_strip_pattern,
        )


def _run_color(parts: list[dict], inventory: dict, color: str, force_t0_start: bool, trim_loss: float, t0_id_offset: int, stretcher_board: bool = True, thickness: float = DEFAULT_BOARD_THICKNESS) -> dict:
    # 每次调用只处理一个 (颜色, 厚度) 分区。所有跨板分组的 id 都用 material_tag
    # 命名,否则同色的 18mm 和 15mm 会拿到同一个 group_id,车间会被告知把两种
    # 厚度叠在一起下刀。
    tag = _material_tag(color, thickness)
    # stretcher_board=True（默认）：拉条一律走专用大板（见 stretcher_board.py）。
    # 混排时每根都要单独开一条 100.6 车道、吃掉 105.6mm 板宽并打断主板图案，
    # 车间宁可多开一张几乎空的板也不愿在主板上认拉条。
    #
    # stretcher_board=False 只留给对比试跑：拉条当普通 100.6 车道进模板装板。
    # 不管走哪条路，都不要事后往余量里注入拉条 —— 那会打散 sheet 签名、
    # 把 ×4 组悄悄拆成 ×2/×1，是老流程踩过的坑。
    stretcher_parts: list[dict] = []
    if stretcher_board:
        stretcher_parts, parts = split_stretchers(parts, trim_loss)
    parts = _orient_parts_for_packing(parts, trim_loss)
    parts_by_width: dict[float, list[dict]] = defaultdict(list)
    for part in parts:
        parts_by_width[_r1(_cut_width(part))].append(part)

    inventory_strips: list[tuple[dict, str]] = []
    t0_candidate_strips: list[dict] = []
    used_inventory: dict[str, int] = {}
    inventory_remaining: dict[str, int] = {
        bt: int(info.get("qty", 0))
        for bt, info in inventory.items()
        if not str(bt).upper().startswith("T0")
    }

    for width in sorted(parts_by_width.keys(), reverse=True):
        strips = _build_stack_first_strips(parts_by_width[width], width, color, trim_loss)
        # Length-pack before source allocation so T1 inventory and T0 fallback
        # both reuse the same strip length instead of opening one strip per length.
        strips = _repack_t0_strips_by_width(strips, color, trim_loss)
        allocated, t0_extra = _allocate_strip_sources(
            strips,
            width,
            color,
            inventory,
            force_t0_start,
            used_inventory,
            inventory_remaining,
            [],
        )
        inventory_strips.extend(allocated)
        t0_candidate_strips.extend(t0_extra)

    t0_candidate_strips = _repack_t0_strips_by_width(t0_candidate_strips, color, trim_loss)
    sheets = _build_stacked_t0_sheet_pack(t0_candidate_strips, trim_loss)
    # 拉条专用板：全板等宽 100.6，锁步 ×4 排车道。放在合并前，两张图案相同的
    # 拉条板还能再叠成 ×2。
    sheets.extend(plan_stretcher_boards(stretcher_parts, color, trim_loss))
    unplaced_stretchers: list[dict] = []

    # ── T0 sheet stacking (叠切): merge sheets with identical rip patterns ──
    sheets = _merge_stackable_t0_sheets(sheets, max_stack=MAX_STACK)

    # Secondary stacking (次级叠切), two mechanisms that compose:
    # 1. 并排联组 — the packer co-places same-cut-signature lanes side-by-side
    #    on one template, so they rip together and cross-cut under ONE input.
    # 2. CROSS_BATCH_STACKING — leftovers that could not be co-placed pool by
    #    cut signature ACROSS sheet groups at bundle time (×2 sheet's pair +
    #    ×1 sheet's strip → one ×3 input sequence). Opportunistic: sheet-major
    #    sort keeps rip batches together, only remainders mix.
    # 拉条条料自带 stack_context_key(`stretcher-<color>`)，不要被板号覆盖 ——
    # 剖完的 100.6 条要跨板收拢同图案的一起横切，那正是 ×4 并排联组的来源。
    t0_all_strips = []
    for sheet_idx, sheet in enumerate(sheets):
        sheet_context = f"t0-{sheet_idx:04d}"
        for strip in sheet["strips"]:
            strip["stack_context_key"] = strip.get("stack_context_key") or sheet_context
            t0_all_strips.append(strip)
        for layer_strips in sheet.get("t0_stacked_layers", []):
            for strip in layer_strips:
                strip["stack_context_key"] = strip.get("stack_context_key") or sheet_context
                t0_all_strips.append(strip)
    _rebalance_stack_cut_sources(inventory_strips, t0_all_strips, trim_loss)
    t0_pack = _finalize_t0_sheets(sheets, color, inventory, trim_loss, t0_id_offset, thickness)
    # ── 共同叠切 (shared rip): sheets 叠切 could not merge because their
    # cross-cut contents differ still share a rip sequence often enough to be
    # worth one piled rip pass. 拉条专用板 are excluded: their rip is "one input
    # value, N passes", a different machine instruction entirely.
    rip_stack_groups = plan_shared_rip_stacks(
        [sheet for sheet in t0_pack["t0_sheets"] if not sheet.get("stretcher_board")],
        tag,
        group_prefix="SEF-T0-RIP",
    )
    recovery_cutting_boards: list[dict] = []
    recovered_inventory: list[dict] = list(t0_pack.get("recovered_inventory", []))
    waste_blocks: list[dict] = []
    inventory_only_strips = [s for s, _ in inventory_strips]
    _bundle_into_stacks(inventory_only_strips, pattern_prefix=f"INV-{tag}-")
    _bundle_into_stacks(t0_all_strips, pattern_prefix=f"T0-{tag}-")

    t0_board_type = t0_pack["t0_board_type"]
    board_results = []
    board_index = 1

    for strip, board_type in inventory_strips:
        board_results.append(_board_from_strip(strip, board_type, "inventory", board_index, trim_loss))
        board_index += 1

    for strip in t0_pack["t0_strips"]:
        board_results.append(_board_from_strip(strip, t0_board_type, "T0", board_index, trim_loss))
        board_index += 1

    sheet_to_parts_area: dict[str, float] = defaultdict(float)
    for board in board_results:
        sheet_id = board.get("t0_sheet_id")
        if sheet_id:
            sheet_to_parts_area[sheet_id] += board["parts_total_area"]
    for board in board_results:
        sheet_id = board.get("t0_sheet_id")
        if sheet_id:
            board["t0_sheet_utilization"] = round(
                sheet_to_parts_area[sheet_id] / (T0_WIDTH * BOARD_HEIGHT),
                4,
            )

    for board in board_results:
        board.setdefault("thickness", thickness)

    return {
        "boards": board_results,
        "t0_sheets": t0_pack["t0_sheets"],
        "rip_stack_groups": rip_stack_groups,
        "recovery_cutting_boards": recovery_cutting_boards,
        "recovered_inventory": recovered_inventory,
        "waste_blocks": waste_blocks,
        "used_inventory": used_inventory,
        "unplaced_stretchers": unplaced_stretchers,
        "color": color,
        "thickness": thickness,
    }


def run_engine(
    parts_path: str,
    inventory_path: str | None = None,
    output_path: str = "output/cut_result.json",
    cabinet_breakdown: dict | None = None,
    force_t0_start: bool = False,
    trim_loss_mm: float = 5,
    stretcher_board: bool = True,
):
    print("=" * 60)
    print("  Stack Efficiency Cutting Engine")
    print("=" * 60)
    print(f"  Mode: {'T0 Sheet' if force_t0_start else 'T1 Stock'}")
    print(f"  Trim: {trim_loss_mm:g}mm | Saw kerf: {SAW_KERF:g}mm | Max stack: {MAX_STACK}")
    print(f"  Stretcher: {'dedicated board' if stretcher_board else 'ordinary 100.6 lane'}")

    trim_loss = max(0.0, float(trim_loss_mm))
    parts, skipped_rows = load_parts(parts_path)
    grain_expected_parts = list(parts)
    inventory_by_material = load_inventory(inventory_path)
    if not inventory_by_material:
        raise RuntimeError("Inventory is empty")

    valid_parts, oversized_parts = _parts_fit_or_rotate(parts, trim_loss)
    # Partition by (color, thickness): sheets, stacks and inventory are never
    # shared across either, so a 15mm drawer part never lands on an 18mm sheet.
    parts_by_material: dict[tuple[str, float], list[dict]] = defaultdict(list)
    for part in valid_parts:
        material = (part.get("color", DEFAULT_BOX_COLOR), normalize_thickness(part.get("thickness")))
        parts_by_material[material].append(part)

    all_boards: list[dict] = []
    all_t0_sheets: list[dict] = []
    all_rip_stack_groups: list[dict] = []
    recovery_cutting_boards: list[dict] = []
    waste_blocks: list[dict] = []
    recovered_inventory: list[dict] = []
    used_inventory: dict[str, int] = {}
    inventory_used_by_material: dict[tuple[str, float], dict[str, int]] = {}
    by_color: dict[str, dict[str, Any]] = {}
    by_material: list[dict[str, Any]] = []
    t0_id_offset = 0
    material_inventories: dict[tuple[str, float], dict] = {}
    unplaced_stretchers: list[dict] = []

    for (color, thickness), material_parts in parts_by_material.items():
        material_inventory = _build_material_inventory(color, thickness, inventory_by_material)
        material_inventories[(color, thickness)] = material_inventory
        partial = _run_color(
            material_parts,
            material_inventory,
            color,
            force_t0_start=force_t0_start,
            trim_loss=trim_loss,
            t0_id_offset=t0_id_offset,
            stretcher_board=stretcher_board,
            thickness=thickness,
        )
        all_boards.extend(partial["boards"])
        all_t0_sheets.extend(partial["t0_sheets"])
        all_rip_stack_groups.extend(partial.get("rip_stack_groups", []))
        recovery_cutting_boards.extend(partial.get("recovery_cutting_boards", []))
        waste_blocks.extend(partial.get("waste_blocks", []))
        recovered_inventory.extend(partial["recovered_inventory"])
        unplaced_stretchers.extend(partial.get("unplaced_stretchers", []))
        t0_id_offset += len(partial["t0_sheets"])

        for board_type, count in partial["used_inventory"].items():
            key = f"{board_type}|{color}|{thickness}mm"
            used_inventory[key] = used_inventory.get(key, 0) + count
            material_used = inventory_used_by_material.setdefault((color, thickness), {})
            material_used[board_type] = material_used.get(board_type, 0) + count

        parts_area = sum(board["parts_total_area"] for board in partial["boards"])
        recovered_area = sum(
            recovered["width"] * BOARD_HEIGHT
            for recovered in partial["recovered_inventory"]
        )
        physical_t0_count = _physical_t0_count(partial["t0_sheets"])
        t0_area = physical_t0_count * T0_WIDTH * BOARD_HEIGHT
        t1_area = sum(board["board_area"] for board in partial["boards"] if board.get("source") == "inventory")
        total_area = t0_area + t1_area
        by_material.append({
            "color": color,
            "thickness": thickness,
            "parts_total": len(material_parts),
            "parts_placed": sum(len(board["parts"]) for board in partial["boards"]),
            "total_parts_placed": sum(len(board["parts"]) for board in partial["boards"]),
            "boards_used": len(partial["boards"]),
            "t0_sheets_used": physical_t0_count,
            "t0_recovered_strips": len(partial["recovered_inventory"]),
            "overall_utilization": round((parts_area + recovered_area) / total_area if total_area > 0 else 0, 4),
            "useful_area": parts_area + recovered_area,
            "board_area": total_area,
        })

    # Roll the material partitions up per colour; the UI's colour filter stays a
    # colour filter, and a single-thickness order reproduces the previous shape.
    color_areas: dict[str, list[float]] = {}
    for entry in by_material:
        color = entry["color"]
        if color not in by_color:
            by_color[color] = {
                k: v for k, v in entry.items()
                if k not in ("color", "thickness", "useful_area", "board_area")
            }
            by_color[color]["thicknesses"] = [entry["thickness"]]
            color_areas[color] = [entry["useful_area"], entry["board_area"]]
            continue
        target = by_color[color]
        for key in ("parts_total", "parts_placed", "total_parts_placed",
                    "boards_used", "t0_sheets_used", "t0_recovered_strips"):
            target[key] += entry[key]
        target["thicknesses"].append(entry["thickness"])
        color_areas[color][0] += entry["useful_area"]
        color_areas[color][1] += entry["board_area"]
    for color, (useful_area, board_area) in color_areas.items():
        by_color[color]["overall_utilization"] = round(useful_area / board_area, 4) if board_area > 0 else 0
        by_color[color]["thicknesses"] = sorted(set(by_color[color]["thicknesses"]))

    board_type_counts: dict[str, int] = defaultdict(int)
    for board in all_boards:
        board_type_counts[board["board"]] += 1

    t0_shortages = []
    for (color, thickness) in parts_by_material.keys():
        material_t0_sheets = [
            sheet for sheet in all_t0_sheets
            if sheet.get("color") == color
            and normalize_thickness(sheet.get("thickness")) == thickness
        ]
        if not material_t0_sheets:
            continue
        t0_board_type, stock = _t0_stock(material_inventories[(color, thickness)])
        needed = _physical_t0_count(material_t0_sheets)
        if needed > stock:
            t0_shortages.append({
                "board_type": t0_board_type,
                "color": color,
                "thickness": thickness,
                "needed": needed,
                "stock": stock,
                "shortage": needed - stock,
            })

    total_parts_required = len(valid_parts)
    total_parts_placed = sum(len(board["parts"]) for board in all_boards)
    total_oversized = len(oversized_parts)
    total_physical_t0 = _physical_t0_count(all_t0_sheets)
    total_board_area = (
        total_physical_t0 * T0_WIDTH * BOARD_HEIGHT
        + sum(board["board_area"] for board in all_boards if board.get("source") == "inventory")
    )
    total_parts_area = sum(board["parts_total_area"] for board in all_boards)
    total_recovered_area = sum(recovered["width"] * BOARD_HEIGHT for recovered in recovered_inventory)
    total_length_kerf_area = sum(board["kerf_total"] * board["strip_width"] for board in all_boards)
    total_t0_rip_kerf_area = sum(
        float(sheet.get("kerf_loss", 0)) * BOARD_HEIGHT * int(sheet.get("t0_sheet_stack", 1))
        for sheet in all_t0_sheets
    )
    total_waste_area = total_board_area - total_parts_area - total_recovered_area - total_length_kerf_area - total_t0_rip_kerf_area
    overall_utilization = (total_parts_area + total_recovered_area) / total_board_area if total_board_area > 0 else 0

    issues = {
        "skipped_rows": [
            {"file": "parts.xlsx", "source": f"Row {row['row']}: {row['reason']}"}
            for row in skipped_rows
        ],
        "unmatched_parts": [],
        "oversized_parts": [
            {
                "part_id": part.get("part_id", "?"),
                "cab_id": part.get("cab_id", "?"),
                "component": part.get("component", "?"),
                "Height": part.get("Height"),
                "Width": part.get("Width"),
                "color": part.get("color", DEFAULT_BOX_COLOR),
                "reason": f"尺寸 {part.get('Height')}×{part.get('Width')}mm 超过板材最大尺寸",
            }
            for part in oversized_parts
        ],
    }
    if unplaced_stretchers:
        issues["unmatched_parts"].extend([
            {
                "part_id": strip["parts"][0].get("part_id", "?"),
                "cab_id": strip["parts"][0].get("cab_id", "?"),
                "component": strip["parts"][0].get("component", "Stretcher"),
                "Height": strip["parts"][0].get("Height"),
                "Width": strip["parts"][0].get("Width"),
                "color": strip["parts"][0].get("color", DEFAULT_BOX_COLOR),
                "reason": "现有 T0 余料和临时回收板材都不足，拉条无法排版",
            }
            for strip in unplaced_stretchers
        ])

    stack_size_breakdown: dict[int, int] = defaultdict(int)
    distinct_stack_groups: set[str] = set()
    width_rip_count = 0
    width_rip_recovered_count = 0
    for board in all_boards:
        gid = board.get("stack_group_id")
        if gid and gid not in distinct_stack_groups:
            distinct_stack_groups.add(gid)
            # Breakdown by machine pile height (叠切), not gang×layers total.
            pile = int(board.get("stack_layers") or board.get("stack_size", 1))
            stack_size_breakdown[pile] += 1
        if board.get("rip_from") is not None:
            width_rip_count += 1
            if board.get("rip_leftover_recovered"):
                width_rip_recovered_count += 1

    summary = {
        "total_parts_required": total_parts_required,
        "total_parts_placed": total_parts_placed,
        "total_parts_unmatched": max(0, total_parts_required - total_parts_placed),
        "all_parts_cut": total_parts_placed == total_parts_required and total_oversized == 0,
        "strips_used": len(all_boards),
        "boards_used": len(all_boards),
        "t0_sheets_used": total_physical_t0,
        "t0_recovered_strips": len(recovered_inventory),
        "inventory_used": used_inventory,
        "inventory_shortage": t0_shortages,
        "board_type_breakdown": dict(board_type_counts),
        "by_color": by_color,
        "by_material": by_material,
        "thicknesses_used": sorted({entry["thickness"] for entry in by_material}),
        "total_parts_length": round(sum(board["parts_total_length"] for board in all_boards), 1),
        "total_trim_loss": round(sum(board["trim_loss"] for board in all_boards), 1),
        "total_kerf_loss": round(sum(board["kerf_total"] for board in all_boards), 1),
        "total_waste": round(total_waste_area, 1),
        "overall_utilization": round(overall_utilization, 4),
        "config_trim_loss_mm": trim_loss,
        "config_saw_kerf_mm": SAW_KERF,
        "cut_mode": "t0_start" if force_t0_start else "inventory_first",
        "cut_algorithm": "stack_efficiency",
        "stretcher_board": stretcher_board,
        "stretcher_boards_used": sum(
            1 for sheet in all_t0_sheets if sheet.get("stretcher_board")
        ),
        "max_stack": MAX_STACK,
        "stack_groups": len(distinct_stack_groups),
        "stack_passes": len(distinct_stack_groups),
        "stack_size_breakdown": {str(k): v for k, v in sorted(stack_size_breakdown.items(), reverse=True)},
        "width_rip_count": width_rip_count,
        "width_rip_recovered_count": width_rip_recovered_count,
        "production_flow": [
            "rip_t0_template_strips",
            "stack_length_cut_per_sheet_group",
            "stretcher_dedicated_sheets_uniform_rip",
        ] if stretcher_board else [
            "rip_t0_template_strips_incl_stretcher_lanes",
            "stack_length_cut_per_sheet_group",
        ],
    }
    if total_oversized:
        summary["oversized_count"] = total_oversized

    output: dict[str, Any] = {
        "summary": summary,
        "issues": issues,
        "boards": all_boards,
        "cut_mode": "t0_start" if force_t0_start else "inventory_first",
        "cut_algorithm": "stack_efficiency",
    }
    if all_t0_sheets:
        output["t0_plan"] = {
            "t0_sheets_needed": total_physical_t0,
            "t0_sheets": all_t0_sheets,
            "rip_stack_groups": all_rip_stack_groups,
            "total_utilization": round(
                sum(float(sheet.get("utilization", 0)) for sheet in all_t0_sheets) / len(all_t0_sheets),
                4,
            ),
            "by_color": {
                color: {
                    "t0_sheets_needed": data.get("t0_sheets_used", 0),
                    "t0_recovered_strips": data.get("t0_recovered_strips", 0),
                }
                for color, data in by_color.items()
                if data.get("t0_sheets_used", 0) > 0
            },
        }
    if recovered_inventory:
        output["recovered_inventory"] = recovered_inventory
    if recovery_cutting_boards:
        output["recovery_cutting_boards"] = recovery_cutting_boards
    if waste_blocks:
        output["waste_blocks"] = waste_blocks
    if cabinet_breakdown:
        output["cabinet_breakdown"] = cabinet_breakdown

    _assert_stack_caps(all_boards, all_t0_sheets)
    annotate_grain_output(output)
    _validate_cut_result(output, cabinet_breakdown, total_parts_required, oversized_parts)
    assert_grain_result(grain_expected_parts, output["boards"])

    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as handle:
        json.dump(output, handle, indent=2, ensure_ascii=False)

    print(f"\nStack efficiency complete: {total_parts_placed}/{total_parts_required} parts, "
          f"{len(all_boards)} strips, {total_physical_t0} T0 sheets "
          f"({len(all_t0_sheets)} patterns)")
    return output
