"""T0 unified mixed-strip optimization.

The public planner accepts either physical sheet axis.  The default is the
historical portrait plan (strips distributed across the 1219.2 mm axis), while
the efficient engine can also ask it to distribute lanes across the 2438.4 mm
axis and compare the two results.
"""

from math import ceil

from config.board_config_loader import BOARD_CFG

T0_WIDTH  = BOARD_CFG.T0_WIDTH
T0_HEIGHT = BOARD_CFG.T0_HEIGHT
T0_TRIM   = BOARD_CFG.T0_TRIM
SAW_KERF  = BOARD_CFG.SAW_KERF

BOARD_T0_RAW = BOARD_CFG.BOARD_T0_RAW


PORTRAIT_ORIENTATION = "portrait_width_axis"


def _best_fit_decreasing(strip_items: list, capacity: float) -> list[dict]:
    """Pack kerf-adjusted strip widths with deterministic best-fit decreasing."""
    sheets: list[dict] = []
    for item in sorted(strip_items, key=lambda x: (-x["strip_width"], str(x.get("strip_label", "")))):
        effective_width = float(item["strip_width"]) + SAW_KERF
        candidates = [
            (sheet["remaining"] - effective_width, index)
            for index, sheet in enumerate(sheets)
            if sheet["remaining"] + 1e-6 >= effective_width
        ]
        if candidates:
            _, index = min(candidates)
            sheets[index]["items"].append(item)
            sheets[index]["remaining"] -= effective_width
        else:
            sheets.append({
                # Adding one kerf to the capacity exactly models n strips with
                # n-1 separating cuts: sum(width + kerf) <= usable + kerf.
                "remaining": capacity - effective_width,
                "items": [item],
            })
    return sheets


def _exact_compact(strip_items: list, capacity: float, incumbent: list[dict]) -> list[dict]:
    """Try to beat BFD for small jobs using a bounded exact bin search.

    Bin packing is NP-hard.  The bounded search covers the small/medium strip
    sets where greedy misses are most visible, while large production jobs keep
    predictable BFD runtime.
    """
    if len(strip_items) > 32 or len(incumbent) <= 1:
        return incumbent

    ordered = sorted(
        strip_items,
        key=lambda item: (-float(item["strip_width"]), str(item.get("strip_label", ""))),
    )
    effective = [float(item["strip_width"]) + SAW_KERF for item in ordered]
    lower_bound = max(1, ceil(sum(effective) / capacity))
    node_limit = 200_000
    nodes = 0

    for target_count in range(lower_bound, len(incumbent)):
        remaining = [capacity] * target_count
        bins: list[list[dict]] = [[] for _ in range(target_count)]

        def place(item_index: int) -> bool:
            nonlocal nodes
            nodes += 1
            if nodes > node_limit:
                return False
            if item_index == len(ordered):
                return True

            width = effective[item_index]
            seen_remaining: set[float] = set()
            # Best fit first finds dense feasible assignments early.
            for bin_index in sorted(range(target_count), key=lambda i: remaining[i]):
                free = remaining[bin_index]
                rounded_free = round(free, 4)
                if rounded_free in seen_remaining or free + 1e-6 < width:
                    continue
                seen_remaining.add(rounded_free)
                remaining[bin_index] -= width
                bins[bin_index].append(ordered[item_index])
                if place(item_index + 1):
                    return True
                bins[bin_index].pop()
                remaining[bin_index] += width
                if abs(free - capacity) < 1e-6:
                    break
            return False

        if place(0):
            return [
                {"remaining": remaining[index], "items": items}
                for index, items in enumerate(bins)
                if items
            ]
        if nodes > node_limit:
            break
    return incumbent


