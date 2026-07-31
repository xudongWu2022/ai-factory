from cutting.stack.vertical_rip import (
    _rebalance_vertical_inventory_lanes,
    allocate_vertical_lanes,
    build_vertical_lanes,
    pack_vertical_t0_lanes,
    optimize_vertical_t0_lanes,
    rebalance_vertical_sheets_for_stacks,
    stack_identical_vertical_sheets,
)
from cutting.stack.stretcher_board import plan_sequential_stretcher_boards


def part(part_id: str, length: float, width: float) -> dict:
    return {
        "part_id": part_id,
        "component": "Adjustable Shelf",
        "cut_length": length,
        "cut_width": width,
        "Height": length,
        "Width": width,
        "color": "WhiteBirch",
    }


def test_vertical_lanes_use_length_on_the_landscape_x_axis():
    lanes, oversized = build_vertical_lanes([
        part("A", 722.0, 569.6),
        part("B", 722.0, 569.6),
        part("C", 573.6, 285.8),
    ], "WhiteBirch", trim_loss=0)

    assert oversized == []
    assert [(lane["lane_width"], [p["part_id"] for p in lane["parts"]]) for lane in lanes] == [
        (722.0, ["A", "B"]),
        (573.6, ["C"]),
    ]
    assert lanes[0]["used_cross_length"] == 1139.2
    assert lanes[0]["usable_cross_length"] == 1219.2


def _stack_equal_length(parts, trim_loss=5):
    lanes, _ = build_vertical_lanes(parts, "WhiteBirch", trim_loss=trim_loss)
    sheets = pack_vertical_t0_lanes(lanes, trim_loss=trim_loss)
    return stack_identical_vertical_sheets(sheets, max_stack=4)


def test_equal_length_uniform_parts_balance_into_one_x2_stack():
    # 10 identical parts, 4/lane, 2 lanes/sheet.  The greedy builder used to
    # emit board0=(4,4) + board1=(2,_) — a half-empty sheet that stacks with
    # nothing.  Balanced, they must become two identical sheets that stack ×2.
    stacked = _stack_equal_length([part(f"P{i}", 1064.8, 285.8) for i in range(10)])

    assert sum(sheet["t0_sheet_stack"] for sheet in stacked) == 2  # still 2 raw sheets
    assert [sheet["t0_sheet_stack"] for sheet in stacked] == [2]   # cut as one ×2 stack


def test_equal_length_mixed_width_parts_form_identical_stackable_sheets():
    # 4 wide "back" + 6 narrow "side", all one length (matches the reported
    # picture).  Balanced result: two identical sheets → one ×2 stack.
    parts = [part(f"B{i}", 1064.8, 596.9) for i in range(4)] + [
        part(f"S{i}", 1064.8, 285.8) for i in range(6)
    ]
    stacked = _stack_equal_length(parts)

    assert sum(sheet["t0_sheet_stack"] for sheet in stacked) == 2
    assert any(sheet["t0_sheet_stack"] == 2 for sheet in stacked)


def test_orphan_mixed_lengths_share_one_sheet_instead_of_force_break():
    # Two singleton length groups used to each open a board via _sheet_start,
    # even when 722 + 573.6 fit on one landscape T0.
    lanes, _ = build_vertical_lanes([
        part("A", 722.0, 569.6),
        part("B", 573.6, 285.8),
    ], "WhiteBirch", trim_loss=5)
    sheets = pack_vertical_t0_lanes(lanes, trim_loss=5)

    assert len(sheets) == 1
    assert len(sheets[0]["lanes"]) == 2


def test_sparse_cross_width_gaps_absorb_shorter_parts_when_one_t0_is_saved():
    parts = [
        {**part("LONG", 1800.0, 600.0), "grain_locked": True, "grain_direction": "LG"},
        {**part("SHORT", 700.0, 600.0), "grain_locked": True, "grain_direction": "LG"},
    ]
    baseline, oversized = build_vertical_lanes(parts, "WhiteBirch", trim_loss=5)

    optimized, stats = optimize_vertical_t0_lanes(
        parts,
        "WhiteBirch",
        trim_loss=5,
        baseline_lanes=baseline,
    )

    assert oversized == []
    assert stats["applied"] is True
    assert stats["baseline_t0_sheets"] == 2
    assert stats["optimized_t0_sheets"] == 1
    assert stats["t0_sheets_saved"] == 1
    assert len(optimized) == 1
    assert optimized[0]["mixed_length_lane"] is True
    assert optimized[0]["long_edge_trim_parts"] == [
        {"part_id": "SHORT", "cut_length": 700.0, "cut_width": 600.0},
    ]
    assert optimized[0]["pattern_key"] == "MIXED|1800.0|1800.0x600.0+700.0x600.0"


