import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cabinet_calculator as calculator
from cabinet_calculator import calculate_panels, EDGE_BAND_THICKNESS


def _parts(cab_type, structure="v2"):
    return {
        p["component"]: p
        for p in calculate_panels(
            width_mm=762.0,
            depth_mm=609.6,
            height_mm=876.3,
            cab_type=cab_type,
            adj_shelf=1,
            fixed_shelf=2,
            structure=structure,
        )
    }


@pytest.mark.parametrize("cab_type", ["wall", "base", "tall"])
def test_v2_preserves_current_dimensions(cab_type):
    parts = _parts(cab_type)
    assert parts["Side Panel"]["width"] == 609.6
    assert parts["Side Panel"]["cut_width"] == 608.6
    assert parts["Back Panel"]["width"] == 732.0
    assert parts["Back Panel"]["cut_width"] == 732.0
    assert parts["Bottom Panel"]["width"] == 591.6
    assert parts["Bottom Panel"]["cut_width"] == 590.6


@pytest.mark.parametrize("cab_type", ["wall", "base", "tall"])
def test_v1_wrap_structure_changes_side_and_back_only(cab_type):
    parts = _parts(cab_type, "v1")
    assert parts["Side Panel"]["length"] == 876.3
    assert parts["Side Panel"]["width"] == 591.6
    assert parts["Side Panel"]["cut_width"] == 590.6
    assert parts["Back Panel"]["length"] == 876.3
    assert parts["Back Panel"]["width"] == 762.0
    assert parts["Back Panel"]["cut_width"] == 762.0
    assert parts["Bottom Panel"]["length"] == 726.0
    assert parts["Bottom Panel"]["width"] == 591.6
    assert parts["Bottom Panel"]["cut_width"] == 590.6
    assert parts["Adjustable Shelf"]["width"] == 571.6
    assert parts["Fixed Shelf"]["width"] == 591.6


def test_adjustable_shelf_has_front_closure_and_install_clearance():
    shelf = next(
        p for p in calculate_panels(
            width_mm=762.0,
            depth_mm=609.6,
            height_mm=876.3,
            cab_type="base",
            adj_shelf=1,
            fixed_shelf=0,
            structure="v1",
        )
        if p["component"] == "Adjustable Shelf"
    )
    assert shelf["width"] == 571.6       # D - t - 20
    assert shelf["length"] == 724.0      # W - 2t - 2mm clearance
    assert shelf["cut_length"] == 722.0  # W - 2t - 2mm edge band - 2mm clearance
    assert shelf["cut_width"] == 569.6   # finished width - 2mm edge band


def test_blind_cabinet_shelves_consume_an_extra_front_filler_thickness():
    parts = calculate_panels(
        width_mm=990.6,
        depth_mm=609.6,
        height_mm=876.3,
        cab_type="base",
        adj_shelf=1,
        fixed_shelf=1,
        structure="v2",
        front_filler_present=True,
    )
    by_component = {p["component"]: p for p in parts}
    assert by_component["Adjustable Shelf"]["width"] == 553.6
    assert by_component["Adjustable Shelf"]["cut_width"] == 551.6
    assert by_component["Fixed Shelf"]["width"] == 573.6
    assert by_component["Fixed Shelf"]["cut_width"] == 572.6


def test_wall_vertical_cut_reduction_applies_to_both_structures():
    for structure in ("v1", "v2"):
        parts = _parts("wall", structure)
        assert parts["Side Panel"]["cut_length"] == 874.3
        assert parts["Back Panel"]["cut_length"] == 874.3


def test_missing_or_invalid_structure_defaults_to_v2():
    baseline = _parts("base", "v2")
    for structure in (None, "", "legacy", "V1"):
        parts = _parts("base", structure)
        assert parts["Side Panel"]["width"] == baseline["Side Panel"]["width"]
        assert parts["Back Panel"]["width"] == baseline["Back Panel"]["width"]


def test_base_back_panel_reduces_by_configured_toe_kick_height_for_both_structures():
    for structure, expected_width in (("v1", 762.0), ("v2", 732.0)):
        parts = calculate_panels(
            width_mm=762.0,
            depth_mm=609.6,
            height_mm=876.3,
            cab_type="base",
            adj_shelf=0,
            fixed_shelf=0,
            structure=structure,
            toe_kick_height_mm=100.6,
        )
        back = next(p for p in parts if p["component"] == "Back Panel")
        side = next(p for p in parts if p["component"] == "Side Panel")
        assert back["length"] == 775.7
        assert back["cut_length"] == 775.7
        assert back["width"] == expected_width
        # base 柜侧板不缩踢脚线,只有 tall 缩。
        assert side["length"] == 876.3


