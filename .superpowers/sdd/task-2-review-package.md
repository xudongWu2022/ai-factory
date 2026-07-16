 .superpowers/sdd/task-2-report.md                |  41 ++++++++
 backend/cabinet_calculator.py                    |   9 +-
 backend/config/schema.sql                        |  15 +++
 backend/core/cloud_controller.py                 |  50 ++++++++--
 backend/tests/test_cloud_controller_structure.py | 114 +++++++++++++++++++++++
 5 files changed, 220 insertions(+), 9 deletions(-)
diff --git a/.superpowers/sdd/task-2-report.md b/.superpowers/sdd/task-2-report.md
new file mode 100644
index 0000000..cbf7880
--- /dev/null
+++ b/.superpowers/sdd/task-2-report.md
@@ -0,0 +1,41 @@
+# Task 2 Report: Persist cabinet structure on orders
+
+## Implemented
+
+- Added `orders.cabinet_structure` with `v1`/`v2` validation and a `v2` default, including upgrade-safe ALTER statements for existing deployments.
+- Extended `cabinet_calculator.process_order` to accept and normalize the structure and pass it to every cabinet panel calculation.
+- Updated `cloud_controller.process_order` to resolve the order setting (order column first, upload settings second, default `v2`), pass it to the calculator, and include it in result metadata and `upload_settings`.
+- Added legacy Supabase fallback handling so `cabinet_structure` is removed from the update payload only when the REST schema reports missing order settings columns.
+- Added focused tests covering v1 calculator propagation and missing-column fallback detection.
+
+## Verification
+
+- `python3 -m compileall backend scripts/setup_schema.py` — passed.
+- `PYTHONPATH=backend python3` manual Excel calculation — passed; v1 RFW3921 side width was 591.6mm and back width 990.6mm.
+- `pytest` / `python3 -m pytest` — unavailable because pytest is not installed in the environment.
+
+## Commit
+
+`04b08dc feat: persist cabinet structure on orders`
+
+## Concerns
+
+- `scripts/setup_schema.py` only points operators to the SQL file; no separate migration list was present, so no script change was required.
+
+## Review Fix
+
+- Tightened `_is_missing_order_settings_column` to require explicit PostgREST/undefined-column signals (`PGRST204`, `column-not-found`, schema-cache absence wording, or narrow `column ... does not exist/not found` wording). A constraint or value error that merely mentions `cabinet_structure` is no longer treated as a missing schema column.
+- Added a regression test covering a `cabinet_structure` check-constraint error and confirming no fallback is triggered.
+
+## Review-Fix Verification
+
+- `python3 -m compileall backend/core/cloud_controller.py backend/tests/test_cloud_controller_structure.py` — passed.
+- Manual detector assertions for PGRST204, undefined-column, constraint, and value-error messages — passed.
+- `pytest` remains unavailable because pytest is not installed in the environment.
+
+## Re-review Test Gap
+
+- Added controller-level mocked pipeline tests proving an order-level `v1` value is passed as `structure="v1"` to `cabinet_calculator.process_order` and persisted in the final update payload.
+- Added coverage for both missing and invalid order structure values resolving to `v2` before calculator invocation.
+- `python3 -m compileall backend/tests/test_cloud_controller_structure.py backend/core/cloud_controller.py` — passed.
+- `python3 -m pytest backend/tests/test_cloud_controller_structure.py -q` — unavailable because pytest is not installed in the environment.
diff --git a/backend/cabinet_calculator.py b/backend/cabinet_calculator.py
index 2215129..456c287 100644
--- a/backend/cabinet_calculator.py
+++ b/backend/cabinet_calculator.py
@@ -431,7 +431,12 @@ def calculate_panels(
     return parts
 
 
-def process_order(order_path: str, output_path: str = None, include_skipped_items: bool = False):
+def process_order(
+    order_path: str,
+    output_path: str = None,
+    include_skipped_items: bool = False,
+    structure: CabinetStructure = "v2",
+):
     """
     Read an order Excel, calculate all panels for every cabinet,
     and output a flat parts list.
@@ -447,6 +452,7 @@ def process_order(order_path: str, output_path: str = None, include_skipped_item
         (DataFrame, cabinet_breakdown dict, skipped_items list).
         cabinet_breakdown maps cab_id -> {cab_type, count, parts:[{part_id,component,Height,Width}]}
     """
+    structure = normalize_cabinet_structure(structure)
     df = pd.read_excel(order_path)
 
     # Normalize column names (strip whitespace and newlines)
@@ -614,6 +620,7 @@ def process_order(order_path: str, output_path: str = None, include_skipped_item
                 fixed_shelf=fixed_shelf,
                 cab_id=inst_cab_id,
                 color=color_key,
+                structure=structure,
             )
             all_parts.extend(panels)
 
diff --git a/backend/config/schema.sql b/backend/config/schema.sql
index 306369c..3cce453 100644
--- a/backend/config/schema.sql
+++ b/backend/config/schema.sql
@@ -82,6 +82,7 @@ CREATE TABLE IF NOT EXISTS orders (
   status text DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'completed', 'cut_done', 'failed')),
   cut_mode text NOT NULL DEFAULT 'inventory_first' CHECK (cut_mode IN ('inventory_first', 't0_start')),
   cut_algorithm text NOT NULL DEFAULT 'stack_efficiency' CHECK (cut_algorithm IN ('efficient', 'stack_efficiency')),
