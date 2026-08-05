"""Self-checks for stacked T0 packing (叠切 by construction) + 608.6/303.8 recovery.

Run directly:  python3 backend/tests/test_stack_stacked_pack.py
Or via pytest: pytest backend/tests/test_stack_stacked_pack.py
"""

import json
import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from cutting.stack.constants import RECOVERY_WIDTHS, SAW_KERF, T0_WIDTH  # noqa: E402
from cutting.stack.engine import _run_color  # noqa: E402

TRIM = 5.0
INVENTORY = {
    "T0-1219.2x2438.4": {
        "board_type": "T0-1219.2x2438.4",
        "Height": 2438.4,
        "Width": 1219.2,
        "qty": 100,
        "color": "White",
    },
}


def _base_cabinet_parts(count: int) -> list[dict]:
    """36"W × 24"D base cabinets: 2 sides, 1 bottom, 1 back, 2 stretchers each."""
    parts: list[dict] = []
    pid = 0

    def add(component: str, length: float, width: float):
        nonlocal pid
        pid += 1
        parts.append({
            "part_id": f"P{pid:04d}",
            "Height": length,
            "Width": width,
            "cut_length": length,
            "cut_width": width,
            "component": component,
            "cab_id": f"CAB{(pid - 1) // 6 + 1}",
            "color": "White",
        })

    for _ in range(count):
        add("Side Panel", 876.3, 608.6)
        add("Side Panel", 876.3, 608.6)
        add("Bottom Panel", 878.4, 590.6)
        add("Back Panel", 876.3, 884.4)
        add("Stretcher", 878.4, 100.6)
        add("Stretcher", 878.4, 100.6)
    return parts


def _run(parts):
    return _run_color(parts, dict(INVENTORY), "White", force_t0_start=True,
                      trim_loss=TRIM, t0_id_offset=0)


def test_all_parts_placed_once():
    parts = _base_cabinet_parts(8)
    result = _run(parts)
    placed = [p["part_id"] for b in result["boards"] for p in b["parts"]]
    assert len(placed) == len(parts), f"placed {len(placed)} != {len(parts)}"
    assert len(set(placed)) == len(placed), "a part was placed twice"


def test_sheets_stack_x4():
    result = _run(_base_cabinet_parts(8))
    stacks = [s.get("t0_sheet_stack", 1) for s in result["t0_sheets"]]
    assert all(n == 4 for n in stacks), f"expected all ×4 sheet stacks, got {stacks}"
    assert all(n <= 4 for n in stacks)
    for board in result["boards"]:
        if board.get("source") == "T0":
            layers = board.get("stack_layers", board.get("stack_size", 1))
            gang = board.get("stack_gang", 1)
            assert layers in (2, 4), f"{board['board_id']} stack_layers={layers}"
            assert 1 <= layers <= 4
            assert board.get("stack_size") == layers * gang, \
                f"{board['board_id']} size {board.get('stack_size')} != {layers}×{gang}"


def test_no_stack_exceeds_max():
    result = _run(_base_cabinet_parts(12))
    for sheet in result["t0_sheets"]:
        assert int(sheet.get("t0_sheet_stack", 1)) <= 4
    for board in result["boards"]:
        layers = int(board.get("stack_layers") or 0)
        if layers:
            assert layers <= 4, f"{board['board_id']} stack_layers={layers}"
        assert "stack_layers" in board
        assert "stack_gang" in board


def test_recovery_only_standard_widths():
    result = _run(_base_cabinet_parts(8))
    recovered = result["recovered_inventory"]
    assert recovered, "expected recovered strips from width residuals"
    assert {r["width"] for r in recovered} <= set(RECOVERY_WIDTHS)
    per_sheet = sum(
        len(s["recovered_strips"]) * s.get("t0_sheet_stack", 1)
        for s in result["t0_sheets"]
    )
    assert per_sheet == len(recovered)


def test_sheet_width_budget_holds():
    result = _run(_base_cabinet_parts(8))
    usable = T0_WIDTH - 2 * TRIM
    for sheet in result["t0_sheets"]:
        rec = sheet["recovered_strips"]
        rec_cost = sum(r["width"] for r in rec) + len(rec) * SAW_KERF
        used = sheet["strips_total_width"] + sheet["kerf_loss"] + rec_cost
        assert used <= usable + 1e-6, f"{sheet['sheet_id']} overflows: {used} > {usable}"


def test_deterministic():
    a = json.dumps(_run(_base_cabinet_parts(5)), sort_keys=True, default=str)
    b = json.dumps(_run(_base_cabinet_parts(5)), sort_keys=True, default=str)
    assert a == b


if __name__ == "__main__":
    for fn in (test_all_parts_placed_once, test_sheets_stack_x4,
               test_no_stack_exceeds_max,
               test_recovery_only_standard_widths, test_sheet_width_budget_holds,
               test_deterministic):
        fn()
        print(f"  ✓ {fn.__name__}")
    print("all stack-pack self-checks passed")
