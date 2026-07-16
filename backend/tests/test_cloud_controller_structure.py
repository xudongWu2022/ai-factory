import pandas as pd

from backend import cabinet_calculator as calculator
from backend.core import cloud_controller


def test_calculator_receives_v1_structure(tmp_path, monkeypatch):
    order_path = tmp_path / "order.xlsx"
    pd.DataFrame([{
        "Cabinet No.": 1, "ABC Item": "RFW3921", "W": 39, "H": 21,
        "D": 24, "Qty": 1, "Type": "wall",
        "Adjustable Shelf Qty": 0, "Fixed Shelf Qty": 0,
    }]).to_excel(order_path, index=False)
    monkeypatch.setattr(calculator, "load_box_colors", lambda: {"whitebirch": "WhiteBirch"})
    parts, _breakdown, _skipped = calculator.process_order(
        str(order_path), include_skipped_items=True, structure="v1"
    )
    side = parts.loc[parts["component"] == "Side Panel"].iloc[0]
    assert side["Width"] == 591.6


def test_missing_structure_column_is_only_fallback_trigger():
    assert cloud_controller._is_missing_order_settings_column(Exception("cabinet_structure missing"))
    assert not cloud_controller._is_missing_order_settings_column(Exception("permission denied"))