def test_only_base_back_reduces_by_toe_kick():
    """2026-08-03 C26224 裁决: tall 背板全高 (TP307218T 实物 1828.8 = H),
    只有 base 背板止于踢脚上沿。原「tall 也扣」零实物出现。"""
    for cab_type, expected_height in (("tall", 876.3), ("wall", 876.3),
                                      ("base", 876.3 - 114.3)):
        parts = calculate_panels(
            width_mm=762.0,
            depth_mm=609.6,
            height_mm=876.3,
            cab_type=cab_type,
            adj_shelf=0,
            fixed_shelf=0,
            structure="v1",
        )
        back = next(p for p in parts if p["component"] == "Back Panel")
        assert back["length"] == expected_height


def test_standalone_board_cutting_sheet_adds_parts(tmp_path, monkeypatch):
    order_path = tmp_path / "standalone_order.xlsx"
    output_path = tmp_path / "parts.xlsx"
    with pd.ExcelWriter(order_path) as writer:
        pd.DataFrame(columns=["ABC Item", "W", "H", "D", "Qty", "Type"]).to_excel(
            writer, sheet_name="Order Input", index=False
        )
        pd.DataFrame([
            {"Cut Length (mm)": 500, "Cut Width (mm)": 300, "Qty": 2},
            {"Cut Length (mm)": "", "Cut Width (mm)": "", "Qty": ""},
        ]).to_excel(writer, sheet_name="单独板子裁切", index=False)

    monkeypatch.setattr(calculator, "load_box_colors", lambda: {"whitebirch": "WhiteBirch"})

    parts, breakdown, skipped, cnc_parts, extra = calculator.process_order(
        str(order_path),
        str(output_path),
        include_skipped_items=True,
    )

    assert skipped == []
    assert cnc_parts == []
    assert extra["standalone_rejected"] == []
    assert len(extra["standalone_boards"]) == 2
    assert list(parts["part_id"]) == ["SB0001", "SB0002"]
    assert set(parts["cab_id"]) == {"单独板子裁切"}
    assert set(parts["component"]) == {"Standalone Board"}
    assert set(parts["Height"]) == {500}
    assert set(parts["Width"]) == {300}
    assert breakdown["单独板子裁切"]["count"] == 2


def test_base_cabinet_stretcher_is_edge_band_corrected():
    stretcher = _parts("base")["Stretcher"]
    assert stretcher["width"] == 100.6
    assert stretcher["cut_width"] == 100.6


@pytest.mark.parametrize(
    "cut_length,cut_width",
    [(600, 100.6), (100.6, 600)],
)
def test_standalone_board_with_stretcher_width_is_detected(tmp_path, monkeypatch, cut_length, cut_width):
    """100.6 in either column marks the row as a stretcher, rotated into the width axis.

    The 单独板子裁切 sheet has no component column, and all three strategies
    recognise a stretcher by cut_width alone.
    """
    order_path = tmp_path / "standalone_stretcher_order.xlsx"
    output_path = tmp_path / "parts.xlsx"
    with pd.ExcelWriter(order_path) as writer:
        pd.DataFrame(columns=["ABC Item", "W", "H", "D", "Qty", "Type"]).to_excel(
            writer, sheet_name="Order Input", index=False
        )
        pd.DataFrame([
            {"Cut Length (mm)": cut_length, "Cut Width (mm)": cut_width, "Qty": 2},
            {"Cut Length (mm)": 500, "Cut Width (mm)": 300, "Qty": 1},
        ]).to_excel(writer, sheet_name="单独板子裁切", index=False)

    monkeypatch.setattr(calculator, "load_box_colors", lambda: {"whitebirch": "WhiteBirch"})

    parts, breakdown, _skipped, _cnc_parts, _extra = calculator.process_order(
        str(order_path),
        str(output_path),
        include_skipped_items=True,
    )

    stretchers = parts[parts["component"] == "Stretcher"]
    assert len(stretchers) == 2
    assert set(stretchers["Width"]) == {100.6}
    assert set(stretchers["cut_width"]) == {100.6}
    assert set(stretchers["Height"]) == {600}
    assert set(stretchers["cut_length"]) == {600}
    assert set(stretchers["cab_id"]) == {"单独板子裁切"}

    plain = parts[parts["component"] == "Standalone Board"]
    assert len(plain) == 1
    assert plain.iloc[0]["Width"] == 300
    assert [p["component"] for p in breakdown["单独板子裁切"]["parts"]] == [
        "Stretcher", "Stretcher", "Standalone Board",
    ]