def optimize_t0_from_strips(
    strip_items: list,
    *,
    sheet_width: float = T0_WIDTH,
    sheet_height: float = T0_HEIGHT,
    trim_loss: float = T0_TRIM,
    layout_orientation: str = PORTRAIT_ORIENTATION,
    verbose: bool = True,
) -> dict:
    """
    Unified T0 mixed-strip optimization using dense bin packing.

    Accepts ANY width strips — all mixed together on T0 sheets.
    e.g.: 876.3 + 304.8 → one T0 sheet (util 96.9%)

    Args:
        strip_items: list of dicts, each with:
            - strip_width: float (e.g. 304.8, 609.6, 876.3, etc.)
            - strip_label: str (should be "T0-RAW" for all)
            - strip_type: str ("T0" for all)

    Returns:
        dict with:
            - t0_sheets_needed: int
            - t0_sheets: list of sheet dicts
            - total_waste_mm: float
            - total_utilization: float
    """
    if not strip_items:
        return {
            "t0_sheets_needed": 0,
            "t0_sheets": [],
            "total_waste_mm": 0,
            "total_utilization": 0,
        }

    sorted_items = sorted(strip_items, key=lambda x: x["strip_width"], reverse=True)

    # Both outside edges on the lane-distribution axis are trimmed.
    usable_width = float(sheet_width) - 2 * float(trim_loss)

    # A lane that reaches into the trim allowance can still use the physical
    # sheet, but it must occupy an untrimmed dedicated sheet.
    for item in sorted_items:
        if item["strip_width"] > sheet_width:
            if verbose:
                print(f"  ⚠️ Strip width {item['strip_width']}mm "
                      f"> T0 physical axis {sheet_width}mm, cannot fit!")

    valid_items = [x for x in sorted_items if x["strip_width"] <= sheet_width]
    regular_items = [x for x in valid_items if x["strip_width"] <= usable_width]
    full_axis_items = [x for x in valid_items if x["strip_width"] > usable_width]

    # BFD favors the tightest available sheet. A bounded exact pass removes
    # avoidable extra T0 sheets on small jobs without making large orders
    # unpredictable.
    effective_capacity = usable_width + SAW_KERF
    packed = _best_fit_decreasing(regular_items, effective_capacity)
    packed = _exact_compact(regular_items, effective_capacity, packed)
    open_sheets = [
        {"remaining": sheet["remaining"], "strips": sheet["items"], "trim_loss": trim_loss}
        for sheet in packed
    ]
    open_sheets.extend({
        "remaining": float(sheet_width) - float(item["strip_width"]),
        "strips": [item],
        "trim_loss": 0,
    } for item in full_axis_items)

    # Build results
    t0_sheets = []
    total_waste = 0.0
    total_used_width = 0.0

    for idx, sheet in enumerate(open_sheets, 1):
        sheet_trim = float(sheet.get("trim_loss", trim_loss))
        strips_total_width = sum(s["strip_width"] for s in sheet["strips"])
        kerf_count = len(sheet["strips"]) - 1
        kerf_loss = kerf_count * SAW_KERF if kerf_count > 0 else 0
        waste_width = sheet["remaining"]
        total_waste += waste_width
        total_used_width += strips_total_width

        # 2D area utilization
        t0_area = sheet_width * sheet_height
        used_area = sum(s["strip_width"] * sheet_height for s in sheet["strips"])
        utilization = used_area / t0_area if t0_area > 0 else 0

        strip_details = []
        # 使用第一个条料的标签作为板的名字
        main_label = sheet["strips"][0].get("strip_label", BOARD_T0_RAW)

        for s in sheet["strips"]:
            label = s.get("strip_label", BOARD_T0_RAW)
            strip_details.append({
                "strip_width": s["strip_width"],
                "width": s["strip_width"],           # legacy compatibility
                "strip_label": label,
                "board_type": label,
                "strip_type": "T0",
                "height": sheet_height,
            })

        t0_sheets.append({
            "sheet_id": f"{main_label}-{idx:03d}",
            "t0_size": f"{T0_WIDTH} × {T0_HEIGHT}",
            "layout_orientation": layout_orientation,
            "lane_axis_mm": round(float(sheet_width), 1),
            "part_axis_mm": round(float(sheet_height), 1),
            "strips": strip_details,
            "strip_widths": [s["strip_width"] for s in sheet["strips"]],
            "strip_count": len(strip_details),
            "strips_total_width": round(strips_total_width, 1),
            "kerf_loss": round(kerf_loss, 1),
            "trim_loss": sheet_trim,
            "waste_width": round(waste_width, 1),
            "remaining_width": round(waste_width, 1),
            "utilization": round(utilization, 4),
            "recovered_strips": [],  # optional for callers that support recovery
        })

    total_t0_area = len(t0_sheets) * sheet_width * sheet_height
    total_strip_area = total_used_width * sheet_height
    overall_util = total_strip_area / total_t0_area if total_t0_area > 0 else 0

    result = {
        "t0_sheets_needed": len(t0_sheets),
        "t0_sheets": t0_sheets,
        "total_waste_mm": round(total_waste, 1),
        "total_utilization": round(overall_util, 4),
    }

    if verbose:
        print(f"\n── STEP 3: T0 Mixed Optimization ──")
        print(f"  Total strips to pack: {len(valid_items)}")
        print(f"  T0 sheets needed:     {result['t0_sheets_needed']}")
        print(f"  T0 utilization:       {overall_util*100:.1f}%")
        for sheet in t0_sheets:
            widths_desc = " + ".join(f"{w}mm" for w in sheet["strip_widths"])
            print(f"  {sheet['sheet_id']}: [{widths_desc}] "
                  f"| remain: {sheet['remaining_width']}mm "
                  f"| util: {sheet['utilization']*100:.1f}%")

    return result
