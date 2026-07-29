"""
Per-material (color × thickness) pipeline orchestrator and main `run_engine`
entry point for the efficient (FFD + T0 mixed-pack) cutting strategy.

Pipeline:
  STEP 1: parts → strip_demand
  STEP 2: apply_inventory
  STEP 3: compare both T0 cutting directions and mixed-pack the denser plan
  STEP 4: ffd_strip_pack (parts inside each strip; no board recovery)
"""

import json
import os
from collections import defaultdict

from .constants import (
    BOARD_HEIGHT,
    BOARD_WIDTH,
    DEFAULT_BOARD_T0,
    DEFAULT_BOARD_THICKNESS,
    DEFAULT_BOX_COLOR,
    HEIGHT_TRIM_THRESHOLD,
    SAW_KERF,
    TRIM_LOSS,
)
from .demand import apply_inventory, build_strip_demand
from .layout import (
    PORTRAIT_ORIENTATION,
    choose_t0_layout,
    plan_t0_rip_stacks,
    rebalance_t0_for_stack_patterns,
)
from .loaders import load_inventory, load_parts, normalize_thickness
from .packing import ffd_strip_pack
from .primitives import _cut_length, _cut_width
from .validator import _validate_cut_result
from cutting.grain import annotate_grain_output, assert_grain_result, is_grain_locked


