import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from cutting.efficient.engine import _run_pipeline_for_color, run_engine
from cutting.efficient.layout import (
    LANDSCAPE_ORIENTATION,
    PORTRAIT_ORIENTATION,
    choose_t0_layout,
    plan_t0_rip_stacks,
    rebalance_t0_for_stack_patterns,
)


def _parts(specs):
    parts = []
    for height, width, quantity in specs:
        for index in range(quantity):
            parts.append({
                "part_id": f"P-{height}-{width}-{index}-{len(parts)}",
                "Height": height,
                "Width": width,
                "cut_length": height,
                "cut_width": width,
                "color": "WhiteBirch",
            })
    return parts


class EfficientDirectionalLayoutTests(unittest.TestCase):
    def test_rebalances_real_515_case_into_one_complete_three_sheet_stack(self):
        widths_by_sheet = [
            [515.0, 112.0, 551.5],
            [515.0, 112.0, 515.0],
            [515.0, 112.0, 515.0],
            [515.0, 513.4, 103.0],
            [551.5, 589.6],
        ]
        sheets = [
            {
                "sheet_id": f"T0-{index + 1:03d}",
                "layout_orientation": PORTRAIT_ORIENTATION,
                "lane_axis_mm": 1219.2,
                "part_axis_mm": 2438.4,
                "trim_loss": 5.0,
                "strips": [{"strip_width": width} for width in widths],
                "strip_widths": list(widths),
            }
            for index, widths in enumerate(widths_by_sheet)
        ]

        swaps = rebalance_t0_for_stack_patterns(sheets)
        groups = plan_t0_rip_stacks(sheets, "WhiteBirch")

        self.assertEqual(1, len(swaps))
        matching = [
            sheet for sheet in sheets
            if sorted(sheet["strip_widths"]) == [112.0, 515.0, 515.0]
        ]
        self.assertEqual(3, len(matching))
        complete_group = next(
            group for group in groups
            if sorted(group["shared_rip_widths"]) == [112.0, 515.0, 515.0]
        )
        self.assertEqual(3, complete_group["stack_size"])
        self.assertTrue(all(sheet["individual_rip_widths"] == [] for sheet in matching))

    def test_partial_515_match_is_rejected_but_exact_pair_stacks(self):
        sheets = [
            {
                "sheet_id": "T0-001",
                "layout_orientation": PORTRAIT_ORIENTATION,
                "strips": [
                    {"strip_width": 515.0},
                    {"strip_width": 112.0},
                    {"strip_width": 551.5},
                ],
                "strip_widths": [515.0, 112.0, 551.5],
            },
            {
                "sheet_id": "T0-002",
                "layout_orientation": PORTRAIT_ORIENTATION,
                "strips": [
                    {"strip_width": 515.0},
                    {"strip_width": 112.0},
                    {"strip_width": 515.0},
                ],
                "strip_widths": [515.0, 112.0, 515.0],
            },
            {
                "sheet_id": "T0-003",
                "layout_orientation": PORTRAIT_ORIENTATION,
                "strips": [
                    {"strip_width": 515.0},
                    {"strip_width": 112.0},
                    {"strip_width": 515.0},
                ],
                "strip_widths": [515.0, 112.0, 515.0],
            },
        ]

        groups = plan_t0_rip_stacks(sheets, "WhiteBirch")

        self.assertEqual(1, len(groups))
        self.assertEqual(2, groups[0]["stack_size"])
        self.assertEqual([515.0, 112.0, 515.0], groups[0]["shared_rip_widths"])
        self.assertNotIn("rip_stack_group_id", sheets[0])
        self.assertEqual([], sheets[1]["individual_rip_widths"])
        self.assertEqual([], sheets[2]["individual_rip_widths"])
        self.assertEqual(1, len(sheets[1]["rip_stack_stages"]))

    def test_real_189_case_stacks_only_identical_004_and_005(self):
        widths_by_sheet = [
            [189.0, 189.0, 786.5],
            [189.0, 189.0, 742.0],
            [189.0, 189.0, 742.0],
            [742.0, 437.2],
        ]
        sheets = [
            {
                "sheet_id": f"T0-00{index + 2}",
                "layout_orientation": PORTRAIT_ORIENTATION,
                "strips": [{"strip_width": width} for width in widths],
                "strip_widths": list(widths),
            }
            for index, widths in enumerate(widths_by_sheet)
        ]

        groups = plan_t0_rip_stacks(sheets, "WhiteBirch")

        self.assertEqual(1, len(groups))
        self.assertEqual([189.0, 189.0, 742.0], groups[0]["shared_rip_widths"])
        self.assertEqual(2, groups[0]["stack_size"])
        self.assertNotIn("rip_stack_group_id", sheets[0])
        self.assertEqual([], sheets[1]["individual_rip_widths"])
        self.assertEqual([], sheets[2]["individual_rip_widths"])
        self.assertNotIn("rip_stack_group_id", sheets[3])

    def test_partial_common_width_does_not_create_a_stack_group(self):
        sheets = [
            {
                "sheet_id": "T0-001",
                "layout_orientation": PORTRAIT_ORIENTATION,
                "strips": [
                    {"strip_width": 742.0},
                    {"strip_width": 189.0},
                    {"strip_width": 189.0},
                ],
                "strip_widths": [742.0, 189.0, 189.0],
            },
            {
                "sheet_id": "T0-002",
                "layout_orientation": PORTRAIT_ORIENTATION,
                "strips": [
                    {"strip_width": 742.0},
                    {"strip_width": 437.2},
                ],
                "strip_widths": [742.0, 437.2],
            },
        ]

        groups = plan_t0_rip_stacks(sheets, "WhiteBirch")

        self.assertEqual([], groups)
        self.assertNotIn("rip_stack_group_id", sheets[0])
        self.assertNotIn("rip_stack_group_id", sheets[1])

    def test_same_width_multiset_in_different_order_does_not_stack(self):
        sheets = [
            {
                "sheet_id": "T0-001",
                "strips": [{"strip_width": 300.0}, {"strip_width": 800.0}],
                "strip_widths": [300.0, 800.0],
            },
            {
                "sheet_id": "T0-002",
                "strips": [{"strip_width": 800.0}, {"strip_width": 300.0}],
                "strip_widths": [800.0, 300.0],
            },
        ]

        groups = plan_t0_rip_stacks(sheets, "WhiteBirch")

        self.assertEqual([], groups)

    def test_pipeline_rejects_figure_two_partial_742_match(self):
        parts = _parts([(800, 742, 6), (1000, 437.2, 2), (600, 189, 8)])
        inventory = {
            "T0-RAW": {
                "board_type": "T0-RAW",
                "Height": 2438.4,
                "Width": 1219.2,
                "qty": 10,
                "color": "WhiteBirch",
            }
        }

        result = _run_pipeline_for_color(
            parts,
            inventory,
            "WhiteBirch",
            force_t0_start=True,
        )

        self.assertEqual(2, result["t0_sheets_used"])
        self.assertEqual([], result["t0_rip_stack_groups"])

    def test_dynamic_rotation_saves_the_extra_portrait_sheet(self):
        # The old fixed orientation needed two portrait sheets. With grain-safe
        # rotation enabled, the 300×400 family turns to 400×300 and fits in one.
        parts = _parts([(300, 200, 8), (300, 400, 8)])

        layout = choose_t0_layout([{"parts": parts}], "T0-RAW")

        self.assertEqual(PORTRAIT_ORIENTATION, layout["orientation"])
        self.assertEqual(1, layout["plan"]["t0_sheets_needed"])
        self.assertEqual(
            1,
            layout["candidates"][PORTRAIT_ORIENTATION]["t0_sheets_needed"],
        )
        self.assertGreater(layout["candidates"][PORTRAIT_ORIENTATION]["rotated_parts"], 0)

    def test_same_unordered_size_family_uses_one_common_orientation(self):
        parts = _parts([(300, 500, 4), (500, 300, 4)])

        layout = choose_t0_layout([{"parts": parts}], "T0-RAW")

        oriented_dims = {
            (part["cut_length"], part["cut_width"])
            for grouped in layout["parts_by_width"].values()
            for part in grouped
        }
        self.assertEqual(1, len(oriented_dims))

    def test_equal_2d_sizes_form_repeated_t1_patterns(self):
        parts = _parts([(200, 400, 12), (400, 200, 12)])

        layout = choose_t0_layout([{"parts": parts}], "T0-RAW")

        self.assertGreater(layout["repeat_pattern_savings"], 0)
        oriented_dims = {
            (part["cut_length"], part["cut_width"])
            for grouped in layout["parts_by_width"].values()
            for part in grouped
        }
        self.assertEqual(1, len(oriented_dims))

    def test_keeps_width_axis_when_it_has_fewer_rip_lanes(self):
        parts = _parts([(200, 300, 8), (400, 300, 8)])

        layout = choose_t0_layout([{"parts": parts}], "T0-RAW")

        self.assertEqual(PORTRAIT_ORIENTATION, layout["orientation"])
        self.assertEqual(1, layout["plan"]["t0_sheets_needed"])
        self.assertLess(
            layout["candidates"][PORTRAIT_ORIENTATION]["strip_count"],
            layout["candidates"][LANDSCAPE_ORIENTATION]["strip_count"],
        )

    def test_pipeline_places_every_part_without_recovery_inventory(self):
        parts = _parts([(300, 200, 8), (300, 400, 8)])
        inventory = {
            "T0-RAW": {
                "board_type": "T0-RAW",
                "Height": 2438.4,
                "Width": 1219.2,
                "qty": 10,
                "color": "WhiteBirch",
            }
        }

        result = _run_pipeline_for_color(
            parts,
            inventory,
            "WhiteBirch",
            force_t0_start=True,
        )

        self.assertEqual(1, result["t0_sheets_used"])
        self.assertEqual(len(parts), sum(len(board["parts"]) for board in result["boards"]))
        self.assertEqual([], result["recovered_inventory"])
        self.assertEqual(0, result["t0_recovered_strips"])
        self.assertTrue(all(
            sheet["recovered_strips"] == []
            for sheet in result["t0_plan"]["t0_sheets"]
        ))
        self.assertTrue(all(
            sheet["fill_status"] == "all_demand_placed"
            and sheet["fillable_unplaced_parts"] == 0
            for sheet in result["t0_plan"]["t0_sheets"]
        ))

    def test_full_result_validates_dynamically_rotated_portrait_axes(self):
        parts = _parts([(300, 200, 8), (300, 400, 8)])
        inventory = {
            ("WhiteBirch", 18.0): {
                "T0-RAW": {
                    "board_type": "T0-RAW",
                    "Height": 2438.4,
                    "Width": 1219.2,
                    "qty": 10,
                    "color": "WhiteBirch",
                }
            }
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            output_path = str(Path(temp_dir) / "cut-result.json")
            with (
                patch("cutting.efficient.engine.load_parts", return_value=(parts, [])),
                patch("cutting.efficient.engine.load_inventory", return_value=inventory),
            ):
                result = run_engine(
                    "unused-parts.xlsx",
                    output_path=output_path,
                    force_t0_start=True,
                )

        self.assertTrue(result["summary"]["all_parts_cut"])
        self.assertEqual(1, result["summary"]["t0_sheets_used"])
        self.assertEqual(
            "dynamic_length_width_with_rotation",
            result["summary"]["dimension_matching"],
        )
        self.assertGreater(result["summary"]["dynamic_rotated_parts"], 0)
        self.assertNotIn("recovered_inventory", result)
        self.assertNotIn("integrity", result["issues"])
        self.assertEqual(
            PORTRAIT_ORIENTATION,
            result["t0_plan"]["t0_sheets"][0]["layout_orientation"],
        )


if __name__ == "__main__":
    unittest.main()