def test_mixed_lane_candidate_is_rejected_when_it_saves_no_raw_sheet():
    parts = [
        part("A", 722.0, 569.6),
        part("B", 573.6, 285.8),
    ]
    baseline, _ = build_vertical_lanes(parts, "WhiteBirch", trim_loss=5)

    optimized, stats = optimize_vertical_t0_lanes(
        parts,
        "WhiteBirch",
        trim_loss=5,
        baseline_lanes=baseline,
    )

    assert stats["applied"] is False
    assert len(optimized) == 2
    assert all(not lane.get("mixed_length_lane") for lane in optimized)


def test_vertical_result_keeps_exact_lengths_separate_without_extra_end_trims(tmp_path, monkeypatch):
    import cutting.stack.vertical_rip as vertical_rip

    order_parts = [
        {**part("LONG", 1800.0, 600.0), "grain_locked": True, "grain_direction": "LG"},
        {**part("SHORT", 700.0, 600.0), "grain_locked": True, "grain_direction": "LG"},
    ]
    monkeypatch.setattr(vertical_rip, "load_parts", lambda _path: (order_parts, []))
    monkeypatch.setattr(vertical_rip, "load_inventory", lambda _path: {
        ("WhiteBirch", 18.0): {
            "T0-1219.2x2438.4": {"Width": 1219.2, "Height": 2438.4, "qty": 2},
        }
    })

    result = vertical_rip.run_engine(
        str(tmp_path / "parts.xlsx"),
        output_path=str(tmp_path / "result.json"),
        force_t0_start=True,
    )

    optimization = result["summary"]["material_optimization"]
    assert result["summary"]["all_parts_cut"] is True
    assert result["summary"]["t0_sheets_used"] == 2
    assert optimization["applied"] is False
    assert optimization["t0_sheets_saved"] == 0
    assert optimization["long_edge_trim_parts"] == 0
    assert optimization["by_material"][0]["policy"] == "exact_dimensions_first"
    assert optimization["by_material"][0]["mixed_length_lanes_enabled"] is False
    assert result["t0_plan"]["material_optimization"] == optimization
    assert all(
        not lane.get("mixed_length_lane")
        for sheet in result["t0_plan"]["t0_sheets"]
        for lane in sheet["lanes"]
    )
    assert {
        lane["lane_width"]
        for sheet in result["t0_plan"]["t0_sheets"]
        for lane in sheet["lanes"]
    } == {1800.0, 700.0}


def test_stack_residual_absorbs_matching_orphan_lanes():
    # ×2 stack of one 1800 lane leaves ~628mm. Two identical 500 orphan lanes
    # must fill both stacked copies (stack first) rather than open a 3rd board.
    parts = [part(f"A{i}", 1800.0, 285.8) for i in range(8)] + [
        part(f"B{i}", 500.0, 700.0) for i in range(2)
    ]
    stacked = _stack_equal_length(parts, trim_loss=5)

    assert sum(sheet["t0_sheet_stack"] for sheet in stacked) == 2
    assert [sheet["t0_sheet_stack"] for sheet in stacked] == [2]
    assert all(len(sheet["lanes"]) == 2 for sheet in stacked)
    assert {lane["lane_width"] for sheet in stacked for lane in sheet["lanes"]} == {1800.0, 500.0}


def test_stack_first_does_not_spend_extra_board_for_uneven_count():
    # 9 identical parts fit in 2 LPT sheets. Do not open a 3rd board just to
    # manufacture a ×3 stack signature — raw T0 count wins.
    stacked = _stack_equal_length([part(f"P{i}", 1064.8, 285.8) for i in range(9)])

    assert sum(sheet["t0_sheet_stack"] for sheet in stacked) == 2


def test_mixed_length_groups_pack_densely_instead_of_one_board_per_length():
    # Screenshot regression: Back/Side 455.2 + Bottom 421.2 + Shelf 417.2 +
    # Bottom 268.8 used to open ~4–6 sparse boards (lock-per-length-stack).
    # Total lane width fits on 2 T0s; packing must not exceed that.
    from cutting.stack.constants import SAW_KERF, T0_WIDTH

    trim_loss = 5.0
    usable = T0_WIDTH - 2 * trim_loss
    side_w = (usable - 3 * SAW_KERF) / 4
    bot_w = (usable - SAW_KERF) / 2
    parts = (
        [part(f"BP{i}", 455.2, usable) for i in range(2)]
        + [part(f"SP{i}", 455.2, side_w) for i in range(4)]
        + [part(f"B421_{i}", 421.2, bot_w) for i in range(4)]
        + [part(f"AS{i}", 417.2, bot_w) for i in range(2)]
        + [part(f"B268_{i}", 268.8, bot_w) for i in range(8)]
    )
    stacked = _stack_equal_length(parts, trim_loss=trim_loss)

    assert sum(sheet["t0_sheet_stack"] for sheet in stacked) == 2


