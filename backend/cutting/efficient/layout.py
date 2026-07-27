"""Direction-aware T0 layout selection and shared-rip planning."""

from collections import Counter, defaultdict

from cutting.t0 import optimize_t0_from_strips

from .constants import BOARD_HEIGHT, BOARD_WIDTH, SAW_KERF, TRIM_LOSS
from .demand import _count_strips_needed
from .primitives import _cut_length, _cut_width


PORTRAIT_ORIENTATION = "portrait_width_axis"
LANDSCAPE_ORIENTATION = "landscape_long_axis"
MAX_T0_RIP_STACK = 4


def _dimension_signature(part: dict) -> tuple[float, float]:
    return tuple(sorted((round(_cut_length(part), 1), round(_cut_width(part), 1))))


def _oriented_part(part: dict, target_dims: tuple[float, float]) -> dict:
    """Return a copy in the requested cut orientation."""
    target_length, target_width = target_dims
    current_length = round(_cut_length(part), 1)
    current_width = round(_cut_width(part), 1)
    if abs(current_length - target_length) < 0.05 and abs(current_width - target_width) < 0.05:
        return dict(part)
    return {
        **part,
        "Height": part.get("Width", target_length),
        "Width": part.get("Height", target_width),
        "cut_length": target_length,
        "cut_width": target_width,
        "rotated": not bool(part.get("rotated")),
        "auto_swapped": True,
        "dynamic_rotated": True,
    }


def _repeated_t1_pattern_savings(
    parts_by_width: dict[float, list[dict]],
    *,
    board_length: float,
    layout_orientation: str,
) -> int:
    """Estimate cross-cut passes saved by repeated full 2D strip patterns."""
    landscape = layout_orientation == LANDSCAPE_ORIENTATION
    axis_length = _cut_width if landscape else _cut_length
    patterns: Counter = Counter()
    for width, parts in parts_by_width.items():
        bins: list[dict] = []
        for part in sorted(parts, key=lambda item: (-axis_length(item), str(item.get("part_id", "")))):
            length = axis_length(part)
            full_axis = (
                (not landscape and bool(part.get("skip_trim")))
                or length > board_length - 2 * TRIM_LOSS
            )
            if full_axis:
                bins.append({"remaining": 0.0, "sealed": True, "lengths": [round(length, 1)]})
                continue
            needed = length + SAW_KERF
            candidates = [
                (strip["remaining"] - needed, index)
                for index, strip in enumerate(bins)
                if not strip["sealed"] and strip["remaining"] + 1e-6 >= needed
            ]
            if candidates:
                _, index = min(candidates)
                bins[index]["remaining"] -= needed
                bins[index]["lengths"].append(round(length, 1))
            else:
                usable = board_length - 2 * TRIM_LOSS
                bins.append({
                    "remaining": usable - length,
                    "sealed": False,
                    "lengths": [round(length, 1)],
                })
        for strip in bins:
            patterns[(round(width, 1), tuple(strip["lengths"]))] += 1

    saved = 0
    for (_width, lengths), count in patterns.items():
        remaining = count
        while remaining >= 2:
            batch = min(MAX_T0_RIP_STACK, remaining)
            saved += (batch - 1) * len(lengths)
            remaining -= batch
    return saved


