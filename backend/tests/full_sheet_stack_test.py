"""Full Sheet Stack must remain the material-optimized Vertical Rip variant."""

from cutting.stack import full_sheet_stack
import cutting.stack.vertical_rip as vertical_rip
from backend.core import cloud_controller


def part(part_id: str, length: float, width: float) -> dict:
    return {
        "part_id": part_id,
        "component": "Adjustable Shelf",
        "cut_length": length,
        "cut_width": width,
        "Height": length,
        "Width": width,
        "color": "WhiteBirch",
        "grain_locked": True,
        "grain_direction": "LG",
    }


def inventory() -> dict:
    return {
        ("WhiteBirch", 18.0): {
            "T0-1219.2x2438.4": {
                "Width": 1219.2,
                "Height": 2438.4,
                "qty": 5,
            },
        },
    }


def test_full_sheet_stack_uses_vertical_rip_not_efficient():
    assert full_sheet_stack.run_vertical_rip_engine.__module__ == (
        "cutting.stack.vertical_rip"
    )


def test_full_sheet_stack_has_its_own_vertical_contract_fingerprint():
    result = {
        "engine_fingerprint": full_sheet_stack.ENGINE_FINGERPRINT,
        "summary": {"engine_fingerprint": full_sheet_stack.ENGINE_FINGERPRINT},
        "t0_plan": {"t0_sheets": []},
    }
    assert cloud_controller._vertical_rip_contract_errors(
        result,
        cloud_controller.FULL_SHEET_STACK_ENGINE_FINGERPRINT,
    ) == []


def test_t0_start_adopts_mixed_lane_only_when_it_saves_a_sheet(tmp_path, monkeypatch):
    order_parts = [
        part("LONG", 1800.0, 600.0),
        part("SHORT", 700.0, 600.0),
    ]
    monkeypatch.setattr(vertical_rip, "load_parts", lambda _path: (order_parts, []))
    monkeypatch.setattr(vertical_rip, "load_inventory", lambda _path: inventory())

    result = full_sheet_stack.run_engine(
        str(tmp_path / "parts.xlsx"),
        output_path=str(tmp_path / "result.json"),
        force_t0_start=True,
        trim_loss_mm=5,
    )

    optimization = result["summary"]["material_optimization"]
    assert result["cut_algorithm"] == "full_sheet_stack"
    assert result["summary"]["cut_algorithm"] == "full_sheet_stack"
    assert result["engine_fingerprint"] == full_sheet_stack.ENGINE_FINGERPRINT
    assert result["summary"]["t0_sheets_used"] == 1
    assert optimization["applied"] is True
    assert optimization["t0_sheets_saved"] == 1
    assert optimization["long_edge_trim_parts"] == 1
    assert optimization["by_material"][0]["policy"] == (
        "material_first_only_when_t0_saved"
    )

    lane = result["t0_plan"]["t0_sheets"][0]["lanes"][0]
    board = result["boards"][0]
    assert lane["mixed_length_lane"] is True
    assert lane["long_edge_trim_parts"] == [
        {"part_id": "SHORT", "cut_length": 700.0, "cut_width": 600.0},
    ]
    assert board["mixed_length_lane"] is True
    assert board["long_edge_trim_count"] == 1


def test_inventory_first_keeps_exact_t1_policy(tmp_path, monkeypatch):
    order_parts = [part("A", 722.0, 569.6)]
    monkeypatch.setattr(vertical_rip, "load_parts", lambda _path: (order_parts, []))
    monkeypatch.setattr(vertical_rip, "load_inventory", lambda _path: inventory())

    result = full_sheet_stack.run_engine(
        str(tmp_path / "parts.xlsx"),
        output_path=str(tmp_path / "result.json"),
        force_t0_start=False,
    )

    optimization = result["summary"]["material_optimization"]
    assert optimization["applied"] is False
    assert optimization["by_material"][0]["policy"] == "inventory_first_exact_t1"
    assert all(
        not lane.get("mixed_length_lane")
        for sheet in result["t0_plan"]["t0_sheets"]
        for lane in sheet["lanes"]
    )
