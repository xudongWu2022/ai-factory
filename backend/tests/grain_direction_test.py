import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from cabinet_calculator import parse_grain_direction, parse_grain_overrides, process_order
from cutting.efficient.demand import build_strip_demand
from cutting.efficient.engine import run_engine as run_efficient_engine
from cutting.grain import assert_grain_result, orient_part_for_grain
from cutting.stack.engine import run_engine as run_stack_engine
from cutting.stack.strips import _parts_fit_or_rotate
from cutting.stack.vertical_rip import allocate_vertical_lanes, run_engine as run_vertical_engine


def _grain_part(direction: str, length: float = 300, width: float = 700) -> dict:
    return {
        "part_id": f"P-{direction}",
        "Height": length,
        "Width": width,
        "cut_length": length,
        "cut_width": width,
        "color": "Walnut",
        "has_grain": True,
        "grain_direction": direction,
        "grain_axis": "length" if direction == "LG" else "width",
        "grain_locked": True,
        "grain_rotated": False,
    }


class GrainDirectionTests(unittest.TestCase):
    def test_invalid_direction_and_unknown_override_report_excel_row(self):
        with self.assertRaisesRegex(ValueError, "Excel row 14.*must be LG or SG"):
            parse_grain_direction("Along Length", row=14, field="Grain Direction")
        with self.assertRaisesRegex(ValueError, "Excel row 22.*unknown.*Mystery Panel"):
            parse_grain_overrides("Mystery Panel=SG", row=22)

    def test_lg_and_sg_follow_named_axes_not_numeric_side_length(self):
        lg = orient_part_for_grain(_grain_part("LG", length=300, width=700))
        sg = orient_part_for_grain(_grain_part("SG", length=300, width=700))

        self.assertEqual((300, 700), (lg["cut_length"], lg["cut_width"]))
        self.assertFalse(lg["grain_rotated"])
        self.assertEqual((700, 300), (sg["cut_length"], sg["cut_width"]))
        self.assertTrue(sg["grain_rotated"])
        self.assertEqual(sg, orient_part_for_grain(sg))

    def test_efficient_inventory_matching_never_rotates_locked_part(self):
        part = orient_part_for_grain(_grain_part("LG", length=300, width=700))
        inventory = {
            "T0-RAW": {"Width": 1219.2, "Height": 2438.4, "qty": 5},
            "T1-300": {"Width": 300, "Height": 2438.4, "qty": 5},
        }

        demand = build_strip_demand([part], inventory)

        self.assertTrue(demand[0]["needs_t0"])
        self.assertEqual(700, demand[0]["strip_width"])
        self.assertFalse(demand[0]["parts"][0].get("dynamic_rotated", False))

    def test_stack_rescue_rotation_rejects_locked_part(self):
        part = orient_part_for_grain(_grain_part("LG", length=500, width=1300))
        valid, oversized = _parts_fit_or_rotate([part], trim_loss=5)

        self.assertEqual([], valid)
        self.assertEqual([part], oversized)

    def test_vertical_rip_bypasses_t1_for_locked_grain_lane(self):
        part = orient_part_for_grain(_grain_part("LG", length=300, width=500))
        lane = {"lane_width": 300, "parts": [part], "color": "Walnut"}
        inventory = {
            "T1-300": {"Width": 300, "Height": 2438.4, "qty": 5},
        }

        inventory_lanes, t0_lanes, used = allocate_vertical_lanes(
            [lane], inventory, force_t0_start=False
        )

        self.assertEqual([], inventory_lanes)
        self.assertEqual(1, len(t0_lanes))
        self.assertEqual({}, used)

    def test_validator_rejects_any_second_rotation(self):
        expected = orient_part_for_grain(_grain_part("LG", length=300, width=700))
        changed = {
            **expected,
            "Height": expected["Width"],
            "Width": expected["Height"],
            "cut_length": expected["cut_width"],
            "cut_width": expected["cut_length"],
            "rotated": True,
        }
        with self.assertRaisesRegex(RuntimeError, "Grain constraint violation"):
            assert_grain_result([expected], [{"parts": [changed]}])

    def test_all_three_engines_preserve_the_one_time_grain_orientation(self):
        parts = [
            orient_part_for_grain(_grain_part("LG", length=700, width=300)),
            orient_part_for_grain(_grain_part("SG", length=300, width=700)),
        ]
        inventory = {
            ("Walnut", 18.0): {
                "T0-RAW": {
                    "board_type": "T0-RAW",
                    "Height": 2438.4,
                    "Width": 1219.2,
                    "qty": 10,
                    "color": "Walnut",
                    "thickness": 18.0,
                }
            }
        }
        engines = (
            (run_efficient_engine, "cutting.efficient.engine"),
            (run_stack_engine, "cutting.stack.engine"),
            (run_vertical_engine, "cutting.stack.vertical_rip"),
        )
        for engine, module in engines:
            with self.subTest(engine=module), tempfile.TemporaryDirectory() as temp_dir:
                output_path = str(Path(temp_dir) / "result.json")
                with (
                    patch(f"{module}.load_parts", return_value=(parts, [])),
                    patch(f"{module}.load_inventory", return_value=inventory),
                    contextlib.redirect_stdout(io.StringIO()),
                ):
                    output = engine(
                        "unused.xlsx",
                        output_path=output_path,
                        force_t0_start=True,
                    )
                placed = [part for board in output["boards"] for part in board["parts"]]
                self.assertEqual(2, len(placed))
                self.assertTrue(all(part["grain_locked"] for part in placed))
                sg = next(part for part in placed if part["grain_direction"] == "SG")
                self.assertTrue(sg["grain_rotated"])
                self.assertEqual((700, 300), (sg["cut_length"], sg["cut_width"]))

    def test_standard_cabinet_applies_row_direction_and_component_override(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            order_path = Path(temp_dir) / "order.xlsx"
            output_path = Path(temp_dir) / "parts.xlsx"
            pd.DataFrame([{
                "ABC Item": "TEST-WALL",
                "Type": "wall",
                "W": 30,
                "H": 30,
                "D": 12,
                "Qty": 1,
                "Box Color": "Walnut",
                "Grain Direction": "SG",
                "Grain Overrides": "Top Panel=LG",
            }]).to_excel(order_path, index=False)

            with (
                patch("cabinet_calculator.load_box_colors", return_value={"walnut": "Walnut"}),
                patch("cabinet_calculator.load_box_grain_flags", return_value={"Walnut": True}),
            ):
                result, _ = process_order(str(order_path), str(output_path))

        sides = result[result["component"] == "Side Panel"]
        top = result[result["component"] == "Top Panel"]
        self.assertTrue((sides["grain_direction"] == "SG").all())
        self.assertTrue((sides["grain_axis"] == "width").all())
        self.assertTrue((top["grain_direction"] == "LG").all())

    def test_explicit_direction_enables_grain_when_box_color_is_blank(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            order_path = Path(temp_dir) / "order.xlsx"
            output_path = Path(temp_dir) / "parts.xlsx"
            pd.DataFrame([{
                "ABC Item": "TEST-WALL",
                "Type": "wall",
                "W": 30,
                "H": 30,
                "D": 12,
                "Qty": 1,
                "Box Color": "",
                "Grain Direction": "SG",
            }]).to_excel(order_path, index=False)

            with (
                patch(
                    "cabinet_calculator.load_box_colors",
                    return_value={"whitebirch": "WhiteBirch"},
                ),
                patch(
                    "cabinet_calculator.load_box_grain_flags",
                    return_value={"WhiteBirch": False},
                ),
            ):
                result, _ = process_order(str(order_path), str(output_path))

        self.assertTrue((result["color"] == "WhiteBirch").all())
        self.assertTrue(result["has_grain"].all())
        self.assertTrue(result["grain_locked"].all())
        sides = result[result["component"] == "Side Panel"]
        self.assertTrue((sides["grain_direction"] == "SG").all())
        self.assertTrue((sides["grain_axis"] == "width").all())

    def test_explicit_standalone_direction_enables_grain_with_blank_color(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            order_path = Path(temp_dir) / "order.xlsx"
            output_path = Path(temp_dir) / "parts.xlsx"
            with pd.ExcelWriter(order_path) as writer:
                pd.DataFrame(columns=["ABC Item", "W", "H", "D", "Qty"]).to_excel(
                    writer, sheet_name="Order Input", index=False
                )
                pd.DataFrame([{
                    "Cut Length (mm)": 300,
                    "Cut Width (mm)": 700,
                    "Qty": 1,
                    "Box Color": "",
                    "Grain Direction": "SG",
                }]).to_excel(writer, sheet_name="单独板子裁切", index=False)

            with (
                patch(
                    "cabinet_calculator.load_box_colors",
                    return_value={"whitebirch": "WhiteBirch"},
                ),
                patch(
                    "cabinet_calculator.load_box_grain_flags",
                    return_value={"WhiteBirch": False},
                ),
            ):
                result, _ = process_order(str(order_path), str(output_path))

        self.assertEqual(1, len(result))
        part = result.iloc[0]
        self.assertEqual("WhiteBirch", part["color"])
        self.assertTrue(part["has_grain"])
        self.assertTrue(part["grain_locked"])
        self.assertEqual("SG", part["grain_direction"])
        self.assertEqual("width", part["grain_axis"])

    def test_grained_standalone_row_requires_direction_with_excel_row(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            order_path = Path(temp_dir) / "order.xlsx"
            with pd.ExcelWriter(order_path) as writer:
                pd.DataFrame(columns=["ABC Item", "W", "H", "D", "Qty"]).to_excel(
                    writer, sheet_name="Order Input", index=False
                )
                pd.DataFrame([{
                    "Cut Length (mm)": 300,
                    "Cut Width (mm)": 700,
                    "Qty": 1,
                    "Box Color": "Walnut",
                    "Grain Direction": "",
                }]).to_excel(writer, sheet_name="单独板子裁切", index=False)

            with (
                patch("cabinet_calculator.load_box_colors", return_value={"walnut": "Walnut"}),
                patch("cabinet_calculator.load_box_grain_flags", return_value={"Walnut": True}),
            ):
                with self.assertRaisesRegex(ValueError, "Excel row 2"):
                    process_order(str(order_path), str(Path(temp_dir) / "parts.xlsx"))


if __name__ == "__main__":
    unittest.main()
