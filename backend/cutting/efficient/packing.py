"""FFD packing of parts within a strip on the selected sheet axis."""

from collections import Counter, defaultdict

from .constants import (
    BOARD_HEIGHT,
    DEFAULT_BOX_COLOR,
    SAW_KERF,
    TRIM_LOSS,
)
from .loaders import normalize_thickness
from .primitives import _cut_length, _cut_width

PORTRAIT_ORIENTATION = "portrait_width_axis"
LANDSCAPE_ORIENTATION = "landscape_long_axis"
MAX_CROSS_CUT_STACK = 4


def _part_cut_signature(part: dict, axis_length, lane_fill_width) -> tuple[float, float]:
    """Physical 2D cut identity used when redistributing stackable strips."""
    return round(axis_length(part), 3), round(lane_fill_width(part), 3)


def _strip_cut_counter(strip: dict, axis_length, lane_fill_width) -> Counter:
    return Counter(
        _part_cut_signature(part, axis_length, lane_fill_width)
        for part in strip["parts"]
    )


def _can_average_strips(strips: list[dict], axis_length, lane_fill_width) -> bool:
    """Whether ``strips`` can be redistributed into one repeated cut pattern.

    A stack is valid when the pooled quantity of every physical part size is
    divisible by the number of layers.  The repeated per-layer pattern then
    has exactly the average length usage of the original feasible strips, so
    it cannot overflow their common stock length.
    """
    stack_size = len(strips)
    if stack_size < 2 or stack_size > MAX_CROSS_CUT_STACK:
        return False
    if len({bool(strip.get("no_trim")) for strip in strips}) != 1:
        return False

    totals = Counter()
    for strip in strips:
        totals.update(_strip_cut_counter(strip, axis_length, lane_fill_width))
    return all(quantity % stack_size == 0 for quantity in totals.values())


def _find_average_group(remaining: list[dict], stack_size: int,
                        axis_length, lane_fill_width) -> tuple[int, ...] | None:
    """Find one divisible 2–4 layer group in O(n²) time or better."""
    for no_trim in (False, True):
        source_indices = [
            index for index, strip in enumerate(remaining)
            if bool(strip.get("no_trim")) is no_trim
        ]
        if len(source_indices) < stack_size:
            continue

        counters = [
            _strip_cut_counter(remaining[index], axis_length, lane_fill_width)
            for index in source_indices
        ]
        shapes = sorted({shape for counter in counters for shape in counter})
        residues = [
            tuple(counter.get(shape, 0) % stack_size for shape in shapes)
            for counter in counters
        ]

        if stack_size == 2:
            seen: dict[tuple[int, ...], int] = {}
            for local_index, residue in enumerate(residues):
                complement = tuple((-value) % 2 for value in residue)
                if complement in seen:
                    return (
                        source_indices[seen[complement]],
                        source_indices[local_index],
                    )
                seen.setdefault(residue, local_index)
            continue

        if stack_size == 3:
            by_residue: dict[tuple[int, ...], list[int]] = defaultdict(list)
            for local_index, residue in enumerate(residues):
                by_residue[residue].append(local_index)
            for left in range(len(residues)):
                for right in range(left + 1, len(residues)):
                    complement = tuple(
                        (-(residues[left][axis] + residues[right][axis])) % 3
                        for axis in range(len(shapes))
                    )
                    third = next(
                        (
                            candidate for candidate in by_residue.get(complement, [])
                            if candidate != left and candidate != right
                        ),
                        None,
                    )
                    if third is not None:
                        return tuple(sorted((
                            source_indices[left],
                            source_indices[right],
                            source_indices[third],
                        )))
            continue

        # Four layers: match two disjoint pairs whose residue sums complement
        # each other modulo four.
        pairs_by_sum: dict[tuple[int, ...], list[tuple[int, int]]] = defaultdict(list)
        for left in range(len(residues)):
            for right in range(left + 1, len(residues)):
                pair_sum = tuple(
                    (residues[left][axis] + residues[right][axis]) % 4
                    for axis in range(len(shapes))
                )
                complement = tuple((-value) % 4 for value in pair_sum)
                previous = next(
                    (
                        pair for pair in pairs_by_sum.get(complement, [])
                        if left not in pair and right not in pair
                    ),
                    None,
                )
                if previous is not None:
                    return tuple(sorted((
                        source_indices[previous[0]],
                        source_indices[previous[1]],
                        source_indices[left],
                        source_indices[right],
                    )))
                pairs_by_sum[pair_sum].append((left, right))
    return None


