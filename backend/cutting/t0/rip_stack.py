"""Shared-rip (共同叠切) planning for T0 raw sheets.

Sheets whose *complete ordered* T0→T1 rip sequence is identical can be piled
on the saw and ripped in one pass, then separated so each sheet still gets its
own T1→T2 cross-cuts. Partial-width matches are deliberately rejected: they
force the operator to separate, measure the remainder, and resume ripping each
raw sheet individually.

This is strictly weaker than 整张叠切 (`t0_sheet_stack`), which requires the
strips *and* their cross-cut contents to match and therefore keeps the pile
together for both stages. A sheet entry that already represents a full machine
pile has no room left on the saw and never joins a shared rip.

Every cutting strategy shares this planner so the frontend badge
(``Shared rip ×4 · 876.3mm+876.3mm+573.6mm``) means the same thing everywhere.
"""

from collections import defaultdict
from typing import Callable, Iterator


MAX_T0_RIP_STACK = 4

PORTRAIT_ORIENTATION = "portrait_width_axis"
LANDSCAPE_ORIENTATION = "landscape_long_axis"

# Written onto each participating sheet; cleared before every replan so a
# re-run never leaves a stale group behind.
RIP_STACK_SHEET_KEYS = (
    "rip_stack_group_id",
    "rip_stack_size",
    "rip_stack_layer",
    "rip_stack_sheet_ids",
    "shared_rip_widths",
    "individual_rip_widths",
    "rip_stack_stages",
)


def sheet_pile_height(sheet: dict) -> int:
    """Physical raw sheets one plan entry already represents (整张叠切)."""
    return max(1, int(sheet.get("t0_sheet_stack", 1) or 1))


def default_rip_stack_compatibility(sheet: dict) -> tuple:
    """Sheets may only share a rip when the saw setup is identical."""
    return (
        sheet.get("layout_orientation", PORTRAIT_ORIENTATION),
        round(float(sheet.get("trim_loss", 0.0)), 1),
        round(float(sheet.get("lane_axis_mm", 0)), 1),
        round(float(sheet.get("part_axis_mm", 0)), 1),
    )


def _batches_within_machine_pile(
    sheets: list[dict],
    max_stack: int,
) -> Iterator[list[dict]]:
    """Split sheets into piles no taller than the saw allows.

    Entries are measured in physical raw sheets, not plan entries, so two
    ``t0_sheet_stack=2`` sheets fill one ×4 pile instead of claiming four.
    """
    batch: list[dict] = []
    height = 0
    for sheet in sheets:
        pile = sheet_pile_height(sheet)
        if batch and height + pile > max_stack:
            yield batch
            batch, height = [], 0
        batch.append(sheet)
        height += pile
    if batch:
        yield batch


def plan_shared_rip_stacks(
    sheets: list[dict],
    color: str,
    *,
    group_prefix: str,
    compatibility: Callable[[dict], tuple] = default_rip_stack_compatibility,
    max_stack: int = MAX_T0_RIP_STACK,
) -> list[dict]:
    """Group T0 sheets that can be ripped together and stamp their metadata."""
    groups: list[dict] = []
    for sheet in sheets:
        for key in RIP_STACK_SHEET_KEYS:
            sheet.pop(key, None)

    patterns: dict[tuple, list[dict]] = defaultdict(list)
    for sheet in sheets:
        ordered_widths = tuple(round(float(width), 1) for width in sheet.get("strip_widths", []))
        if not ordered_widths:
            continue
        if sheet_pile_height(sheet) >= max_stack:
            # Already a full pile on the saw — nothing more fits under the blade.
            continue
        patterns[(*compatibility(sheet), ordered_widths)].append(sheet)

    ordered_patterns = sorted(
        patterns.items(),
        key=lambda item: (
            -min(len(item[1]), max_stack),
            -len(item[0][-1]),
            item[0][-1],
            str(item[1][0].get("sheet_id", "")),
        ),
    )
    for pattern_key, matching_sheets in ordered_patterns:
        ordered_widths = list(pattern_key[-1])
        for grouped in _batches_within_machine_pile(matching_sheets, max_stack):
            if len(grouped) < 2:
                # A lone entry already carries its own 叠切 badge; calling that a
                # shared rip would claim a saving the operator never makes.
                continue
            stage_index = len(groups) + 1
            group_id = f"{group_prefix}-{color}-{stage_index:03d}"
            sheet_ids = [str(sheet.get("sheet_id", "")) for sheet in grouped]
            pile_total = sum(sheet_pile_height(sheet) for sheet in grouped)

            layer = 0
            for sheet in grouped:
                stage = {
                    "group_id": group_id,
                    "stage_index": stage_index,
                    "stack_size": pile_total,
                    "stack_layer": layer,
                    "sheet_ids": sheet_ids,
                    "shared_rip_widths": ordered_widths,
                }
                sheet.update({
                    "rip_stack_group_id": group_id,
                    "rip_stack_size": pile_total,
                    "rip_stack_layer": layer,
                    "rip_stack_sheet_ids": sheet_ids,
                    "shared_rip_widths": ordered_widths,
                    "individual_rip_widths": [],
                    "rip_stack_stages": [stage],
                })
                layer += sheet_pile_height(sheet)

            groups.append({
                "group_id": group_id,
                "stage_index": stage_index,
                "color": color,
                "layout_orientation": grouped[0].get("layout_orientation", PORTRAIT_ORIENTATION),
                "sheet_ids": sheet_ids,
                "stack_size": pile_total,
                "shared_rip_widths": ordered_widths,
                "saved_rip_passes": (pile_total - 1) * len(ordered_widths),
                "parent_group_ids": [],
            })

    return groups
