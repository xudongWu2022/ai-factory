import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from cutting.stack.engine import run_engine as run_stack_engine
from cutting.stack.vertical_rip import (
    build_vertical_lanes,
    run_engine as run_vertical_rip_engine,
)
from cutting.t0.rip_stack import (
    LANDSCAPE_ORIENTATION,
    PORTRAIT_ORIENTATION,
    plan_shared_rip_stacks,
)


COLOR = "WhiteBirch"
INVENTORY = {
    (COLOR, 18.0): {
        "T0-RAW": {
            "board_type": "T0-RAW",
            "Height": 2438.4,
            "Width": 1219.2,
            "qty": 60,
            "color": COLOR,
        }
    }
}


def _sheet(sheet_id: str, widths: list[float], pile: int = 1, **extra) -> dict:
    sheet = {
        "sheet_id": sheet_id,
        "layout_orientation": PORTRAIT_ORIENTATION,
        "trim_loss": 5.0,
        "strips": [{"strip_width": width} for width in widths],
        "strip_widths": list(widths),
    }
    if pile > 1:
        sheet["t0_sheet_stack"] = pile
    sheet.update(extra)
    return sheet


def _parts(specs) -> list[dict]:
    parts = []
    for length, width, quantity in specs:
        for index in range(quantity):
            parts.append({
                "part_id": f"P-{length}x{width}-{index}-{len(parts)}",
                "component": "Adjustable Shelf",
                "cab_id": "C1",
                "cab_type": "Base",
                "Height": length,
                "Width": width,
                "cut_length": length,
                "cut_width": width,
                "color": COLOR,
            })
    return parts