def _average_strip_group(strips: list[dict], axis_length, lane_fill_width,
                         board_height: float, trim_loss: float) -> list[dict]:
    """Redistribute a compatible group so every layer has one cut pattern."""
    stack_size = len(strips)
    by_size: dict[tuple[float, float], list[dict]] = defaultdict(list)
    for strip in strips:
        for part in strip["parts"]:
            by_size[_part_cut_signature(part, axis_length, lane_fill_width)].append(part)

    layers: list[list[dict]] = [[] for _ in range(stack_size)]
    for signature in sorted(by_size, key=lambda item: (-item[0], -item[1])):
        matching = sorted(by_size[signature], key=lambda part: str(part.get("part_id", "")))
        per_layer = len(matching) // stack_size
        for layer in range(stack_size):
            start = layer * per_layer
            layers[layer].extend(matching[start:start + per_layer])

    no_trim = bool(strips[0].get("no_trim"))
    effective_usable = board_height if no_trim else board_height - 2 * trim_loss
    averaged = []
    for parts in layers:
        parts.sort(key=lambda part: (
            -axis_length(part),
            -lane_fill_width(part),
            str(part.get("part_id", "")),
        ))
        used = sum(axis_length(part) for part in parts)
        kerf = max(0, len(parts) - 1) * SAW_KERF
        averaged.append({
            "remaining": 0 if no_trim else effective_usable - used - kerf,
            "parts": parts,
            **({"no_trim": True} if no_trim else {}),
        })
    return averaged


def rebalance_for_cross_cut_stacks(open_strips: list[dict], axis_length,
                                   lane_fill_width, board_height: float,
                                   trim_loss: float = TRIM_LOSS) -> list[dict]:
    """Repack FFD strips into repeated machine-cut patterns, max stack four.

    FFD minimizes the strip count, but it can concentrate equal lengths into
    different layouts.  For example, two feasible strips may be
    ``[760, 760, 715.5]`` and ``[715.5, 715.5, 715.5]``.  Pooling those parts
    produces two identical ``[760, 715.5, 715.5]`` layers, saving one complete
    machine take without consuming another strip.

    The search keeps the FFD strip count fixed and only accepts groups whose
    aggregate size counts divide evenly across 2–4 layers.  Existing repeated
    patterns are taken first; the remaining small pattern set is searched for
    mixed groups from four layers down to pairs.
    """
    if len(open_strips) < 2:
        return open_strips

    def layout_key(strip: dict) -> tuple:
        counts = _strip_cut_counter(strip, axis_length, lane_fill_width)
        return (
            bool(strip.get("no_trim")),
            tuple(sorted(counts.items())),
        )

    # Pull large, already-identical runs out cheaply before the mixed-layout
    # combination search.  Leave at most three members of each signature.
    buckets: dict[tuple, list[dict]] = defaultdict(list)
    for strip in open_strips:
        buckets[layout_key(strip)].append(strip)

    grouped: list[list[dict]] = []
    remaining: list[dict] = []
    for key in sorted(buckets, key=str):
        bucket = buckets[key]
        while len(bucket) >= MAX_CROSS_CUT_STACK:
            grouped.append(bucket[:MAX_CROSS_CUT_STACK])
            del bucket[:MAX_CROSS_CUT_STACK]
        remaining.extend(bucket)

    # Prefer the largest valid pile.  This bounded (2–4) search is performed
    # only on the signature remainders, not the full production quantity.
    for stack_size in range(MAX_CROSS_CUT_STACK, 1, -1):
        while len(remaining) >= stack_size:
            match = _find_average_group(
                remaining,
                stack_size,
                axis_length,
                lane_fill_width,
            )
            if match is None:
                break
            assert _can_average_strips(
                [remaining[index] for index in match],
                axis_length,
                lane_fill_width,
            )
            selected = set(match)
            grouped.append([remaining[index] for index in match])
            remaining = [
                strip for index, strip in enumerate(remaining)
                if index not in selected
            ]

    rebalanced: list[dict] = []
    grouped.sort(key=lambda group: (-len(group), layout_key(group[0])))
    for group in grouped:
        rebalanced.extend(
            _average_strip_group(
                group,
                axis_length,
                lane_fill_width,
                board_height,
                trim_loss,
            )
        )
    rebalanced.extend(sorted(remaining, key=layout_key))
    return rebalanced