+  cabinet_structure text NOT NULL DEFAULT 'v2' CHECK (cabinet_structure IN ('v1', 'v2')),
   trim_loss_mm float DEFAULT 2,
   cabinets_summary text,
   utilization float,
@@ -100,12 +101,16 @@ CREATE TABLE IF NOT EXISTS orders (
 -- efficient-algorithm runs, while defaulting new rows to stack efficiency.
 ALTER TABLE orders ADD COLUMN IF NOT EXISTS cut_algorithm text;
 ALTER TABLE orders ADD COLUMN IF NOT EXISTS trim_loss_mm float;
+ALTER TABLE orders ADD COLUMN IF NOT EXISTS cabinet_structure text;
 UPDATE orders SET cut_algorithm = 'efficient' WHERE cut_algorithm IS NULL;
 UPDATE orders SET trim_loss_mm = 5 WHERE trim_loss_mm IS NULL AND cut_algorithm = 'efficient';
 UPDATE orders SET trim_loss_mm = 2 WHERE trim_loss_mm IS NULL;
 ALTER TABLE orders ALTER COLUMN cut_algorithm SET DEFAULT 'stack_efficiency';
 ALTER TABLE orders ALTER COLUMN cut_algorithm SET NOT NULL;
 ALTER TABLE orders ALTER COLUMN trim_loss_mm SET DEFAULT 2;
+UPDATE orders SET cabinet_structure = 'v2' WHERE cabinet_structure IS NULL;
+ALTER TABLE orders ALTER COLUMN cabinet_structure SET DEFAULT 'v2';
+ALTER TABLE orders ALTER COLUMN cabinet_structure SET NOT NULL;
 DO $$
 BEGIN
   IF NOT EXISTS (
@@ -116,6 +121,16 @@ BEGIN
       CHECK (cut_algorithm IN ('efficient', 'stack_efficiency'));
   END IF;
 END $$;
+DO $$
+BEGIN
+  IF NOT EXISTS (
+    SELECT 1 FROM pg_constraint WHERE conname = 'orders_cabinet_structure_check'
+  ) THEN
+    ALTER TABLE orders
+      ADD CONSTRAINT orders_cabinet_structure_check
+      CHECK (cabinet_structure IN ('v1', 'v2'));
+  END IF;
+END $$;
 
 -- 3. BOM History table
 CREATE TABLE IF NOT EXISTS bom_history (
diff --git a/backend/core/cloud_controller.py b/backend/core/cloud_controller.py
index ba60de9..3884ad4 100644
--- a/backend/core/cloud_controller.py
+++ b/backend/core/cloud_controller.py
@@ -12,6 +12,7 @@ Usage:
 import os
 import sys
 import json
+import re
 import time
 import inspect
 import traceback
@@ -115,13 +116,30 @@ def _upload_settings(order: dict) -> dict:
 
 
 def _is_missing_order_settings_column(exc: Exception) -> bool:
-    text = str(exc)
-    return (
-        "cut_algorithm" in text
-        or "trim_loss_mm" in text
-        or "PGRST204" in text
-        or "schema cache" in text
-    )
+    """Return True only for an error indicating an absent REST column.
+
+    Supabase/PostgREST value and constraint errors can mention a column name
+    (notably ``cabinet_structure``) without indicating that the schema is
+    stale.  Those errors must be propagated instead of silently dropping
+    settings from the update payload.
+    """
+    text = str(exc).lower()
+
+    # PostgREST's canonical response for a column absent from the schema
+    # cache, plus the common PostgreSQL/REST equivalent token.
+    if "pgrst204" in text or "column-not-found" in text:
+        return True
+
+    # Typical PostgREST wording: "could not find the 'foo' column ... in the
+    # schema cache".  Require both the cache context and explicit absence
+    # wording; a constraint/value error mentioning the column is not enough.
+    if "schema cache" in text and "column" in text:
+        return any(phrase in text for phrase in ("could not find", "not found", "does not exist"))
+
+    # PostgreSQL undefined-column wording when the schema-cache context is
+    # omitted.  Keep this deliberately narrow to avoid matching arbitrary
+    # messages containing a settings column name.
+    return bool(re.search(r"\bcolumn\b[^\n]*(?:does not exist|not found)", text))
 
 
 def _progress_payload(order: dict, pct: int, msg: str) -> dict:
@@ -228,10 +246,20 @@ def process_order(order: dict):
         spec.loader.exec_module(cab_mod)
         calc_order = cab_mod.process_order
 
+        # Structure is an order-level setting, with legacy v2 as the default.
+        # Keep normalization in the calculator module so all callers share the
+        # same accepted values and fallback behavior.
+        upload_settings = _upload_settings(order)
+        raw_structure = order.get("cabinet_structure") or upload_settings.get("cabinet_structure")
+        normalize_structure = getattr(cab_mod, "normalize_cabinet_structure", lambda value: "v1" if str(value or "").strip() == "v1" else "v2")
+        cabinet_structure = normalize_structure(raw_structure)
+
         parts_path = os.path.join(tempfile.gettempdir(), f"{job_id}_parts.xlsx")
         calc_kwargs = {}
         if "include_skipped_items" in inspect.signature(calc_order).parameters:
             calc_kwargs["include_skipped_items"] = True
+        if "structure" in inspect.signature(calc_order).parameters:
+            calc_kwargs["structure"] = cabinet_structure
 
         calc_result = calc_order(order_path, parts_path, **calc_kwargs)
         if len(calc_result) == 3:
@@ -285,7 +313,8 @@ def process_order(order: dict):
         print(f"\n  Step 2: Cutting Engine")
 
         cut_result_path = os.path.join(tempfile.gettempdir(), f"{job_id}_cut_result.json")
-        upload_settings = _upload_settings(order)
+        upload_settings = dict(_upload_settings(order))
+        upload_settings["cabinet_structure"] = cabinet_structure
         cut_mode = order.get("cut_mode") or upload_settings.get("cut_mode") or "inventory_first"
         force_t0_start = cut_mode == "t0_start" or bool(order.get("force_t0_start"))
         cut_algorithm = order.get("cut_algorithm") or upload_settings.get("cut_algorithm") or "efficient"
@@ -312,7 +341,10 @@ def process_order(order: dict):
                 force_t0_start=force_t0_start,
             )
         result["cut_algorithm"] = cut_algorithm
+        result["cabinet_structure"] = cabinet_structure
+        result["upload_settings"] = upload_settings
         result.setdefault("summary", {})["cut_algorithm"] = cut_algorithm
+        result["summary"]["cabinet_structure"] = cabinet_structure
         if cut_algorithm == "stack_efficiency":
             result["summary"]["config_trim_loss_mm"] = trim_loss_mm
 
@@ -368,6 +400,7 @@ def process_order(order: dict):
             "cut_result_json": result,
             "cut_mode": "t0_start" if force_t0_start else "inventory_first",
             "cut_algorithm": cut_algorithm,
+            "cabinet_structure": cabinet_structure,
             "trim_loss_mm": trim_loss_mm if cut_algorithm == "stack_efficiency" else order.get("trim_loss_mm"),
             "completed_at": datetime.now().isoformat(),
         }
@@ -378,6 +411,7 @@ def process_order(order: dict):
                 raise
             fallback_payload = dict(update_payload)
             fallback_payload.pop("cut_algorithm", None)
+            fallback_payload.pop("cabinet_structure", None)
             fallback_payload.pop("trim_loss_mm", None)
             print("  ⚠️  Supabase REST schema missing order setting columns; writing settings inside cut_result_json only")
             supabase.table("orders").update(fallback_payload).eq("id", order["id"]).execute()
diff --git a/backend/tests/test_cloud_controller_structure.py b/backend/tests/test_cloud_controller_structure.py
new file mode 100644
index 0000000..948c573
--- /dev/null
+++ b/backend/tests/test_cloud_controller_structure.py
@@ -0,0 +1,114 @@
+import pandas as pd
+import types
+import importlib.util
+
+from backend import cabinet_calculator as calculator
+from backend.core import cloud_controller
+
+
+def test_calculator_receives_v1_structure(tmp_path, monkeypatch):
+    order_path = tmp_path / "order.xlsx"
+    pd.DataFrame([{
+        "Cabinet No.": 1, "ABC Item": "RFW3921", "W": 39, "H": 21,
+        "D": 24, "Qty": 1, "Type": "wall",
+        "Adjustable Shelf Qty": 0, "Fixed Shelf Qty": 0,
+    }]).to_excel(order_path, index=False)
+    monkeypatch.setattr(calculator, "load_box_colors", lambda: {"whitebirch": "WhiteBirch"})
+    parts, _breakdown, _skipped = calculator.process_order(
+        str(order_path), include_skipped_items=True, structure="v1"
+    )
+    side = parts.loc[parts["component"] == "Side Panel"].iloc[0]
+    assert side["Width"] == 591.6
+
+
+def test_missing_structure_column_is_only_fallback_trigger():
+    assert cloud_controller._is_missing_order_settings_column(
+        Exception("PGRST204: Could not find the 'cabinet_structure' column of 'orders' in the schema cache")
+    )
+    assert not cloud_controller._is_missing_order_settings_column(Exception("permission denied"))
+
+
+def test_constraint_error_mentioning_structure_is_not_schema_fallback():
+    error = Exception("new row violates check constraint orders_cabinet_structure_check: cabinet_structure must be v1 or v2")
+    assert not cloud_controller._is_missing_order_settings_column(error)
+
+
+def test_process_order_passes_v1_to_calculator_and_persists_it(tmp_path, monkeypatch):
+    """The controller resolves the order setting and forwards it to the calculator."""
+    order_path = tmp_path / "order.xlsx"
+    pd.DataFrame([{"Type": "wall"}]).to_excel(order_path, index=False)
+    seen = {}
+
+    def calculator_process(path, output, *, include_skipped_items=False, structure="v2"):
+        seen["structure"] = structure
+        return pd.DataFrame([{"component": "Side Panel", "Height": 1, "Width": 1}]), {}, []
+
+    class Loader:
+        def exec_module(self, module):
+            module.process_order = calculator_process
+            module.normalize_cabinet_structure = lambda value: "v1" if value == "v1" else "v2"
+
+    monkeypatch.setattr(importlib.util, "spec_from_file_location", lambda *a, **k: types.SimpleNamespace(loader=Loader()))
+    monkeypatch.setattr(cloud_controller, "download_order_file", lambda order: str(order_path))
+    monkeypatch.setattr(cloud_controller, "claim_order", lambda order: True)
+
+    class Query:
+        def __init__(self, table): self.table_name, self.payload = table, None
+        def update(self, payload): self.payload = payload; return self
+        def insert(self, payload): self.payload = payload; return self
+        def delete(self): return self
+        def eq(self, *args): return self
+        def execute(self):
+            if self.table_name == "orders" and self.payload and "cabinet_structure" in self.payload:
+                seen["persisted"] = self.payload["cabinet_structure"]
+            return types.SimpleNamespace(data=[{"id": "o1"}])
+
+    class Supabase:
+        def table(self, name): return Query(name)
+
+    monkeypatch.setattr(cloud_controller, "supabase", Supabase())
+    import cutting.efficient as efficient
+    monkeypatch.setattr(efficient, "run_engine", lambda **kwargs: {
+        "boards": [],
+        "summary": {"boards_used": 0, "overall_utilization": 0.0, "total_parts_placed": 0, "total_waste": 0},
+    })
+
+    cloud_controller.process_order({"id": "o1", "job_id": "j1", "status": "processing", "cabinet_structure": "v1"})
+    assert seen["structure"] == "v1"
+    assert seen["persisted"] == "v1"
+
+
+def test_process_order_missing_or_invalid_structure_defaults_to_v2(tmp_path, monkeypatch):
+    """Legacy orders and invalid values retain the v2 default during processing."""
+    order_path = tmp_path / "order.xlsx"
+    pd.DataFrame([{"Type": "wall"}]).to_excel(order_path, index=False)
+    seen = []
+
+    def calculator_process(path, output, *, include_skipped_items=False, structure="v2"):
+        seen.append(structure)
+        return pd.DataFrame([{"component": "Side Panel", "Height": 1, "Width": 1}]), {}, []
+
+    class Loader:
+        def exec_module(self, module):
+            module.process_order = calculator_process
+            module.normalize_cabinet_structure = lambda value: "v1" if str(value or "").strip() == "v1" else "v2"
+    monkeypatch.setattr(importlib.util, "spec_from_file_location", lambda *a, **k: types.SimpleNamespace(loader=Loader()))
+    monkeypatch.setattr(cloud_controller, "download_order_file", lambda order: str(order_path))
+    monkeypatch.setattr(cloud_controller, "claim_order", lambda order: True)
+
+    class Query:
+        def __init__(self, table): self.table_name, self.payload = table, None
+        def update(self, payload): self.payload = payload; return self
+        def insert(self, payload): self.payload = payload; return self
+        def delete(self): return self
+        def eq(self, *args): return self
+        def execute(self): return types.SimpleNamespace(data=[{"id": "o1"}])
+    class Supabase:
+        def table(self, name): return Query(name)
+    monkeypatch.setattr(cloud_controller, "supabase", Supabase())
+    import cutting.efficient as efficient
+    monkeypatch.setattr(efficient, "run_engine", lambda **kwargs: {"boards": [], "summary": {"boards_used": 0, "overall_utilization": 0.0, "total_parts_placed": 0, "total_waste": 0}})
+
+    cloud_controller.process_order({"id": "o1", "job_id": "j1", "status": "processing"})
+    cloud_controller.process_order({"id": "o1", "job_id": "j2", "status": "processing", "cabinet_structure": "bogus"})
+    assert seen == ["v2", "v2"]