def test_partial_residual_fill_absorbs_single_orphan_into_stack_group():
    # ×2 residual can host a 500 lane, but only one orphan exists. Partial fill
    # places it on one copy (stack demotes to ×1+×1) instead of a 3rd board.
    parts = [part(f"A{i}", 1800.0, 285.8) for i in range(8)] + [
        part("B0", 500.0, 700.0)
    ]
    lanes, _ = build_vertical_lanes(parts, "WhiteBirch", trim_loss=5)
    sheets = pack_vertical_t0_lanes(lanes, trim_loss=5)

    assert len(sheets) == 2
    assert sorted(len(sheet["lanes"]) for sheet in sheets) == [1, 2]
    assert sum(
        1 for sheet in sheets for lane in sheet["lanes"] if lane["lane_width"] == 500.0
    ) == 1


def test_inventory_first_uses_exact_t1_and_t0_start_skips_it():
    lanes, _ = build_vertical_lanes([part("A", 722.0, 569.6)], "WhiteBirch", trim_loss=0)
    inventory = {"T1-722x1219.2": {"Width": 722.0, "Height": 1219.2, "qty": 1}}

    inventory_lanes, t0_lanes, used = allocate_vertical_lanes(lanes, inventory, force_t0_start=False)
    assert [lane["source"] for lane in inventory_lanes] == ["inventory"]
    assert t0_lanes == []
    assert used == {"T1-722x1219.2": 1}

    inventory_lanes, t0_lanes, used = allocate_vertical_lanes(lanes, inventory, force_t0_start=True)
    assert inventory_lanes == []
    assert [lane["source"] for lane in t0_lanes] == ["T0"]
    assert used == {}


def test_inventory_t1_lanes_dynamically_average_into_one_x2_take():
    lane_a_parts = [
        part("A490-1", 1300.0, 490.0),
        part("A490-2", 1300.0, 490.0),
        part("A200", 1300.0, 200.0),
    ]
    lane_b_parts = [part(f"B200-{index}", 1300.0, 200.0) for index in range(5)]
    lanes = [
        {
            "lane_width": 1300.0,
            "parts": lane_parts,
            "source": "inventory",
            "source_board_type": "T1-1300x1219.2",
        }
        for lane_parts in (lane_a_parts, lane_b_parts)
    ]

    balanced = _rebalance_vertical_inventory_lanes(lanes, "WhiteBirch", trim_loss=5)

    assert len(balanced) == 2
    assert balanced[0]["pattern_key"] == balanced[1]["pattern_key"]
    assert [part["cut_width"] for part in balanced[0]["parts"]] == [490.0, 200.0, 200.0, 200.0]
    assert [part["cut_width"] for part in balanced[1]["parts"]] == [490.0, 200.0, 200.0, 200.0]
    assert sorted(
        item["part_id"] for lane in balanced for item in lane["parts"]
    ) == sorted(item["part_id"] for item in lane_a_parts + lane_b_parts)


def test_equal_rip_t0_sheets_dynamically_average_crosscuts_before_stack():
    lane_a_parts = [
        part("A490-1", 1300.0, 490.0),
        part("A490-2", 1300.0, 490.0),
        part("A200", 1300.0, 200.0),
    ]
    lane_b_parts = [part(f"B200-{index}", 1300.0, 200.0) for index in range(5)]

    def sheet(parts):
        widths = "+".join(str(item["cut_width"]) for item in parts)
        return {
            "lanes": [{
                "lane_width": 1300.0,
                "parts": parts,
                "pattern_key": f"1300.0|{widths}",
                "color": "WhiteBirch",
            }],
            "remaining_x": 1128.4,
            "layout_orientation": "landscape_long_axis",
            "t0_sheet_stack": 1,
        }

    original = [sheet(lane_a_parts), sheet(lane_b_parts)]
    balanced = rebalance_vertical_sheets_for_stacks(original, trim_loss=5)
    stacked = stack_identical_vertical_sheets(balanced, max_stack=4)

    assert len(balanced) == 2
    assert len(stacked) == 1
    assert stacked[0]["t0_sheet_stack"] == 2
    assert [item["cut_width"] for item in balanced[0]["lanes"][0]["parts"]] == [490.0, 200.0, 200.0, 200.0]
    assert [item["cut_width"] for item in balanced[1]["lanes"][0]["parts"]] == [490.0, 200.0, 200.0, 200.0]
    assert sorted(
        item["part_id"]
        for balanced_sheet in balanced
        for lane in balanced_sheet["lanes"]
        for item in lane["parts"]
    ) == sorted(item["part_id"] for item in lane_a_parts + lane_b_parts)