def _candidate(
    parts: list[dict],
    t0_name: str,
    orientation: str,
    dimension_choices: dict[tuple[float, float], int] | None = None,
) -> dict:
    """Build one 2D-aware T0 candidate without mutating input parts."""
    landscape = orientation == LANDSCAPE_ORIENTATION
    lane_width = _cut_length if landscape else _cut_width
    part_axis = BOARD_WIDTH if landscape else BOARD_HEIGHT
    lane_axis = BOARD_HEIGHT if landscape else BOARD_WIDTH

    dimension_choices = dimension_choices or {}
    oriented_parts = []
    rotated_parts = 0
    for part in parts:
        short_side, long_side = _dimension_signature(part)
        options = ((long_side, short_side), (short_side, long_side))
        chosen_dims = options[dimension_choices.get((short_side, long_side), 0)]
        oriented = _oriented_part(part, chosen_dims)
        if oriented.get("dynamic_rotated"):
            rotated_parts += 1
        if lane_width(oriented) > lane_axis + 0.5 or (
            (_cut_width(oriented) if landscape else _cut_length(oriented)) > part_axis + 0.5
        ):
            return {
                "orientation": orientation,
                "parts_by_width": {},
                "strip_items": [],
                "plan": None,
                "part_axis": part_axis,
                "lane_axis": lane_axis,
                "score": (float("inf"), 0, float("inf"), float("inf"), 1),
                "repeat_pattern_savings": 0,
                "rotated_parts": rotated_parts,
                "dimension_choices": dimension_choices,
            }
        oriented_parts.append(oriented)

    parts_by_width: dict[float, list[dict]] = defaultdict(list)
    for part in oriented_parts:
        parts_by_width[round(lane_width(part), 1)].append(part)

    strip_items: list[dict] = []
    for width, grouped_parts in parts_by_width.items():
        count = _count_strips_needed(
            grouped_parts,
            width,
            board_length=part_axis,
            layout_orientation=orientation,
        )
        strip_items.extend({
            "strip_width": width,
            "strip_label": t0_name,
            "strip_type": "T0",
        } for _ in range(count))

    plan = optimize_t0_from_strips(
        strip_items,
        sheet_width=lane_axis,
        sheet_height=part_axis,
        trim_loss=TRIM_LOSS,
        layout_orientation=orientation,
        verbose=False,
    ) if strip_items else None

    sheet_count = plan["t0_sheets_needed"] if plan else 0
    repeat_pattern_savings = _repeated_t1_pattern_savings(
        parts_by_width,
        board_length=part_axis,
        layout_orientation=orientation,
    )
    allocated_lane_area = sum(
        float(item["strip_width"]) * part_axis for item in strip_items
    )
    # Raw-sheet count remains the material objective. On a tie, never create
    # extra T1 lanes just to manufacture a repeated pattern; among equally
    # compact strip plans, prefer more repeated full 2D T1 patterns.
    score = (
        sheet_count,
        len(strip_items),
        -repeat_pattern_savings,
        round(allocated_lane_area, 1),
        1 if landscape else 0,
    )
    return {
        "orientation": orientation,
        "parts_by_width": dict(parts_by_width),
        "strip_items": strip_items,
        "plan": plan,
        "part_axis": part_axis,
        "lane_axis": lane_axis,
        "score": score,
        "repeat_pattern_savings": repeat_pattern_savings,
        "rotated_parts": rotated_parts,
        "dimension_choices": dimension_choices,
    }


def _optimized_orientation_candidate(parts: list[dict], t0_name: str, orientation: str) -> dict:
    """Choose one common orientation per unordered part-size family."""
    landscape = orientation == LANDSCAPE_ORIENTATION
    lane_axis = BOARD_HEIGHT if landscape else BOARD_WIDTH
    part_axis = BOARD_WIDTH if landscape else BOARD_HEIGHT
    signatures = sorted({_dimension_signature(part) for part in parts})

    feasible: dict[tuple[float, float], tuple[bool, bool]] = {}
    for short_side, long_side in signatures:
        options = ((long_side, short_side), (short_side, long_side))
        fits = []
        for cut_length, cut_width in options:
            lane = cut_length if landscape else cut_width
            cross = cut_width if landscape else cut_length
            fits.append(lane <= lane_axis + 0.5 and cross <= part_axis + 0.5)
        feasible[(short_side, long_side)] = (fits[0], fits[1])

    seeds: list[dict[tuple[float, float], int]] = []
    for prefer_narrow_lane in (True, False):
        seed = {}
        for signature in signatures:
            short_side, long_side = signature
            options = ((long_side, short_side), (short_side, long_side))
            valid_choices = [index for index, fits in enumerate(feasible[signature]) if fits]
            if not valid_choices:
                continue
            seed[signature] = min(
                valid_choices,
                key=lambda index: (
                    (options[index][0] if landscape else options[index][1])
                    * (1 if prefer_narrow_lane else -1),
                    index,
                ),
            )
        if seed not in seeds:
            seeds.append(seed)

    candidates = [_candidate(parts, t0_name, orientation, seed) for seed in seeds]
    best = min(candidates, key=lambda item: item["score"])
    choices = dict(best["dimension_choices"])

    # Bounded coordinate descent catches mixed-size jobs where neither all-
    # narrow nor all-wide lanes is best. Every size family flips together, so
    # equal L×W parts remain clustered in the same cutting orientation.
    for _ in range(2):
        improved = False
        for signature in signatures[:24]:
            other = 1 - choices.get(signature, 0)
            if not feasible[signature][other]:
                continue
            proposal = {**choices, signature: other}
            candidate = _candidate(parts, t0_name, orientation, proposal)
            if candidate["score"] < best["score"]:
                best = candidate
                choices = proposal
                improved = True
        if not improved:
            break
    return best


