"""Safe in-place adapters for dynamic T1-to-T2 stack rebalancing."""

from collections import Counter, defaultdict
from collections.abc import Callable, Hashable

from cutting.efficient.packing import rebalance_for_cross_cut_stacks

from .constants import MAX_STACK, SAW_KERF


def _part_ids(strips: list[dict]) -> Counter:
    return Counter(
        str(part.get("part_id", ""))
        for strip in strips
        for part in strip.get("parts", [])
    )


def _fits(
    strip: dict,
    axis_length: Callable[[dict], float],
    board_length: float,
    trim_loss: float,
) -> bool:
    parts = strip.get("parts", [])
    usable = board_length if strip.get("no_trim") else board_length - 2 * trim_loss
    used = sum(float(axis_length(part)) for part in parts)
    used += max(0, len(parts) - 1) * SAW_KERF
    return used <= usable + 1e-6


def _machine_take_count(
    strips: list[dict],
    axis_length: Callable[[dict], float],
    lane_fill_width: Callable[[dict], float],
) -> int:
    patterns = Counter(
        (
            bool(strip.get("no_trim")),
            tuple(sorted(
                (
                    round(float(axis_length(part)), 3),
                    round(float(lane_fill_width(part)), 3),
                )
                for part in strip.get("parts", [])
            )),
        )
        for strip in strips
    )
    return sum(
        (quantity + MAX_STACK - 1) // MAX_STACK
        for quantity in patterns.values()
    )


def rebalance_crosscut_strips_in_place(
    strips: list[dict],
    *,
    axis_length: Callable[[dict], float],
    lane_fill_width: Callable[[dict], float],
    board_length: float,
    trim_loss: float,
    pool_key: Callable[[dict], Hashable],
    refresh_strip: Callable[[dict], None],
) -> list[dict]:
    """Average compatible cross-cut layouts without replacing physical strips."""
    pools: dict[Hashable, list[dict]] = defaultdict(list)
    for strip in strips:
        pools[pool_key(strip)].append(strip)

    for key in sorted(pools, key=str):
        pool = pools[key]
        if len(pool) < 2:
            continue

        original_parts = [list(strip.get("parts", [])) for strip in pool]
        original_ids = _part_ids(pool)
        layouts = rebalance_for_cross_cut_stacks(
            [
                {
                    "parts": list(strip.get("parts", [])),
                    **({"no_trim": True} if strip.get("no_trim") else {}),
                }
                for strip in pool
            ],
            axis_length,
            lane_fill_width,
            board_length,
            trim_loss=trim_loss,
        )
        if len(layouts) != len(pool):
            continue
        if _machine_take_count(layouts, axis_length, lane_fill_width) >= _machine_take_count(
            pool,
            axis_length,
            lane_fill_width,
        ):
            continue

        for strip, layout in zip(pool, layouts):
            strip["parts"] = list(layout.get("parts", []))

        valid = _part_ids(pool) == original_ids and all(
            _fits(strip, axis_length, board_length, trim_loss)
            for strip in pool
        )
        if not valid:
            for strip, parts in zip(pool, original_parts):
                strip["parts"] = parts
            continue

        for strip in pool:
            refresh_strip(strip)

    return strips