def test_identical_landscape_sheets_stack_in_passes_of_four():
    one_lane, _ = build_vertical_lanes([part("A", 1300.0, 569.6)], "WhiteBirch", trim_loss=0)
    sheets = pack_vertical_t0_lanes(one_lane * 5, trim_loss=0)
    stacked = stack_identical_vertical_sheets(sheets, max_stack=4)

    assert [sheet["t0_sheet_stack"] for sheet in stacked] == [4, 1]
    assert all(sheet["layout_orientation"] == "landscape_long_axis" for sheet in stacked)


def test_vertical_lane_uses_untrimmed_long_edge_when_required():
    lanes, oversized = build_vertical_lanes(
        [part("EDGE", 2435.0, 100.0)],
        "WhiteBirch",
        trim_loss=5,
    )

    assert oversized == []
    assert len(lanes) == 1
    assert lanes[0]["no_rip_trim"] is True


def test_near_full_length_lanes_share_one_t0_and_keep_end_trim_dimensions():
    # Regression for the two sparse sheets in the reported layout.  Both
    # lengths need the untrimmed long edge, but their narrow strips fit beside
    # each other across one 1219.2 mm raw sheet.
    parts = [
        part("B111-1", 2438.4, 111.0),
        part("B111-2", 2438.4, 111.0),
        part("B74-1", 2436.4, 74.2),
        part("B74-2", 2436.4, 74.2),
    ]

    lanes, oversized = build_vertical_lanes(parts, "WhiteBirch", trim_loss=5)
    sheets = pack_vertical_t0_lanes(lanes, trim_loss=5, no_rip_trim=True)

    assert oversized == []
    assert len(lanes) == 1
    assert len(sheets) == 1
    assert lanes[0]["lane_width"] == 2438.4
    assert lanes[0]["no_rip_trim"] is True
    assert [part["part_id"] for part in lanes[0]["parts"]] == [
        "B111-1", "B111-2", "B74-1", "B74-2",
    ]
    assert lanes[0]["long_edge_trim_parts"] == [
        {"part_id": "B74-1", "cut_length": 2436.4, "cut_width": 74.2},
        {"part_id": "B74-2", "cut_length": 2436.4, "cut_width": 74.2},
    ]


def test_dedicated_stretcher_phase_fills_one_sheet_before_opening_the_next():
    stretchers = [part(f"S{i}", 600.0, 100.6) for i in range(1, 60)]
    sheets, remaining = plan_sequential_stretcher_boards(
        stretchers, "WhiteBirch", trim_loss=5
    )

    assert len(sheets) == 2
    assert len(sheets[0]["strips"]) == 11
    assert len(sheets[1]["strips"]) == 4
    assert sheets[0]["stretcher_board"] is True
    assert all(sheet["stretcher_stack_ignored"] is True for sheet in sheets)
    assert sum(len(strip["parts"]) for sheet in sheets for strip in sheet["strips"]) == 59
    assert remaining == []


