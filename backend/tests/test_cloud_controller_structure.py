import pandas as pd
import types
import importlib.util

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
    assert cloud_controller._is_missing_order_settings_column(
        Exception("PGRST204: Could not find the 'cabinet_structure' column of 'orders' in the schema cache")
    )
    assert not cloud_controller._is_missing_order_settings_column(Exception("permission denied"))


def test_constraint_error_mentioning_structure_is_not_schema_fallback():
    error = Exception("new row violates check constraint orders_cabinet_structure_check: cabinet_structure must be v1 or v2")
    assert not cloud_controller._is_missing_order_settings_column(error)


def test_process_order_prefers_upload_settings_over_column_defaults(tmp_path, monkeypatch):
    """Fallback JSON settings are user choices; DB column defaults must not override them."""
    order_path = tmp_path / "order.xlsx"
    pd.DataFrame([{"Type": "wall"}]).to_excel(order_path, index=False)
    seen = {}

    def calculator_process(path, output, *, include_skipped_items=False, structure="v2", toe_kick_height_mm=101.6):
        seen["structure"] = structure
        seen["toe_kick_height_mm"] = toe_kick_height_mm
        return pd.DataFrame([{"component": "Side Panel", "Height": 1, "Width": 1}]), {}, []

    class Loader:
        def exec_module(self, module):
            module.process_order = calculator_process
            module.normalize_cabinet_structure = lambda value: "v1" if value == "v1" else "v2"
            module.normalize_toe_kick_height = lambda value: float(value)

    monkeypatch.setattr(importlib.util, "spec_from_file_location", lambda *a, **k: types.SimpleNamespace(loader=Loader()))
    monkeypatch.setattr(cloud_controller, "download_order_file", lambda order: str(order_path))
    monkeypatch.setattr(cloud_controller, "claim_order", lambda order: True)

    class Query:
        def __init__(self, table): self.table_name, self.payload = table, None
        def update(self, payload): self.payload = payload; return self
        def insert(self, payload): self.payload = payload; return self
        def delete(self): return self
        def eq(self, *args): return self
        def execute(self):
            if self.table_name == "orders" and self.payload and self.payload.get("status") == "completed":
                seen["persisted"] = self.payload
            return types.SimpleNamespace(data=[{"id": "o1"}])

    class Supabase:
        def table(self, name): return Query(name)

    monkeypatch.setattr(cloud_controller, "supabase", Supabase())
    import cutting.efficient as efficient
    import cutting.stack as stack

    def run_efficient(**kwargs):
        seen["engine"] = "efficient"
        seen["force_t0_start"] = kwargs["force_t0_start"]
        return {
            "boards": [],
            "summary": {"boards_used": 0, "overall_utilization": 0.0, "total_parts_placed": 0, "total_waste": 0},
        }

    monkeypatch.setattr(efficient, "run_engine", run_efficient)
    monkeypatch.setattr(stack, "run_engine", lambda **kwargs: (_ for _ in ()).throw(AssertionError("stack engine should not run")))

    cloud_controller.process_order({
        "id": "o1",
        "job_id": "j1",
        "status": "processing",
        "cut_algorithm": "stack_efficiency",
        "cut_mode": "t0_start",
        "cabinet_structure": "v2",
        "toe_kick_height_mm": 101.6,
        "trim_loss_mm": 5,
        "cut_result_json": {
            "upload_settings": {
                "cut_algorithm": "efficient",
                "cut_mode": "inventory_first",
                "cabinet_structure": "v1",
                "toe_kick_height_mm": 88.9,
                "trim_loss_mm": 2,
            }
        },
    })

    assert seen["engine"] == "efficient"
    assert seen["force_t0_start"] is False
    assert seen["structure"] == "v1"
    assert seen["toe_kick_height_mm"] == 88.9
    assert seen["persisted"]["cut_algorithm"] == "efficient"
    assert seen["persisted"]["cut_mode"] == "inventory_first"