def choose_t0_layout(t0_pool: list[dict], t0_name: str) -> dict:
    """Compare both guillotine directions and return the denser T0 plan."""
    parts = [part for pool in t0_pool for part in pool.get("parts", [])]
    candidates = [
        _optimized_orientation_candidate(parts, t0_name, PORTRAIT_ORIENTATION),
        _optimized_orientation_candidate(parts, t0_name, LANDSCAPE_ORIENTATION),
    ]
    chosen = min(candidates, key=lambda item: item["score"])

    names = {
        PORTRAIT_ORIENTATION: "宽向排条（沿 2438.4mm 裁零件）",
        LANDSCAPE_ORIENTATION: "纵向排条（沿 1219.2mm 裁零件）",
    }
    comparison = ", ".join(
        f"{names[item['orientation']]}={item['score'][0]}张/{len(item['strip_items'])}条"
        for item in candidates
    )
    print(f"  ↔️  T0 direction comparison: {comparison}")
    print(f"  ✅ Selected: {names[chosen['orientation']]}")

    chosen["candidates"] = {
        item["orientation"]: {
            "t0_sheets_needed": item["score"][0],
            "strip_count": len(item["strip_items"]),
            "repeat_pattern_savings": item["repeat_pattern_savings"],
            "rotated_parts": item["rotated_parts"],
        }
        for item in candidates
    }
    return chosen


def _rip_stack_compatibility(sheet: dict) -> tuple:
    return (
        sheet.get("layout_orientation", PORTRAIT_ORIENTATION),
        round(float(sheet.get("trim_loss", TRIM_LOSS)), 1),
        round(float(sheet.get("lane_axis_mm", 0)), 1),
        round(float(sheet.get("part_axis_mm", 0)), 1),
    )

def _full_pattern_stack_score(sheets: list[dict]) -> tuple[int, int, int]:
    """Score complete, identical T0→T1 patterns in machine stack batches."""
    patterns: Counter = Counter()
    pattern_lengths: dict[tuple, int] = {}
    for sheet in sheets:
        widths = tuple(
            round(float(strip.get("strip_width", strip.get("width", 0))), 1)
            for strip in sheet.get("strips", [])
        )
        if not widths:
            continue
        key = (*_rip_stack_compatibility(sheet), widths)
        patterns[key] += 1
        pattern_lengths[key] = len(widths)

    saved_passes = 0
    stacked_sheets = 0
    stack_groups = 0
    for key, count in patterns.items():
        remaining = count
        while remaining >= 2:
            batch_size = min(MAX_T0_RIP_STACK, remaining)
            saved_passes += (batch_size - 1) * pattern_lengths[key]
            stacked_sheets += batch_size
            stack_groups += 1
            remaining -= batch_size
    # Complete-pattern passes dominate. On a tie, cover more sheets with fewer
    # operator stages.
    return saved_passes, stacked_sheets, -stack_groups


def _sheet_can_hold_widths(sheet: dict, widths: list[float]) -> bool:
    lane_axis = float(sheet.get("lane_axis_mm", BOARD_WIDTH))
    trim = float(sheet.get("trim_loss", TRIM_LOSS))
    usable = lane_axis - 2 * trim
    occupied = sum(widths) + max(0, len(widths) - 1) * SAW_KERF
    return occupied <= usable + 1e-6