def _run(engine, module: str, specs, **kwargs) -> dict:
    parts = _parts(specs)
    with tempfile.TemporaryDirectory() as temp_dir:
        output_path = str(Path(temp_dir) / "cut-result.json")
        with (
            patch(f"{module}.load_parts", return_value=(parts, [])),
            patch(f"{module}.load_inventory", return_value=INVENTORY),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            return engine(
                "unused-parts.xlsx",
                output_path=output_path,
                force_t0_start=True,
                **kwargs,
            )


class SharedRipPlannerTests(unittest.TestCase):
    def test_identical_ordered_widths_share_one_rip(self):
        sheets = [
            _sheet("T0-001", [876.3, 876.3, 573.6]),
            _sheet("T0-002", [876.3, 876.3, 573.6]),
        ]

        groups = plan_shared_rip_stacks(sheets, COLOR, group_prefix="TST-T0-RIP")

        self.assertEqual(1, len(groups))
        self.assertEqual("TST-T0-RIP-WhiteBirch-001", groups[0]["group_id"])
        self.assertEqual(2, groups[0]["stack_size"])
        self.assertEqual([876.3, 876.3, 573.6], groups[0]["shared_rip_widths"])
        self.assertEqual(3, groups[0]["saved_rip_passes"])
        self.assertEqual([0, 1], [sheet["rip_stack_layer"] for sheet in sheets])
        self.assertTrue(all(sheet["individual_rip_widths"] == [] for sheet in sheets))

    def test_partial_width_match_never_shares_a_rip(self):
        sheets = [
            _sheet("T0-001", [876.3, 876.3, 573.6]),
            _sheet("T0-002", [876.3, 573.6]),
        ]

        self.assertEqual([], plan_shared_rip_stacks(sheets, COLOR, group_prefix="TST-T0-RIP"))
        self.assertNotIn("rip_stack_group_id", sheets[0])
        self.assertNotIn("rip_stack_group_id", sheets[1])

    def test_same_widths_in_a_different_order_never_share_a_rip(self):
        sheets = [
            _sheet("T0-001", [573.6, 876.3]),
            _sheet("T0-002", [876.3, 573.6]),
        ]

        self.assertEqual([], plan_shared_rip_stacks(sheets, COLOR, group_prefix="TST-T0-RIP"))

    def test_a_different_saw_setup_never_shares_a_rip(self):
        sheets = [
            _sheet("T0-001", [876.3, 573.6]),
            _sheet("T0-002", [876.3, 573.6], layout_orientation=LANDSCAPE_ORIENTATION),
        ]

        self.assertEqual([], plan_shared_rip_stacks(sheets, COLOR, group_prefix="TST-T0-RIP"))

    def test_pile_height_counts_physical_sheets_not_plan_entries(self):
        # A ×2 整张叠切 entry brings two raw sheets to the shared rip, so the
        # badge must read ×3 and the third sheet starts at layer 2.
        sheets = [
            _sheet("T0-001", [876.3, 573.6], pile=2),
            _sheet("T0-002", [876.3, 573.6]),
        ]

        groups = plan_shared_rip_stacks(sheets, COLOR, group_prefix="TST-T0-RIP")

        self.assertEqual(3, groups[0]["stack_size"])
        self.assertEqual(3, sheets[0]["rip_stack_size"])
        self.assertEqual([0, 2], [sheet["rip_stack_layer"] for sheet in sheets])
        self.assertEqual(4, groups[0]["saved_rip_passes"])

    def test_a_full_machine_pile_has_no_room_for_another_sheet(self):
        sheets = [
            _sheet("T0-001", [876.3, 573.6], pile=4),
            _sheet("T0-002", [876.3, 573.6]),
        ]

        self.assertEqual([], plan_shared_rip_stacks(sheets, COLOR, group_prefix="TST-T0-RIP"))
        self.assertNotIn("rip_stack_group_id", sheets[0])
        self.assertNotIn("rip_stack_group_id", sheets[1])

    def test_batches_never_exceed_the_machine_pile(self):
        sheets = [_sheet(f"T0-00{index + 1}", [876.3, 573.6], pile=2) for index in range(3)]

        groups = plan_shared_rip_stacks(sheets, COLOR, group_prefix="TST-T0-RIP")

        self.assertEqual(1, len(groups))
        self.assertEqual(4, groups[0]["stack_size"])
        self.assertEqual(["T0-001", "T0-002"], groups[0]["sheet_ids"])
        self.assertNotIn("rip_stack_group_id", sheets[2])

    def test_five_single_sheets_split_into_one_group_of_four(self):
        sheets = [_sheet(f"T0-00{index + 1}", [876.3, 573.6]) for index in range(5)]

        groups = plan_shared_rip_stacks(sheets, COLOR, group_prefix="TST-T0-RIP")

        self.assertEqual([4], [group["stack_size"] for group in groups])
        self.assertNotIn("rip_stack_group_id", sheets[4])

    def test_replanning_clears_the_previous_group(self):
        sheets = [
            _sheet("T0-001", [876.3, 573.6]),
            _sheet("T0-002", [876.3, 573.6]),
        ]
        plan_shared_rip_stacks(sheets, COLOR, group_prefix="TST-T0-RIP")
        sheets[1]["strip_widths"] = [876.3]
        sheets[1]["strips"] = [{"strip_width": 876.3}]

        self.assertEqual([], plan_shared_rip_stacks(sheets, COLOR, group_prefix="TST-T0-RIP"))
        self.assertNotIn("rip_stack_group_id", sheets[0])
        self.assertNotIn("shared_rip_widths", sheets[1])


class StackEfficiencySharedRipTests(unittest.TestCase):
    def test_sheets_with_equal_rips_but_different_cross_cuts_share_one_rip(self):
        # 整张叠切 cannot merge these two sheets — their cross-cut contents
        # differ — but both rip 800 + 400, so the raw sheets pile for the rip.
        result = _run(run_stack_engine, "cutting.stack.engine", [
            (1200.0, 400.0, 2),
            (1200.0, 800.0, 2),
            (600.0, 400.0, 4),
            (600.0, 800.0, 4),
        ])

        plan = result["t0_plan"]
        sheets = plan["t0_sheets"]
        groups = plan["rip_stack_groups"]

        self.assertEqual(2, plan["t0_sheets_needed"])
        self.assertEqual(1, len(sheets[0]["rip_stack_stages"]))
        self.assertEqual(1, len(groups))
        self.assertEqual(2, groups[0]["stack_size"])
        self.assertEqual([800.0, 400.0], groups[0]["shared_rip_widths"])
        self.assertEqual(PORTRAIT_ORIENTATION, groups[0]["layout_orientation"])
        self.assertEqual(
            [sheet["sheet_id"] for sheet in sheets],
            groups[0]["sheet_ids"],
        )
        self.assertTrue(all(sheet.get("t0_sheet_stack", 1) == 1 for sheet in sheets))

    def test_a_shared_rip_counts_the_sheets_already_stacked_whole(self):
        result = _run(run_stack_engine, "cutting.stack.engine", [
            (2400.0, 600.0, 2),
            (800.0, 600.0, 6),
        ])

        plan = result["t0_plan"]
        groups = plan["rip_stack_groups"]
        piles = {
            sheet["sheet_id"]: sheet.get("t0_sheet_stack", 1)
            for sheet in plan["t0_sheets"]
        }

        self.assertEqual(1, len(groups))
        self.assertEqual([600.0, 600.0], groups[0]["shared_rip_widths"])
        self.assertEqual(
            sum(piles[sheet_id] for sheet_id in groups[0]["sheet_ids"]),
            groups[0]["stack_size"],
        )
        self.assertGreater(groups[0]["stack_size"], len(groups[0]["sheet_ids"]))

    def test_a_full_pile_and_its_only_peer_stay_unshared(self):
        result = _run(run_stack_engine, "cutting.stack.engine", [
            (2400.0, 500.0, 2),
            (2400.0, 700.0, 2),
            (1200.0, 500.0, 4),
            (1200.0, 700.0, 4),
        ])

        plan = result["t0_plan"]
        piles = sorted(sheet.get("t0_sheet_stack", 1) for sheet in plan["t0_sheets"])

        self.assertEqual([2, 4], piles)
        self.assertEqual([], plan["rip_stack_groups"])

    def test_dedicated_stretcher_boards_never_join_a_shared_rip(self):
        result = _run(
            run_stack_engine,
            "cutting.stack.engine",
            [
                (1200.0, 400.0, 2),
                (1200.0, 800.0, 2),
                (600.0, 400.0, 4),
                (600.0, 800.0, 4),
                (700.0, 100.6, 48),
            ],
            stretcher_board=True,
        )

        plan = result["t0_plan"]
        stretcher_ids = {
            sheet["sheet_id"]
            for sheet in plan["t0_sheets"]
            if sheet.get("stretcher_board")
        }

        self.assertTrue(stretcher_ids)
        self.assertTrue(all(
            "rip_stack_group_id" not in sheet
            for sheet in plan["t0_sheets"]
            if sheet.get("stretcher_board")
        ))
        for group in plan["rip_stack_groups"]:
            self.assertEqual([], [sid for sid in group["sheet_ids"] if sid in stretcher_ids])


class StackStretcherAndRecoveryTests(unittest.TestCase):
    """拉条一律单独开板;叠切策略只出废料,不出回收板材。"""

    SPECS = [
        (1200.0, 400.0, 6),
        (600.0, 800.0, 6),
        # 只有 4 根拉条 —— 远不够装满一张专用板,照样要单独开板。
        (700.0, 100.6, 4),
    ]

    def _stretcher_sheet_ids(self, result: dict) -> set[str]:
        return {
            sheet["sheet_id"]
            for sheet in result["t0_plan"]["t0_sheets"]
            if sheet.get("stretcher_board")
        }

    def test_a_handful_of_stretchers_still_opens_a_dedicated_sheet(self):
        # 引擎按 cut_width 认拉条,不看部件名,所以这里也按宽度数。
        def is_stretcher(part: dict) -> bool:
            return abs(float(part["cut_width"]) - 100.6) < 0.05

        result = _run(run_stack_engine, "cutting.stack.engine", self.SPECS)

        dedicated = self._stretcher_sheet_ids(result)
        self.assertEqual(1, len(dedicated))

        stretcher_sheets = {
            board["t0_sheet_id"]
            for board in result["boards"]
            for part in board["parts"]
            if is_stretcher(part)
        }
        self.assertEqual(dedicated, stretcher_sheets)

        placed = sum(
            1
            for board in result["boards"]
            for part in board["parts"]
            if is_stretcher(part)
        )
        self.assertEqual(4, placed)

        # 专用板上不许出现别的板件。
        for board in result["boards"]:
            if board.get("t0_sheet_id") not in dedicated:
                continue
            self.assertTrue(all(is_stretcher(part) for part in board["parts"]))

    def test_stack_engine_leaves_width_residuals_as_waste(self):
        result = _run(run_stack_engine, "cutting.stack.engine", self.SPECS)

        self.assertEqual([], result.get("recovered_inventory", []))
        self.assertEqual(0, result["summary"]["t0_recovered_strips"])
        for sheet in result["t0_plan"]["t0_sheets"]:
            self.assertEqual([], sheet.get("recovered_strips", []))

    def test_vertical_rip_stretcher_sheets_leave_residuals_as_waste(self):
        result = _run(run_vertical_rip_engine, "cutting.stack.vertical_rip", self.SPECS)

        self.assertTrue(self._stretcher_sheet_ids(result))
        self.assertEqual([], result.get("recovered_inventory", []))
        for sheet in result["t0_plan"]["t0_sheets"]:
            self.assertEqual([], sheet.get("recovered_strips", []))


class VerticalRipSharedRipTests(unittest.TestCase):
    def test_full_length_standalone_boards_use_untrimmed_vertical_lanes(self):
        parts = _parts([
            (2436.4, 74.2, 2),
            (2438.4, 111.0, 2),
        ])

        lanes, oversized = build_vertical_lanes(parts, COLOR, trim_loss=5)

        self.assertEqual([], oversized)
        self.assertEqual(4, sum(len(lane["parts"]) for lane in lanes))
        self.assertTrue(all(lane["no_rip_trim"] for lane in lanes))

        cabinet_breakdown = {
            "C1": {
                "cab_type": "standalone",
                "count": len(parts),
                "parts": [
                    {
                        "part_id": part["part_id"],
                        "Height": part["Height"],
                        "Width": part["Width"],
                    }
                    for part in parts
                ],
            }
        }
        result = _run(run_vertical_rip_engine, "cutting.stack.vertical_rip", [
            (2436.4, 74.2, 2),
            (2438.4, 111.0, 2),
        ], cabinet_breakdown=cabinet_breakdown)

        self.assertEqual(4, result["summary"]["total_parts_required"])
        self.assertEqual(4, result["summary"]["total_parts_placed"])
        self.assertTrue(result["summary"]["all_parts_cut"])
        self.assertEqual([], result["issues"]["oversized_parts"])
        self.assertFalse(any(
            issue["code"] == "CABINET_PART_MISSING"
            for issue in result["issues"].get("integrity", [])
        ))
        self.assertTrue(all(
            sheet.get("no_rip_trim")
            for sheet in result["t0_plan"]["t0_sheets"]
        ))

    def test_lane_layouts_that_rip_alike_share_one_rip(self):
        result = _run(run_vertical_rip_engine, "cutting.stack.vertical_rip", [
            (1200.0, 600.0, 4),
            (1200.0, 300.0, 6),
        ])

        plan = result["t0_plan"]
        groups = plan["rip_stack_groups"]

        self.assertEqual(1, len(groups))
        self.assertEqual(2, groups[0]["stack_size"])
        self.assertEqual([1200.0, 1200.0], groups[0]["shared_rip_widths"])
        self.assertEqual(LANDSCAPE_ORIENTATION, groups[0]["layout_orientation"])
        self.assertTrue(all(
            sheet["rip_stack_size"] == 2 and sheet["shared_rip_widths"] == [1200.0, 1200.0]
            for sheet in plan["t0_sheets"]
            if sheet["sheet_id"] in groups[0]["sheet_ids"]
        ))

    def test_portrait_stretcher_sheets_never_join_a_landscape_rip(self):
        result = _run(run_vertical_rip_engine, "cutting.stack.vertical_rip", [
            (1200.0, 600.0, 4),
            (1200.0, 300.0, 6),
            (700.0, 100.6, 24),
        ])

        plan = result["t0_plan"]
        portrait_ids = {
            sheet["sheet_id"]
            for sheet in plan["t0_sheets"]
            if sheet.get("layout_orientation") == PORTRAIT_ORIENTATION
        }

        self.assertTrue(portrait_ids)
        self.assertTrue(plan["rip_stack_groups"])
        for group in plan["rip_stack_groups"]:
            self.assertEqual(LANDSCAPE_ORIENTATION, group["layout_orientation"])
            self.assertEqual([], [sid for sid in group["sheet_ids"] if sid in portrait_ids])

    def test_sheets_that_rip_differently_stay_unshared(self):
        result = _run(run_vertical_rip_engine, "cutting.stack.vertical_rip", [
            (1200.0, 600.0, 4),
            (800.0, 600.0, 6),
        ])

        plan = result["t0_plan"]

        self.assertEqual([], plan["rip_stack_groups"])
        self.assertTrue(all(
            "rip_stack_group_id" not in sheet for sheet in plan["t0_sheets"]
        ))


if __name__ == "__main__":
    unittest.main()