def _run_pipeline_for_color(parts: list, inventory: dict, color: str,
                            t0_id_offset: int = 0,
                            force_t0_start: bool = False,
                            thickness: float = DEFAULT_BOARD_THICKNESS) -> dict:
    """Run STEP 1-5 of the cutting pipeline for a single material partition.

    A partition is one (color, thickness) pair; ``inventory`` is that
    partition's view {board_type: info}. Returns a partial result dict with
    boards, direction-aware T0 plan, and inventory usage. Efficient
    deliberately emits no recovered boards.
    """
    print(f"\n{'─' * 60}")
    print(f"  🎨 Material partition: {color} · {thickness}mm  ({len(parts)} parts)")
    print(f"{'─' * 60}")

    # 确定 T0 板的名字 (从库存获取)
    t0_name = DEFAULT_BOARD_T0
    if inventory:
        for bt_inv in inventory.keys():
            if bt_inv.startswith("T0"):
                t0_name = bt_inv
                break

    # ─── STEP 1: Build strip demand ───
    strip_demand = build_strip_demand(parts, inventory, force_t0_start=force_t0_start)

    # ─── STEP 2: Apply inventory ───
    inv_result = apply_inventory(strip_demand, inventory, force_t0_start=force_t0_start)
    used_inventory = inv_result["used_inventory"]
    t0_pool = inv_result["t0_pool"]
    inventory_strips = inv_result["inventory_strips"]

    # ─── STEP 3: Compare width-axis and long-axis T0 layouts ───
    t0_plan = None
    t0_parts_by_width: dict[float, list[dict]] = {}
    t0_layout_orientation = PORTRAIT_ORIENTATION
    t0_part_axis = BOARD_HEIGHT
    t0_rip_stack_groups: list[dict] = []
    if t0_pool:
        layout = choose_t0_layout(t0_pool, t0_name)
        t0_plan = layout["plan"]
        t0_parts_by_width = layout["parts_by_width"]
        t0_layout_orientation = layout["orientation"]
        t0_part_axis = layout["part_axis"]
        if t0_plan:
            t0_plan["direction_candidates"] = layout["candidates"]
            t0_plan["layout_orientation"] = t0_layout_orientation
            t0_plan["dimension_optimization"] = {
                "enabled": True,
                "rotation_allowed": True,
                "matching": "unordered_length_width_family",
                "rotated_parts": layout.get("rotated_parts", 0),
                "repeat_pattern_savings": layout.get("repeat_pattern_savings", 0),
            }

        # Re-key sheet_id with color + offset to ensure global uniqueness
        for s_idx, sheet in enumerate(t0_plan["t0_sheets"]):
            sheet["sheet_id"] = f"{t0_name}-{color}-{t0_id_offset + s_idx + 1:03d}"
            sheet["color"] = color
            sheet["thickness"] = thickness
        t0_plan["stack_pattern_rebalances"] = rebalance_t0_for_stack_patterns(
            t0_plan["t0_sheets"]
        )
        t0_rip_stack_groups = plan_t0_rip_stacks(t0_plan["t0_sheets"], color)
        t0_plan["rip_stack_groups"] = t0_rip_stack_groups

    # ─── STEP 4b: Build T0 sheet → strip mapping for frontend ───
    t0_width_assignments = defaultdict(list)
    if t0_plan:
        for sheet in t0_plan["t0_sheets"]:
            all_strips_info = [
                {"strip_width": s["strip_width"], "strip_index": si}
                for si, s in enumerate(sheet["strips"])
            ]
            x_pos = 0.0
            for s_idx, strip in enumerate(sheet["strips"]):
                sw = strip["strip_width"]
                t0_width_assignments[sw].append({
                    "sheet_id": sheet["sheet_id"],
                    "strip_index": s_idx,
                    "x_position": round(x_pos, 1),
                    "total_strips": len(sheet["strips"]),
                    "sheet_utilization": sheet["utilization"],
                    "all_strips": all_strips_info,
                    "remaining_width": round(sheet.get("remaining_width", 0), 1),
                    "rip_stack_group_id": sheet.get("rip_stack_group_id"),
                    "rip_stack_size": sheet.get("rip_stack_size", 1),
                    "rip_stack_layer": sheet.get("rip_stack_layer", 0),
                    "shared_rip_widths": sheet.get("shared_rip_widths", []),
                    "individual_rip_widths": sheet.get("individual_rip_widths", sheet.get("strip_widths", [])),
                    "rip_stack_stages": sheet.get("rip_stack_stages", []),
                })
                x_pos += sw + SAW_KERF

    # ─── STEP 5: Pack parts into strips ───
    all_board_results = []

    for inv_strip in inventory_strips:
        results = ffd_strip_pack(
            inv_strip["parts"],
            inv_strip["strip_width"],
            inv_strip["board_type"],
            color=color,
        )
        for r in results:
            r["source"] = "inventory"
        all_board_results.extend(results)

    for sw, t0_parts in t0_parts_by_width.items():
        results = ffd_strip_pack(
            t0_parts,
            sw,
            t0_name,
            board_height=t0_part_axis,
            color=color,
            id_prefix=f"{t0_name}-{color}-{sw}",
            layout_orientation=t0_layout_orientation,
        )
        assignments = t0_width_assignments.get(sw, [])
        for i, r in enumerate(results):
            r["source"] = "T0"
            r["actual_strip_width"] = sw
            if i < len(assignments):
                a = assignments[i]
                r["t0_sheet_id"] = a["sheet_id"]
                r["t0_sheet_index"] = a["strip_index"]
                r["t0_strip_position"] = a["x_position"]
                r["t0_total_strips_on_sheet"] = a["total_strips"]
                r["t0_sheet_utilization"] = a["sheet_utilization"]
                r["t0_all_strips"] = a["all_strips"]
                r["t0_remaining_width"] = a["remaining_width"]
                r["t0_rip_stack_group_id"] = a["rip_stack_group_id"]
                r["t0_rip_stack_size"] = a["rip_stack_size"]
                r["t0_rip_stack_layer"] = a["rip_stack_layer"]
                r["t0_shared_rip_widths"] = a["shared_rip_widths"]
                r["t0_individual_rip_widths"] = a["individual_rip_widths"]
                r["t0_rip_stack_stages"] = a["rip_stack_stages"]
        all_board_results.extend(results)

    t0_sheets_used = t0_plan["t0_sheets_needed"] if t0_plan else 0
    # Efficient consumes only demanded parts. Remaining sheet area is waste and
    # is never converted into recovered inventory.
    t0_total_recovery = 0
    recovered_inventory: list[dict] = []

    # Report physical part-area utilization, not allocated strip-envelope area.
    sheet_to_parts_area = defaultdict(float)
    for b in all_board_results:
        if "t0_sheet_id" in b:
            sheet_to_parts_area[b["t0_sheet_id"]] += b["parts_total_area"]
    t0_area = BOARD_WIDTH * BOARD_HEIGHT
    expected_t0_parts = [part for pool in t0_pool for part in pool.get("parts", [])]
    placed_t0_ids = {
        part.get("part_id")
        for board in all_board_results if board.get("source") == "T0"
        for part in board.get("parts", [])
    }
    unplaced_t0_parts = [
        part for part in expected_t0_parts
        if part.get("part_id") not in placed_t0_ids
    ]
    if t0_plan:
        for sheet in t0_plan["t0_sheets"]:
            sheet["strip_envelope_utilization"] = sheet.get("utilization", 0)
            sheet["utilization"] = round(sheet_to_parts_area[sheet["sheet_id"]] / t0_area, 4)
            sheet["recovered_strips"] = []
            landscape = sheet.get("layout_orientation") == "landscape_long_axis"
            lane_width = _cut_length if landscape else _cut_width
            cross_length = _cut_width if landscape else _cut_length
            remaining_width = float(sheet.get("remaining_width", 0))
            part_axis = float(sheet.get("part_axis_mm", t0_part_axis))
            fillable = sum(
                1 for part in unplaced_t0_parts
                if lane_width(part) + SAW_KERF <= remaining_width + 1e-6
                and cross_length(part) <= part_axis + 1e-6
            )
            sheet["fillable_unplaced_parts"] = fillable
            sheet["fill_status"] = (
                "all_demand_placed"
                if not unplaced_t0_parts
                else "unplaced_parts_fit_remaining_width"
                if fillable
                else "remaining_parts_do_not_fit"
            )
            sheet["recovery_disabled"] = True
    for b in all_board_results:
        if "t0_sheet_id" in b:
            b["t0_sheet_utilization"] = round(sheet_to_parts_area[b["t0_sheet_id"]] / t0_area, 4)

    for b in all_board_results:
        b["thickness"] = thickness

    return {
        "boards": all_board_results,
        "t0_plan": t0_plan,
        "used_inventory": used_inventory,
        "recovered_inventory": recovered_inventory,
        "t0_sheets_used": t0_sheets_used,
        "t0_recovered_strips": t0_total_recovery,
        "layout_orientation": t0_layout_orientation if t0_plan else None,
        "direction_candidates": t0_plan.get("direction_candidates", {}) if t0_plan else {},
        "dimension_optimization": t0_plan.get("dimension_optimization", {}) if t0_plan else {},
        "t0_rip_stack_groups": t0_rip_stack_groups,
        "color": color,
        "thickness": thickness,
    }