def _refresh_sheet_envelope(sheet: dict) -> None:
    widths = [round(float(strip.get("strip_width", strip.get("width", 0))), 1)
              for strip in sheet.get("strips", [])]
    lane_axis = float(sheet.get("lane_axis_mm", BOARD_WIDTH))
    part_axis = float(sheet.get("part_axis_mm", BOARD_HEIGHT))
    trim = float(sheet.get("trim_loss", TRIM_LOSS))
    strips_total = sum(widths)
    kerf_loss = max(0, len(widths) - 1) * SAW_KERF
    remaining = max(0.0, lane_axis - 2 * trim - strips_total - kerf_loss)
    sheet.update({
        "strip_widths": widths,
        "strip_count": len(widths),
        "strips_total_width": round(strips_total, 1),
        "kerf_loss": round(kerf_loss, 1),
        "waste_width": round(remaining, 1),
        "remaining_width": round(remaining, 1),
        "utilization": round(
            (strips_total * part_axis) / (lane_axis * part_axis),
            4,
        ) if lane_axis > 0 and part_axis > 0 else 0,
    })


def rebalance_t0_for_stack_patterns(sheets: list[dict]) -> list[dict]:
    """Swap T1 lanes between T0 sheets to form complete stack templates.

    The sheet count and strip demand never change. A swap is accepted only
    when both sheets remain physically feasible and the number of machine
    passes saved by identical full-sheet patterns strictly improves.
    """
    swaps: list[dict] = []
    if len(sheets) < 2:
        return swaps

    original_strips = [list(sheet.get("strips", [])) for sheet in sheets]

    def shared_stack_savings() -> int:
        clones = []
        for index, sheet in enumerate(sheets):
            widths = [round(float(strip.get("strip_width", strip.get("width", 0))), 1)
                      for strip in sheet.get("strips", [])]
            clones.append({
                "sheet_id": f"score-{index:04d}",
                "layout_orientation": sheet.get("layout_orientation", PORTRAIT_ORIENTATION),
                "trim_loss": sheet.get("trim_loss", TRIM_LOSS),
                "lane_axis_mm": sheet.get("lane_axis_mm", BOARD_WIDTH),
                "part_axis_mm": sheet.get("part_axis_mm", BOARD_HEIGHT),
                "strips": [{"strip_width": width} for width in widths],
                "strip_widths": widths,
            })
        return sum(
            group.get("saved_rip_passes", 0)
            for group in plan_t0_rip_stacks(clones, "score")
        )

    original_shared_savings = shared_stack_savings()

    for _ in range(24):
        current_score = _full_pattern_stack_score(sheets)
        best_score = current_score
        best_move: tuple[int, int, int, int] | None = None

        for left_index, left in enumerate(sheets):
            left_strips = left.get("strips", [])
            left_widths = [round(float(strip.get("strip_width", strip.get("width", 0))), 1)
                           for strip in left_strips]
            for right_index in range(left_index + 1, len(sheets)):
                right = sheets[right_index]
                if _rip_stack_compatibility(left) != _rip_stack_compatibility(right):
                    continue
                right_strips = right.get("strips", [])
                right_widths = [round(float(strip.get("strip_width", strip.get("width", 0))), 1)
                                for strip in right_strips]
                for left_strip_index, left_width in enumerate(left_widths):
                    for right_strip_index, right_width in enumerate(right_widths):
                        if abs(left_width - right_width) < 0.05:
                            continue
                        proposed_left = list(left_widths)
                        proposed_right = list(right_widths)
                        proposed_left[left_strip_index] = right_width
                        proposed_right[right_strip_index] = left_width
                        if not _sheet_can_hold_widths(left, proposed_left):
                            continue
                        if not _sheet_can_hold_widths(right, proposed_right):
                            continue

                        left_strips[left_strip_index], right_strips[right_strip_index] = (
                            right_strips[right_strip_index], left_strips[left_strip_index]
                        )
                        score = _full_pattern_stack_score(sheets)
                        left_strips[left_strip_index], right_strips[right_strip_index] = (
                            right_strips[right_strip_index], left_strips[left_strip_index]
                        )
                        if score > best_score:
                            best_score = score
                            best_move = (
                                left_index, left_strip_index,
                                right_index, right_strip_index,
                            )

        if best_move is None:
            break
        left_index, left_strip_index, right_index, right_strip_index = best_move
        left = sheets[left_index]
        right = sheets[right_index]
        left_strip = left["strips"][left_strip_index]
        right_strip = right["strips"][right_strip_index]
        left_width = round(float(left_strip.get("strip_width", left_strip.get("width", 0))), 1)
        right_width = round(float(right_strip.get("strip_width", right_strip.get("width", 0))), 1)
        left["strips"][left_strip_index], right["strips"][right_strip_index] = right_strip, left_strip
        swaps.append({
            "left_sheet_id": left.get("sheet_id"),
            "right_sheet_id": right.get("sheet_id"),
            "left_width": left_width,
            "right_width": right_width,
        })

    # A complete-template improvement must never cost more total rip passes.
    # If it does, retain the existing complete-pattern plan instead.
    if shared_stack_savings() < original_shared_savings:
        for sheet, strips in zip(sheets, original_strips):
            sheet["strips"] = strips
        swaps = []

    for sheet in sheets:
        _refresh_sheet_envelope(sheet)
    return swaps