def ffd_strip_pack(parts: list, strip_width: float, board_type: str,
                   board_height: float = BOARD_HEIGHT,
                   color: str = DEFAULT_BOX_COLOR,
                   id_prefix: str | None = None,
                   layout_orientation: str = PORTRAIT_ORIENTATION) -> list:
    """
    FFD bin packing inside a strip/lane. Portrait plans advance along the
    2438.4 mm Height axis; landscape plans advance along the 1219.2 mm Width
    axis.

    ⚠️ 扫边: 默认两端各扫 TRIM_LOSS (2438.4 → 2428.4mm).
       如果零件 Height > board_height − 2 × TRIM_LOSS,该条 strip 跳过短边扫边
       (整条独占, usable = board_height).

    This is used for BOTH inventory strips AND T0-cut strips.

    Args:
      parts: list of part dicts with Height/Width and optional cut_length/cut_width
      strip_width: width of the strip (303.8 / 608.6 / custom)
      board_type: unified board label (T1-303.8-INV / T1-608.6-INV / T0-RAW)
      board_height: total length of the strip

    Returns:
      list of strip results, each with parts and utilization
    """
    is_landscape = layout_orientation == LANDSCAPE_ORIENTATION
    axis_length = _cut_width if is_landscape else _cut_length
    lane_fill_width = _cut_length if is_landscape else _cut_width

    usable = board_height - 2 * TRIM_LOSS
    no_trim_threshold = board_height - 2 * TRIM_LOSS
    # Full 2D key keeps equal L×W parts adjacent after the dynamic orientation
    # pass, so repeated sizes naturally form repeated strip patterns.
    sorted_parts = sorted(
        parts,
        key=lambda part: (
            -axis_length(part),
            -lane_fill_width(part),
            str(part.get("part_id", "")),
        ),
    )

    open_strips = []  # each: {remaining, parts, no_trim}

    for part in sorted_parts:
        cl = axis_length(part)

        # Tall parts (> usable after 2-edge trim): solo strip, skip short-edge trim.
        # skip_trim is historical portrait metadata.  On the alternate axis,
        # the active cut dimension itself decides whether edge trim is skipped.
        is_full_height = (not is_landscape and part.get("skip_trim")) or cl > no_trim_threshold
        if is_full_height:
            if cl > board_height + 0.5:
                print(f"  ⚠️  Part {part['part_id']} Height {cl}mm > board {board_height}mm, skip")
                continue
            open_strips.append({
                "remaining": 0,
                "parts": [part],
                "no_trim": True,
            })
            continue

        needed = cl + SAW_KERF

        if needed > usable:
            print(f"  ⚠️  Part {part['part_id']} Height {cl}mm + kerf > usable {usable}mm, skip")
            continue

        candidates = [
            (strip["remaining"] - needed, index)
            for index, strip in enumerate(open_strips)
            if not strip.get("no_trim") and strip["remaining"] + 1e-6 >= needed
        ]
        if candidates:
            _, index = min(candidates)
            open_strips[index]["parts"].append(part)
            open_strips[index]["remaining"] -= needed
        else:
            # First part on new strip: no kerf
            open_strips.append({
                "remaining": usable - cl,
                "parts": [part],
            })

    open_strips = rebalance_for_cross_cut_stacks(
        open_strips,
        axis_length,
        lane_fill_width,
        board_height,
    )

    strip_area = strip_width * board_height
    results = []
    prefix = id_prefix if id_prefix is not None else f"{board_type}-{color}"
    for idx, strip in enumerate(open_strips, 1):
        no_trim = strip.get("no_trim", False)
        # trim_loss reports the per-edge value (machine setting). Operator runs
        # it twice for both short edges, so usable_height already reflects 2×.
        effective_trim = 0 if no_trim else TRIM_LOSS
        effective_usable = board_height if no_trim else usable

        parts_total_len = sum(axis_length(p) for p in strip["parts"])
        parts_total_area = sum(_cut_length(p) * _cut_width(p) for p in strip["parts"])
        k = len(strip["parts"])
        kerf_total = (k - 1) * SAW_KERF if k > 1 else 0
        waste_area = (effective_usable * strip_width) - parts_total_area - (kerf_total * strip_width)

        utilization = parts_total_area / strip_area if strip_area > 0 else 0

        # Effective rip width: the saw's actual rip setting. For unbanded parts
        # this equals strip_width; for banded parts it shrinks by the banding
        # allowance so the rip leaves no internal scrap inside the strip.
        rip_width = max(
            (lane_fill_width(p) or float(strip_width) for p in strip["parts"]),
            default=float(strip_width),
        )
        results.append({
            "board_id": f"{prefix}-{idx:03d}",
            "board": board_type,
            "board_type": board_type,
            "board_size": f"{strip_width} × {board_height}",
            "strip_width": strip_width,
            "rip_width": round(rip_width, 1),
            "layout_orientation": layout_orientation,
            "color": color,
            "parts": [
                {
                    "part_id": p["part_id"],
                    "Height": p["Height"],
                    "Width": p["Width"],
                    "cut_length": p.get("cut_length", p["Height"]),
                    "cut_width": p.get("cut_width", p["Width"]),
                    "component": p.get("component", ""),
                    "cab_id": p.get("cab_id", ""),
                    "cab_type": p.get("cab_type", ""),
                    "color": p.get("color", color),
                    "thickness": normalize_thickness(p.get("thickness")),
                    "rotated": p.get("rotated", False),
                    "auto_swapped": p.get("auto_swapped", False),
                    "dynamic_rotated": p.get("dynamic_rotated", False),
                    "has_grain": p.get("has_grain", False),
                    "grain_direction": p.get("grain_direction", "NONE"),
                    "grain_axis": p.get("grain_axis", "none"),
                    "grain_locked": p.get("grain_locked", False),
                    "grain_rotated": p.get("grain_rotated", False),
                    "grain_oriented": p.get("grain_oriented", False),
                }
                for p in strip["parts"]
            ],
            "trim_loss": effective_trim,
            "saw_kerf": SAW_KERF,
            "cuts": k,
            "parts_total_length": round(parts_total_len, 1),
            "parts_total_area": round(parts_total_area, 1),
            "board_area": round(strip_area, 1),
            "kerf_total": round(kerf_total, 1),
            "usable_length": round(effective_usable, 1),
            "waste": round(waste_area, 1),
            "utilization": round(utilization, 4),
        })

    return results