def run_engine(parts_path: str, inventory_path: str = None, output_path: str = "output/cut_result.json",
               cabinet_breakdown: dict = None, force_t0_start: bool = False):
    """
    Full engine run — v5 unified naming + real factory flow + per-material partition:

      parts → split by (color, thickness) → (per material: strip_demand →
        apply_inventory → compare both T0 directions → mixed optimize →
        strip-level part packing) → merge results

    Cutting is strictly partitioned by box color *and* board thickness. T0
    sheets and inventory are never shared across either, so a 15mm drawer part
    can sit in the same order as an 18mm carcass without landing on the same
    sheet. When force_t0_start is true, all strip demand starts from T0 raw
    sheets and existing T1 stock is ignored.
    """
    print("=" * 60)
    print("  Guillotine Cutting Engine v5 — Per-Material Pipeline")
    print("=" * 60)
    if force_t0_start:
        print("  Mode: T0 Start (all strips from raw sheets)")

    # ─── Load data ───
    parts, skipped_rows = load_parts(parts_path)
    grain_expected_parts = list(parts)
    inventory_by_material = load_inventory(inventory_path)
    if not inventory_by_material:
        raise RuntimeError("Inventory is empty")

    # ─── 检测超板零件 (跨颜色,T0 dim 假设各色一致) ───
    # 物理上限 = BOARD_HEIGHT (2438.4); 超过 HEIGHT_TRIM_THRESHOLD (2428.4) 但
    # 在物理上限内的件,会跑在不扫短边的独占 strip 上 → 标记 skip_trim.
    max_board_height = float(BOARD_HEIGHT)
    max_board_width = float(BOARD_WIDTH)
    for boards in inventory_by_material.values():
        for bt, info in boards.items():
            if bt.startswith("T0"):
                max_board_width = info["Width"]
                break

    valid_parts = []
    oversized_parts = []
    for p in parts:
        h, w = p["Height"], p["Width"]
        needs_full_h = h > HEIGHT_TRIM_THRESHOLD
        needs_full_w = w > HEIGHT_TRIM_THRESHOLD
        fits_normal = (w <= max_board_width and h <= max_board_height + 0.5)
        fits_rotated = (h <= max_board_width and w <= max_board_height + 0.5)
        if fits_normal:
            if needs_full_h:
                p["skip_trim"] = True
            valid_parts.append(p)
        elif fits_rotated and not is_grain_locked(p):
            cl_orig = p.get("cut_length", h)
            cw_orig = p.get("cut_width", w)
            p["Height"] = w
            p["Width"] = h
            p["cut_length"] = cw_orig
            p["cut_width"] = cl_orig
            p["auto_swapped"] = True
            if needs_full_w:
                p["skip_trim"] = True
            valid_parts.append(p)
        else:
            oversized_parts.append(p)

    if oversized_parts:
        print(f"\n❌ 发现 {len(oversized_parts)} 个超板零件 (板材极限: {max_board_width}×{BOARD_HEIGHT}mm):")
        for op in oversized_parts:
            cab = op.get('cab_id', '?')
            comp = op.get('component', '?')
            color = op.get('color', '?')
            print(f"   ⛔ {cab}-{comp} [{color}]: {op['Height']} × {op['Width']}mm — 无法裁切!")

    parts = valid_parts

    # ─── Per-material pipeline ───
    parts_by_material: dict = defaultdict(list)
    for p in parts:
        material = (p.get("color", DEFAULT_BOX_COLOR), normalize_thickness(p.get("thickness")))
        parts_by_material[material].append(p)

    # The template supplies the board-type catalog (sizes, names) so a material
    # with no stock rows still produces a plan with qty=0 and a shortage report.
    template_inventory = (
        inventory_by_material.get((DEFAULT_BOX_COLOR, DEFAULT_BOARD_THICKNESS))
        or next(iter(inventory_by_material.values()), {})
    )

    all_board_results = []
    aggregated_t0_sheets = []
    aggregated_t0_rip_stack_groups = []
    unmatched_parts = []
    used_inventory: dict = {}
    inventory_used_by_material: dict = {}
    by_color: dict = {}
    by_material: list = []
    t0_id_offset = 0

    for (color, thickness), material_parts in parts_by_material.items():
        actual_inventory = inventory_by_material.get((color, thickness), {})
        if not actual_inventory:
            print(
                f"\n⚠️  No inventory rows configured for '{color}' at {thickness}mm. "
                "Generating cut plan with stock=0 and reporting shortage."
            )

        material_inventory = {
            bt: {
                **info,
                "qty": int(actual_inventory.get(bt, {}).get("qty", 0)),
                "color": color,
                "thickness": thickness,
            }
            for bt, info in template_inventory.items()
        }
        for bt, info in actual_inventory.items():
            material_inventory[bt] = {**info, "color": color, "thickness": thickness}
        inventory_by_material[(color, thickness)] = material_inventory

        partial = _run_pipeline_for_color(
            material_parts,
            material_inventory,
            color,
            t0_id_offset=t0_id_offset,
            force_t0_start=force_t0_start,
            thickness=thickness,
        )
        all_board_results.extend(partial["boards"])
        if partial["t0_plan"]:
            aggregated_t0_sheets.extend(partial["t0_plan"]["t0_sheets"])
            t0_id_offset += partial["t0_plan"]["t0_sheets_needed"]
        aggregated_t0_rip_stack_groups.extend(partial["t0_rip_stack_groups"])
        # Used inventory: namespace by color and thickness, since the same
        # board_type exists for several colors and several thicknesses.
        for bt, cnt in partial["used_inventory"].items():
            key = f"{bt}|{color}|{thickness}mm"
            used_inventory[key] = used_inventory.get(key, 0) + cnt
            material_used = inventory_used_by_material.setdefault((color, thickness), {})
            material_used[bt] = material_used.get(bt, 0) + cnt

        # Per-material summary
        c_boards = partial["boards"]
        c_parts_placed = sum(len(b["parts"]) for b in c_boards)
        c_parts_area = sum(b["parts_total_area"] for b in c_boards)
        c_t0_used = partial["t0_sheets_used"]
        c_t1_area = sum(b["board_area"] for b in c_boards if b.get("source") == "inventory")
        c_total_area = c_t0_used * (BOARD_WIDTH * BOARD_HEIGHT) + c_t1_area
        c_util = c_parts_area / c_total_area if c_total_area > 0 else 0
        by_material.append({
            "color": color,
            "thickness": thickness,
            "parts_total": len(material_parts),
            "total_parts_placed": c_parts_placed,
            "parts_placed": c_parts_placed,
            "boards_used": len(c_boards),
            "t0_sheets_used": c_t0_used,
            "t0_recovered_strips": partial["t0_recovered_strips"],
            "layout_orientation": partial["layout_orientation"],
            "direction_candidates": partial["direction_candidates"],
            "dimension_optimization": partial["dimension_optimization"],
            "t0_rip_stack_groups": len(partial["t0_rip_stack_groups"]),
            "t0_shared_rip_passes_saved": sum(
                group.get("saved_rip_passes", 0) for group in partial["t0_rip_stack_groups"]
            ),
            "overall_utilization": round(c_util, 4),
            "parts_area": c_parts_area,
            "board_area": c_total_area,
        })

    # ─── Roll material partitions up per color ───
    # by_color stays keyed by colour alone: the UI's colour filter is a colour
    # filter. For a single-thickness order this reproduces the previous shape
    # exactly; a mixed order sums the additive counters and keeps the largest
    # partition's layout descriptors.
    color_areas: dict = {}
    for entry in by_material:
        color = entry["color"]
        if color not in by_color:
            by_color[color] = {k: v for k, v in entry.items() if k not in ("color", "thickness", "parts_area", "board_area")}
            by_color[color]["thicknesses"] = [entry["thickness"]]
            color_areas[color] = [entry["parts_area"], entry["board_area"]]
            continue
        target = by_color[color]
        for key in ("parts_total", "total_parts_placed", "parts_placed", "boards_used",
                    "t0_sheets_used", "t0_recovered_strips", "t0_rip_stack_groups",
                    "t0_shared_rip_passes_saved"):
            target[key] += entry[key]
        target["thicknesses"].append(entry["thickness"])
        color_areas[color][0] += entry["parts_area"]
        color_areas[color][1] += entry["board_area"]
    for color, (parts_area, board_area) in color_areas.items():
        by_color[color]["overall_utilization"] = round(parts_area / board_area, 4) if board_area > 0 else 0
        by_color[color]["thicknesses"] = sorted(set(by_color[color]["thicknesses"]))

    # ─── Aggregate summary across all materials ───
    total_boards = len(all_board_results)
    total_parts_required = len(parts)
    total_parts_placed = sum(len(b["parts"]) for b in all_board_results)
    total_parts_unmatched = len(unmatched_parts) + max(0, total_parts_required - total_parts_placed - len(unmatched_parts))
    total_oversized = len(oversized_parts)
    all_parts_cut = (total_parts_placed == total_parts_required) and total_oversized == 0

    t0_sheets_used = len(aggregated_t0_sheets)
    t0_total_area = t0_sheets_used * (BOARD_WIDTH * BOARD_HEIGHT)
    t1_inv_area = sum(b["board_area"] for b in all_board_results if b.get("source") == "inventory")
    total_board_area = t0_total_area + t1_inv_area
    total_parts_area = sum(b["parts_total_area"] for b in all_board_results)

    # Efficient does not recover remainder boards; only placed parts count as
    # useful area.
    t0_total_recovery = 0
    overall_useful_area = total_parts_area
    overall_util = overall_useful_area / total_board_area if total_board_area > 0 else 0
    cross_kerf_area = sum(
        b.get("kerf_total", 0) * b.get("actual_strip_width", b.get("strip_width", BOARD_WIDTH))
        for b in all_board_results
    )
    rip_kerf_area = sum(
        float(sheet.get("kerf_loss", 0)) * float(sheet.get("part_axis_mm", BOARD_HEIGHT))
        for sheet in aggregated_t0_sheets
    )
    total_waste_area = max(0.0, total_board_area - overall_useful_area - cross_kerf_area - rip_kerf_area)

    # Board type breakdown (by board_type only, not color)
    board_type_counts = defaultdict(int)
    for b in all_board_results:
        board_type_counts[b["board"]] += 1

    # Inventory shortage per (board_type, color, thickness)
    inventory_shortage = []
    for (color, thickness), material_used in inventory_used_by_material.items():
        material_inv = inventory_by_material.get((color, thickness), {})
        for bt, used_cnt in material_used.items():
            stock = material_inv.get(bt, {}).get("qty", 0)
            if used_cnt > stock:
                inventory_shortage.append({
                    "board_type": bt,
                    "color": color,
                    "thickness": thickness,
                    "needed": used_cnt,
                    "stock": stock,
                    "shortage": used_cnt - stock,
                })
    if inventory_shortage:
        print(f"\n⚠️  库存不足:")
        for s in inventory_shortage:
            print(f"   {s['board_type']} [{s['color']} · {s['thickness']}mm]: 需要 {s['needed']}张, 库存 {s['stock']}张, 缺少 {s['shortage']}张")

    summary = {
        "total_parts_required": total_parts_required,
        "total_parts_placed": total_parts_placed,
        "total_parts_unmatched": total_parts_unmatched,
        "all_parts_cut": all_parts_cut,
        "strips_used": total_boards,
        "boards_used": total_boards,
        "t0_sheets_used": t0_sheets_used,
        "t0_recovered_strips": t0_total_recovery,
        "inventory_used": used_inventory,
        "inventory_shortage": inventory_shortage,
        "board_type_breakdown": dict(board_type_counts),
        "by_color": by_color,
        "by_material": by_material,
        "thicknesses_used": sorted({entry["thickness"] for entry in by_material}),
        "total_parts_length": round(sum(b["parts_total_length"] for b in all_board_results), 1),
        "total_trim_loss": round(sum(b["trim_loss"] for b in all_board_results), 1),
        "total_kerf_loss": round(sum(b["kerf_total"] for b in all_board_results), 1),
        "total_waste": round(total_waste_area, 1),
        "overall_utilization": round(overall_util, 4),
        "config_trim_loss_mm": TRIM_LOSS,
        "config_saw_kerf_mm": SAW_KERF,
        "cut_mode": "t0_start" if force_t0_start else "inventory_first",
        "layout_strategy": "best_of_width_and_long_axis",
        "dimension_matching": "dynamic_length_width_with_rotation",
        "dynamic_rotated_parts": sum(
            int(entry.get("dimension_optimization", {}).get("rotated_parts", 0))
            for entry in by_material
        ),
        "recovery_policy": "disabled",
        "t0_rip_stack_groups": len(aggregated_t0_rip_stack_groups),
        "t0_shared_rip_passes_saved": sum(
            group.get("saved_rip_passes", 0) for group in aggregated_t0_rip_stack_groups
        ),
    }
    if total_parts_unmatched > 0:
        summary["warning"] = f"{total_parts_unmatched} parts could not be placed"

    if total_oversized > 0:
        summary["oversized_count"] = total_oversized
        summary["oversized_warning"] = (
            f"{total_oversized} 个零件尺寸超过板材最大尺寸 {BOARD_HEIGHT}mm，无法裁切！"
        )

    # Issues report
    oversized_issues = [
        {
            "part_id": p.get("part_id", "?"),
            "cab_id": p.get("cab_id", "?"),
            "component": p.get("component", "?"),
            "Height": p["Height"],
            "Width": p["Width"],
            "color": p.get("color", DEFAULT_BOX_COLOR),
            "reason": f"尺寸 {p['Height']}×{p['Width']}mm 超过板材最大尺寸 {BOARD_HEIGHT}mm",
        }
        for p in oversized_parts
    ]
    issues = {
        "skipped_rows": [
            {"file": "parts.xlsx", "source": f"Row {s['row']}: {s['reason']}"}
            for s in skipped_rows
        ],
        "unmatched_parts": [
            {
                "part_id": p.get("part_id", "?"),
                "cab_id": p.get("cab_id", "?"),
                "component": p.get("component", "?"),
                "Height": p.get("Height"),
                "Width": p.get("Width"),
                "color": p.get("color", DEFAULT_BOX_COLOR),
                "reason": p.get("_unmatched_reason", "part could not be placed"),
            }
            for p in unmatched_parts
        ],
        "oversized_parts": oversized_issues,
    }

    # ─── Output JSON ───
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    output = {
        "summary": summary,
        "issues": issues,
        "boards": all_board_results,
        "axis_aware_layout": True,
        "cut_mode": "t0_start" if force_t0_start else "inventory_first",
    }

    # Add aggregated T0 plan details if present
    if aggregated_t0_sheets:
        output["t0_plan"] = {
            "t0_sheets_needed": len(aggregated_t0_sheets),
            "t0_sheets": aggregated_t0_sheets,
            "rip_stack_groups": aggregated_t0_rip_stack_groups,
            "total_utilization": round(
                sum(float(s.get("utilization", 0)) for s in aggregated_t0_sheets) / len(aggregated_t0_sheets),
                4,
            ),
            "by_color": {
                color: {
                    "t0_sheets_needed": data.get("t0_sheets_used", 0),
                    "t0_recovered_strips": data.get("t0_recovered_strips", 0),
                    "layout_orientation": data.get("layout_orientation"),
                    "direction_candidates": data.get("direction_candidates", {}),
                }
                for color, data in by_color.items()
                if data.get("t0_sheets_used", 0) > 0
            },
        }

    # Attach cabinet breakdown for downstream reconciliation
    if cabinet_breakdown:
        output["cabinet_breakdown"] = cabinet_breakdown

    annotate_grain_output(output)

    # Integrity validation — normal layout issues remain reportable, while a
    # grain mismatch is a hard production failure and prevents JSON write-back.
    _validate_cut_result(output, cabinet_breakdown, total_parts_required, oversized_parts)
    assert_grain_result(grain_expected_parts, output["boards"])

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    # ─── Print Summary ───
    print(f"\n{'=' * 60}")
    print(f"  ✅ Optimization Complete! (v5 Unified Naming)")
    print(f"  {'=' * 58}")
    print(f"  Parts required:  {total_parts_required}")
    print(f"  Parts placed:    {total_parts_placed}")
    if total_parts_unmatched > 0:
        print(f"  ⚠️  Unplaced:    {total_parts_unmatched}")
    if total_oversized > 0:
        print(f"  ⛔ Oversized:    {total_oversized} (超板，无法裁切)")
    print(f"  All placed:      {'✅ Yes' if all_parts_cut else '❌ No'}")
    print(f"  {'─' * 58}")
    print(f"  Board breakdown:")
    for bt, cnt in sorted(board_type_counts.items()):
        print(f"    {bt}: {cnt} strips")
    print(f"  {'─' * 58}")
    print(f"  T0 sheets used:  {t0_sheets_used}")
    if aggregated_t0_sheets:
        t0_util = output["t0_plan"].get("total_utilization", 0)
        print(f"  T0 utilization:  {t0_util*100:.1f}%")
    print(f"  T0 recovered:    {t0_total_recovery} strips")
    print(f"  Inventory used:  {used_inventory}")
    print(f"  Total strips:    {total_boards}")
    print(f"  Utilization:     {overall_util*100:.1f}%")
    print(f"  Total waste:     {total_waste_area:.1f}mm²")
    print(f"  Output:          {output_path}")
    print(f"{'=' * 60}")

    return output


def main():
    run_engine(
        parts_path="data/parts.xlsx",
        inventory_path="data/t1_inventory.xlsx",
        output_path="output/cut_result.json",
    )


if __name__ == "__main__":
    main()
