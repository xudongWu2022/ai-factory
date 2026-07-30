import importlib.util
import types

import pandas as pd

from backend.core import cloud_controller


def test_process_order_dispatches_vertical_rip_and_persists_settings(tmp_path, monkeypatch):
    order_path = tmp_path / "order.xlsx"
    pd.DataFrame([{"Type": "wall"}]).to_excel(order_path, index=False)
    seen = {}

    def calculator_process(path, output, *, include_skipped_items=False, structure="v2", toe_kick_height_mm=100.6):
        return pd.DataFrame([{"component": "Side Panel", "Height": 1, "Width": 1}]), {}, []

    class Loader:
        def exec_module(self, module):
            module.process_order = calculator_process
            module.normalize_cabinet_structure = lambda value: "v1" if value == "v1" else "v2"
            module.normalize_toe_kick_height = lambda value: float(value or 100.6)

    monkeypatch.setattr(importlib.util, "spec_from_file_location", lambda *a, **k: types.SimpleNamespace(loader=Loader()))
    monkeypatch.setattr(importlib.util, "module_from_spec", lambda spec: types.SimpleNamespace())
    monkeypatch.setattr(cloud_controller, "download_order_file", lambda order: str(order_path))
    monkeypatch.setattr(cloud_controller, "claim_order", lambda order: True)

    class Query:
        def __init__(self, table):
            self.table_name, self.payload = table, None

        def update(self, payload):
            self.payload = payload
            return self

        def insert(self, payload):
            self.payload = payload
            return self

        def delete(self):
            return self

        def eq(self, *args):
            return self

        def execute(self):
            if self.table_name == "orders" and self.payload and self.payload.get("status") == "completed":
                seen["persisted"] = self.payload
            return types.SimpleNamespace(data=[{"id": "o1"}])

    class Supabase:
        def table(self, name):
            return Query(name)

    monkeypatch.setattr(cloud_controller, "supabase", Supabase())

    import cutting.stack.vertical_rip as vertical_rip

    def run_vertical_rip(**kwargs):
        seen["force_t0_start"] = kwargs["force_t0_start"]
        seen["trim_loss_mm"] = kwargs["trim_loss_mm"]
        return {
            "boards": [],
            "engine_fingerprint": "vertical-rip-stack/v6",
            "t0_plan": {"t0_sheets": []},
            "summary": {
                "boards_used": 0,
                "overall_utilization": 0.0,
                "total_parts_placed": 0,
                "total_waste": 0,
                    "engine_fingerprint": "vertical-rip-stack/v6",
            },
        }

    monkeypatch.setattr(vertical_rip, "run_engine", run_vertical_rip)

    cloud_controller.process_order({
        "id": "o1",
        "job_id": "j1",
        "status": "processing",
        "cut_algorithm": "vertical_rip_stack",
        "cut_mode": "inventory_first",
        "trim_loss_mm": 5,
    })

    assert seen["force_t0_start"] is False
    assert seen["trim_loss_mm"] == 5
    assert seen["persisted"]["cut_algorithm"] == "vertical_rip_stack"
    assert seen["persisted"]["trim_loss_mm"] == 5


def test_claim_order_exclusively_claims_ready_vertical_rip_queue(monkeypatch):
    seen = {}

    class Query:
        def __init__(self):
            self.payload = None
            self.filters = []

        def update(self, payload):
            self.payload = payload
            return self

        def eq(self, *args):
            self.filters.append(("eq", *args))
            return self

        def contains(self, *args):
            self.filters.append(("contains", *args))
            return self

        def execute(self):
            seen["payload"] = self.payload
            seen["filters"] = self.filters
            return types.SimpleNamespace(data=[{"id": "o1"}])

    class Supabase:
        def table(self, name):
            assert name == "orders"
            return Query()

    monkeypatch.setattr(cloud_controller, "supabase", Supabase())
    order = {
        "id": "o1",
        "job_id": "vertical-order",
        "status": "processing",
        "cut_result_json": {
            "upload_settings": {"cut_algorithm": "vertical_rip_stack"},
            "worker_protocol": "vertical-rip-v1-ready",
        },
    }

    assert cloud_controller.claim_order(order) is True
    assert seen["payload"]["cut_result_json"]["worker_protocol"] == "vertical-rip-v1-claimed"
    assert (
        "contains",
        "cut_result_json",
        {"worker_protocol": "vertical-rip-v1-ready"},
    ) in seen["filters"]