def test_vertical_result_groups_equal_stretcher_dimensions_into_one_cut_sequence(tmp_path, monkeypatch):
    import cutting.stack.vertical_rip as vertical_rip

    stretchers = [
        {**part(f"S{i}", 600.0, 100.6), "component": "Stretcher"}
        for i in range(1, 60)
    ]
    # This regular lane creates one normal T0 sheet with residual width.  None
    # of the stretchers may use it; the final four stretcher lanes must open a
    # second dedicated sheet instead.
    order_parts = [
        {**part("NORMAL", 1800.0, 569.6), "cab_id": "CAB-1"},
        *[{**item, "cab_id": "CAB-1"} for item in stretchers],
    ]
    monkeypatch.setattr(vertical_rip, "load_parts", lambda _path: (order_parts, []))
    monkeypatch.setattr(vertical_rip, "load_inventory", lambda _path: {
        ("WhiteBirch", 18.0): {"T0-1219.2x2438.4": {"Width": 1219.2, "Height": 2438.4, "qty": 5}}
    })

    result = vertical_rip.run_engine(
        str(tmp_path / "parts.xlsx"),
        output_path=str(tmp_path / "result.json"),
        cabinet_breakdown={
            "CAB-1": {
                "cab_type": "base",
                "count": len(order_parts),
                "parts": [
                    {
                        "part_id": item["part_id"],
                        "component": item["component"],
                        "Height": item["Height"],
                        "Width": item["Width"],
                    }
                    for item in order_parts
                ],
            }
        },
        force_t0_start=True,
    )

    stretcher_sheets = [
        sheet for sheet in result["t0_plan"]["t0_sheets"] if sheet.get("stretcher_board")
    ]
    unmatched = result["issues"]["unmatched_parts"]
    assert len(stretcher_sheets) == 2
    assert len(stretcher_sheets[0]["strips"]) == 11
    assert len(stretcher_sheets[1]["strips"]) == 4
    assert unmatched == []
    assert result["summary"].get("unplaced_stretcher_count", 0) == 0
    dedicated_ids = {sheet["sheet_id"] for sheet in stretcher_sheets}
    stretcher_boards = [
        board
        for board in result["boards"]
        if any(item["component"] == "Stretcher" for item in board["parts"])
    ]
    assert sum(len(board["parts"]) for board in stretcher_boards) == len(stretchers)
    assert all(board["t0_sheet_id"] in dedicated_ids for board in stretcher_boards)
    # These are side-by-side synchronized lanes, not physically piled sheets:
    # all eleven equal lanes on the first T0 share one fence sequence.
    first_sheet_boards = [
        board for board in stretcher_boards
        if board["t0_sheet_id"] == stretcher_sheets[0]["sheet_id"]
    ]
    assert len(first_sheet_boards) == 11
    assert len({board["stack_group_id"] for board in first_sheet_boards}) == 1
    assert all(board["stack_layers"] == 1 for board in first_sheet_boards)
    assert all(board["stack_gang"] == 11 for board in first_sheet_boards)
    assert result["summary"]["production_flow"][-1] == (
        "group_equal_stretcher_dimensions_into_one_cut_sequence"
    )
    assert result["issues"].get("integrity", []) == []


def test_vertical_result_keeps_the_standard_sheet_and_board_contract(tmp_path, monkeypatch):
    import cutting.stack.vertical_rip as vertical_rip

    monkeypatch.setattr(vertical_rip, "load_parts", lambda _path: ([part("A", 722.0, 569.6)], []))
    monkeypatch.setattr(vertical_rip, "load_inventory", lambda _path: {
        ("WhiteBirch", 18.0): {"T0-1219.2x2438.4": {"Width": 1219.2, "Height": 2438.4, "qty": 5}}
    })

    result = vertical_rip.run_engine(
        str(tmp_path / "parts.xlsx"),
        output_path=str(tmp_path / "result.json"),
        force_t0_start=True,
    )

    assert result["cut_algorithm"] == "vertical_rip_stack"
    assert result["summary"]["cut_algorithm"] == "vertical_rip_stack"
    assert result["engine_fingerprint"] == "vertical-rip-stack/v7"
    assert result["summary"]["engine_fingerprint"] == "vertical-rip-stack/v7"
    assert result["t0_plan"]["t0_sheets"][0]["layout_orientation"] == "landscape_long_axis"
    assert result["boards"][0]["layout_orientation"] == "landscape_long_axis"
    assert all(
        sheet.get("layout_orientation") in {"landscape_long_axis", "portrait_width_axis"}
        for sheet in result["t0_plan"]["t0_sheets"]
    )
    assert result["t0_plan"]["t0_sheets"][0]["strips"][0]["board_type"] == "T0-1219.2x2438.4"
    assert result["t0_plan"]["t0_sheets"][0]["strips"][0]["strip_label"] == "T0-1219.2x2438.4"
    assert {
        "board_id", "board", "board_type", "board_size", "strip_width", "parts",
        "trim_loss", "saw_kerf", "usable_length", "waste", "parts_total_area",
        "board_area", "source", "t0_sheet_id", "t0_strip_position", "stack_group_id",
        "stack_size", "stack_layers", "stack_gang", "stack_layer", "layout_orientation",
    } <= result["boards"][0].keys()
    assert all(int(board.get("stack_layers") or board.get("stack_size", 1)) <= 4 for board in result["boards"])
    assert all(int(sheet.get("t0_sheet_stack", 1)) <= 4 for sheet in result["t0_plan"]["t0_sheets"])
    assert {
        "sheet_id", "color", "t0_size", "layout_orientation", "x_axis_mm", "y_axis_mm",
        "t0_sheet_stack", "trim_loss", "lanes", "strips", "remaining_width",
        "waste_width", "recovered_strips",
    } <= result["t0_plan"]["t0_sheets"][0].keys()