def test_process_order_passes_v1_to_calculator_and_persists_it(tmp_path, monkeypatch):
    """The controller resolves the order setting and forwards it to the calculator."""
    order_path = tmp_path / "order.xlsx"
    pd.DataFrame([{"Type": "wall"}]).to_excel(order_path, index=False)
    seen = {}

    def calculator_process(path, output, *, include_skipped_items=False, structure="v2"):
        seen["structure"] = structure
        return pd.DataFrame([{"component": "Side Panel", "Height": 1, "Width": 1}]), {}, []

    class Loader:
        def exec_module(self, module):
            module.process_order = calculator_process
            module.normalize_cabinet_structure = lambda value: "v1" if value == "v1" else "v2"

    monkeypatch.setattr(importlib.util, "spec_from_file_location", lambda *a, **k: types.SimpleNamespace(loader=Loader()))
    monkeypatch.setattr(cloud_controller, "download_order_file", lambda order: str(order_path))
    monkeypatch.setattr(cloud_controller, "claim_order", lambda order: True)

    class Query:
        def __init__(self, table): self.table_name, self.payload = table, None
        def update(self, payload): self.payload = payload; return self
        def insert(self, payload): self.payload = payload; return self
        def delete(self): return self
        def eq(self, *args): return self
        def execute(self):
            if self.table_name == "orders" and self.payload and "cabinet_structure" in self.payload:
                seen["persisted"] = self.payload["cabinet_structure"]
            return types.SimpleNamespace(data=[{"id": "o1"}])

    class Supabase:
        def table(self, name): return Query(name)

    monkeypatch.setattr(cloud_controller, "supabase", Supabase())
    import cutting.efficient as efficient
    monkeypatch.setattr(efficient, "run_engine", lambda **kwargs: {
        "boards": [],
        "summary": {"boards_used": 0, "overall_utilization": 0.0, "total_parts_placed": 0, "total_waste": 0},
    })

    cloud_controller.process_order({"id": "o1", "job_id": "j1", "status": "processing", "cabinet_structure": "v1"})
    assert seen["structure"] == "v1"
    assert seen["persisted"] == "v1"


def test_process_order_missing_or_invalid_structure_defaults_to_v2(tmp_path, monkeypatch):
    """Legacy orders and invalid values retain the v2 default during processing."""
    order_path = tmp_path / "order.xlsx"
    pd.DataFrame([{"Type": "wall"}]).to_excel(order_path, index=False)
    seen = []

    def calculator_process(path, output, *, include_skipped_items=False, structure="v2"):
        seen.append(structure)
        return pd.DataFrame([{"component": "Side Panel", "Height": 1, "Width": 1}]), {}, []

    class Loader:
        def exec_module(self, module):
            module.process_order = calculator_process
            module.normalize_cabinet_structure = lambda value: "v1" if str(value or "").strip() == "v1" else "v2"
    monkeypatch.setattr(importlib.util, "spec_from_file_location", lambda *a, **k: types.SimpleNamespace(loader=Loader()))
    monkeypatch.setattr(cloud_controller, "download_order_file", lambda order: str(order_path))
    monkeypatch.setattr(cloud_controller, "claim_order", lambda order: True)

    class Query:
        def __init__(self, table): self.table_name, self.payload = table, None
        def update(self, payload): self.payload = payload; return self
        def insert(self, payload): self.payload = payload; return self
        def delete(self): return self
        def eq(self, *args): return self
        def execute(self): return types.SimpleNamespace(data=[{"id": "o1"}])
    class Supabase:
        def table(self, name): return Query(name)
    monkeypatch.setattr(cloud_controller, "supabase", Supabase())
    import cutting.efficient as efficient
    monkeypatch.setattr(efficient, "run_engine", lambda **kwargs: {"boards": [], "summary": {"boards_used": 0, "overall_utilization": 0.0, "total_parts_placed": 0, "total_waste": 0}})

    cloud_controller.process_order({"id": "o1", "job_id": "j1", "status": "processing"})
    cloud_controller.process_order({"id": "o1", "job_id": "j2", "status": "processing", "cabinet_structure": "bogus"})
    assert seen == ["v2", "v2"]