def plan_t0_rip_stacks(sheets: list[dict], color: str) -> list[dict]:
    """Stack only T0 sheets whose complete T0→T1 rip sequence is identical.

    Partial-width matches are deliberately rejected. They force the operator
    to separate, measure the remainder, and resume ripping each raw sheet.
    Exact ordered patterns can instead finish every T1 lane while the T0 pile
    remains stacked, then separate only for the T1→T2 cross-cuts.
    """
    groups: list[dict] = []
    for sheet in sheets:
        for key in (
            "rip_stack_group_id", "rip_stack_size", "rip_stack_layer",
            "rip_stack_sheet_ids", "shared_rip_widths",
            "individual_rip_widths", "rip_stack_stages",
        ):
            sheet.pop(key, None)

    patterns: dict[tuple, list[dict]] = defaultdict(list)
    for sheet in sheets:
        ordered_widths = tuple(round(float(width), 1) for width in sheet.get("strip_widths", []))
        if ordered_widths:
            patterns[(*_rip_stack_compatibility(sheet), ordered_widths)].append(sheet)

    ordered_patterns = sorted(
        patterns.items(),
        key=lambda item: (
            -min(len(item[1]), MAX_T0_RIP_STACK),
            -len(item[0][-1]),
            item[0][-1],
            str(item[1][0].get("sheet_id", "")),
        ),
    )
    for pattern_key, matching_sheets in ordered_patterns:
        ordered_widths = list(pattern_key[-1])
        for batch_start in range(0, len(matching_sheets), MAX_T0_RIP_STACK):
            grouped = matching_sheets[batch_start:batch_start + MAX_T0_RIP_STACK]
            if len(grouped) < 2:
                continue
            stage_index = len(groups) + 1
            group_id = f"EFF-T0-RIP-{color}-{stage_index:03d}"
            sheet_ids = [str(sheet.get("sheet_id", "")) for sheet in grouped]

            for layer, sheet in enumerate(grouped):
                stage = {
                    "group_id": group_id,
                    "stage_index": stage_index,
                    "stack_size": len(grouped),
                    "stack_layer": layer,
                    "sheet_ids": sheet_ids,
                    "shared_rip_widths": ordered_widths,
                }
                sheet.update({
                    "rip_stack_group_id": group_id,
                    "rip_stack_size": len(grouped),
                    "rip_stack_layer": layer,
                    "rip_stack_sheet_ids": sheet_ids,
                    "shared_rip_widths": ordered_widths,
                    "individual_rip_widths": [],
                    "rip_stack_stages": [stage],
                })

            groups.append({
                "group_id": group_id,
                "stage_index": stage_index,
                "color": color,
                "layout_orientation": grouped[0].get("layout_orientation", PORTRAIT_ORIENTATION),
                "sheet_ids": sheet_ids,
                "stack_size": len(grouped),
                "shared_rip_widths": ordered_widths,
                "saved_rip_passes": (len(grouped) - 1) * len(ordered_widths),
                "parent_group_ids": [],
            })

    return groups
