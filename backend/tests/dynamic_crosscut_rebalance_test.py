import sys
import unittest
from collections import Counter
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from cutting.stack.constants import BOARD_HEIGHT
from cutting.stack.crosscut_rebalance import rebalance_crosscut_strips_in_place
from cutting.stack.engine import _rebalance_stack_cut_sources
from cutting.stack.primitives import _cut_length, _cut_width
from cutting.stack.strips import _refresh_strip_pattern
from cutting.stack.t0_packer import _bundle_into_stacks
from cutting.stack.vertical_rip import (
    _rebalance_vertical_stretcher_strips,
    _rebalance_vertical_t0_sheet_lanes,
)


def part(part_id, length, width, color="WhiteBirch"):
    return {
        "part_id": part_id,
        "Height": length,
        "Width": width,
        "cut_length": length,
        "cut_width": width,
        "color": color,
    }


def strip(strip_id, lengths, width=74.2, color="WhiteBirch", context="T0-001"):
    row = {
        "strip_id": strip_id,
        "strip_width": width,
        "parts": [
            part(f"{strip_id}-{index}", length, width, color)
            for index, length in enumerate(lengths)
        ],
        "color": color,
        "no_trim": False,
        "usable_length": BOARD_HEIGHT - 10,
        "stack_context_key": context,
    }
    _refresh_strip_pattern(row)
    return row


