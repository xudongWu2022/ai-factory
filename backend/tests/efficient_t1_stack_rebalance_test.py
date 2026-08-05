import sys
import unittest
from collections import Counter
from pathlib import Path


BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from cutting.efficient.packing import ffd_strip_pack


def _parts(specs):
    parts = []
    for length, width, quantity in specs:
        for index in range(quantity):
            parts.append({
                "part_id": f"P-{length}-{width}-{index}-{len(parts)}",
                "Height": length,
                "Width": width,
                "cut_length": length,
                "cut_width": width,
                "component": "test",
                "cab_id": "C1",
                "cab_type": "base",
            })
    return parts


def _length_counts(board):
    return Counter(part["cut_length"] for part in board["parts"])


class EfficientT1StackRebalanceTests(unittest.TestCase):
    def test_rebalances_two_different_74_2_layouts_into_stack_two(self):
        parts = _parts([
            (760.0, 74.2, 2),
            (715.5, 74.2, 4),
        ])

        boards = ffd_strip_pack(
            parts,
            strip_width=74.2,
            board_type="T1-74.2-INV",
        )

        self.assertEqual(2, len(boards))
        expected = Counter({715.5: 2, 760.0: 1})
        self.assertEqual(expected, _length_counts(boards[0]))
        self.assertEqual(expected, _length_counts(boards[1]))
        self.assertEqual(
            sorted(part["part_id"] for part in parts),
            sorted(part["part_id"] for board in boards for part in board["parts"]),
        )
        self.assertTrue(all(board["waste"] >= 0 for board in boards))

    def test_uses_three_layers_when_odd_strip_count_divides_evenly(self):
        parts = _parts([
            (760.0, 74.2, 3),
            (715.5, 74.2, 6),
        ])

        boards = ffd_strip_pack(
            parts,
            strip_width=74.2,
            board_type="T1-74.2-INV",
        )

        self.assertEqual(3, len(boards))
        signatures = [_length_counts(board) for board in boards]
        self.assertEqual([Counter({715.5: 2, 760.0: 1})] * 3, signatures)

    def test_uses_maximum_four_layer_stack_when_demand_divides_evenly(self):
        parts = _parts([
            (760.0, 74.2, 4),
            (715.5, 74.2, 8),
        ])

        boards = ffd_strip_pack(
            parts,
            strip_width=74.2,
            board_type="T1-74.2-INV",
        )

        self.assertEqual(4, len(boards))
        signatures = [_length_counts(board) for board in boards]
        self.assertEqual([Counter({715.5: 2, 760.0: 1})] * 4, signatures)

    def test_does_not_change_strip_count_or_duplicate_parts_when_not_divisible(self):
        parts = _parts([
            (900.0, 74.2, 2),
            (700.0, 74.2, 3),
            (500.0, 74.2, 2),
        ])

        boards = ffd_strip_pack(
            parts,
            strip_width=74.2,
            board_type="T1-74.2-INV",
        )

        self.assertEqual(3, len(boards))
        self.assertEqual(
            sorted(part["part_id"] for part in parts),
            sorted(part["part_id"] for board in boards for part in board["parts"]),
        )
        for board in boards:
            used = sum(part["cut_length"] for part in board["parts"])
            used += max(0, len(board["parts"]) - 1) * board["saw_kerf"]
            self.assertLessEqual(used, board["usable_length"] + 1e-6)


if __name__ == "__main__":
    unittest.main()