class DynamicCrosscutRebalanceTests(unittest.TestCase):
    def test_averages_three_existing_strips_into_one_x3_pattern(self):
        strips = [
            strip("A", [760.0, 760.0, 760.0]),
            strip("B", [715.5, 715.5, 715.5]),
            strip("C", [715.5, 715.5, 715.5]),
        ]
        original_objects = [id(row) for row in strips]
        original_parts = Counter(
            p["part_id"] for row in strips for p in row["parts"]
        )

        result = rebalance_crosscut_strips_in_place(
            strips,
            axis_length=_cut_length,
            lane_fill_width=_cut_width,
            board_length=BOARD_HEIGHT,
            trim_loss=5,
            pool_key=lambda row: (
                row["stack_context_key"],
                row["strip_width"],
                row["color"],
            ),
            refresh_strip=_refresh_strip_pattern,
        )

        self.assertIs(result, strips)
        self.assertEqual(original_objects, [id(row) for row in result])
        self.assertEqual(
            original_parts,
            Counter(p["part_id"] for row in result for p in row["parts"]),
        )
        self.assertEqual(1, len({row["pattern_key"] for row in result}))
        self.assertEqual(
            Counter({760.0: 1, 715.5: 2}),
            Counter(p["cut_length"] for p in result[0]["parts"]),
        )

    def test_does_not_mix_different_physical_pool_keys(self):
        strips = [
            strip("A", [760.0, 760.0], context="T0-001"),
            strip("B", [715.5, 715.5], context="T0-002"),
        ]
        before = [[p["part_id"] for p in row["parts"]] for row in strips]

        rebalance_crosscut_strips_in_place(
            strips,
            axis_length=_cut_length,
            lane_fill_width=_cut_width,
            board_length=BOARD_HEIGHT,
            trim_loss=5,
            pool_key=lambda row: (
                row["stack_context_key"],
                row["strip_width"],
                row["color"],
            ),
            refresh_strip=_refresh_strip_pattern,
        )

        self.assertEqual(
            before,
            [[p["part_id"] for p in row["parts"]] for row in strips],
        )

    def test_non_divisible_pool_keeps_original_part_assignments(self):
        strips = [
            strip("A", [760.0, 760.0]),
            strip("B", [715.5, 715.5, 715.5]),
        ]
        before = [[p["part_id"] for p in row["parts"]] for row in strips]

        rebalance_crosscut_strips_in_place(
            strips,
            axis_length=_cut_length,
            lane_fill_width=_cut_width,
            board_length=BOARD_HEIGHT,
            trim_loss=5,
            pool_key=lambda row: (
                row["stack_context_key"],
                row["strip_width"],
                row["color"],
            ),
            refresh_strip=_refresh_strip_pattern,
        )

        self.assertEqual(
            before,
            [[p["part_id"] for p in row["parts"]] for row in strips],
        )

    def test_rebalanced_stack_strips_bundle_as_one_three_member_take(self):
        strips = [
            strip("A", [760.0, 760.0, 760.0]),
            strip("B", [715.5, 715.5, 715.5]),
            strip("C", [715.5, 715.5, 715.5]),
        ]
        for index, row in enumerate(strips):
            row["t0_sheet_id"] = "T0-001"
            row["t0_strip_position"] = index * 79.2

        _rebalance_stack_cut_sources([], strips, trim_loss=5)
        _bundle_into_stacks(strips, pattern_prefix="TEST-")

        self.assertEqual(1, len({row["stack_group_id"] for row in strips}))
        self.assertTrue(all(row["stack_size"] == 3 for row in strips))
        self.assertTrue(all(1 <= row["stack_layers"] <= 4 for row in strips))

    def test_vertical_rip_rebalances_lanes_inside_one_t0_sheet(self):
        lane_a = {
            "lane_width": 1300.0,
            "strip_width": 1300.0,
            "parts": [
                part("A490-1", 1300, 490),
                part("A490-2", 1300, 490),
                part("A200", 1300, 200),
            ],
            "color": "WhiteBirch",
            "pattern_key": "1300|490+490+200",
        }
        lane_b = {
            "lane_width": 1300.0,
            "strip_width": 1300.0,
            "parts": [
                part(f"B200-{index}", 1300, 200)
                for index in range(5)
            ],
            "color": "WhiteBirch",
            "pattern_key": "1300|200+200+200+200+200",
        }
        sheet = {
            "lanes": [lane_a, lane_b],
            "remaining_x": 0.0,
            "layout_orientation": "landscape_long_axis",
        }
        lane_ids = [id(lane) for lane in sheet["lanes"]]

        result = _rebalance_vertical_t0_sheet_lanes(
            [sheet],
            "WhiteBirch",
            trim_loss=5,
        )

        self.assertIs(result[0], sheet)
        self.assertEqual(lane_ids, [id(lane) for lane in result[0]["lanes"]])
        self.assertEqual(
            result[0]["lanes"][0]["pattern_key"],
            result[0]["lanes"][1]["pattern_key"],
        )
        self.assertEqual(
            [490.0, 200.0, 200.0, 200.0],
            [p["cut_width"] for p in result[0]["lanes"][0]["parts"]],
        )

    def test_vertical_stretchers_rebalance_after_dedicated_t0_rip(self):
        strips = [
            strip("ST-A", [760.0, 760.0, 760.0], width=100.6, context="unused"),
            strip("ST-B", [715.5, 715.5, 715.5], width=100.6, context="unused"),
            strip("ST-C", [715.5, 715.5, 715.5], width=100.6, context="unused"),
        ]
        for index, row in enumerate(strips):
            row.update({
                "t0_sheet_id": "T0-STRETCHER-001",
                "t0_strip_position": index * 106.6,
                "stretcher_phase": True,
                "stretcher_stack_ignored": True,
            })
        original_objects = [id(row) for row in strips]
        original_positions = [row["t0_strip_position"] for row in strips]

        result = _rebalance_vertical_stretcher_strips(
            strips,
            "WhiteBirch",
            trim_loss=5,
        )

        self.assertEqual(original_objects, [id(row) for row in result])
        self.assertEqual(
            original_positions,
            [row["t0_strip_position"] for row in result],
        )
        self.assertEqual(1, len({row["pattern_key"] for row in result}))
        self.assertEqual(1, len({row["stack_group_id"] for row in result}))
        self.assertTrue(all(row["stack_size"] == 3 for row in result))
        self.assertTrue(all(1 <= row["stack_layers"] <= 4 for row in result))
        self.assertTrue(all(
            not row["stack_group_id"].startswith("VRS-STRETCHER-")
            for row in result
        ))


if __name__ == "__main__":
    unittest.main()
