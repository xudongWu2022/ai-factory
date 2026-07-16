 .superpowers/sdd/final-fix-report.md               |  20 ++++
 .superpowers/sdd/task-2-report.md                  |  41 ++++++++
 .superpowers/sdd/task-3-report.md                  |  29 ++++++
 .superpowers/sdd/task-4-report.md                  |  25 +++++
 backend/cabinet_calculator.py                      |  28 ++++-
 backend/config/schema.sql                          |  15 +++
 backend/core/cloud_controller.py                   |  50 +++++++--
 backend/tests/test_cabinet_structure.py            |  65 ++++++++++++
 backend/tests/test_cloud_controller_structure.py   | 114 +++++++++++++++++++++
 .../plans/2026-07-16-cabinet-structure-v1-v2.md    |  88 ++++++++++++++++
 .../scripts/test-cabinet-structure-settings.mjs    |  60 +++++++++++
 frontend/src/app/orders/page.tsx                   |  17 +++
 .../orders/components/CutSettingsModal.tsx         |  34 +++++-
 .../src/features/orders/detail/OrderDetailPage.tsx |   7 ++
 .../src/features/orders/detail/components/types.ts |  16 +++
 frontend/src/lib/cabinet_structure_settings.d.mts  |  20 ++++
 frontend/src/lib/cabinet_structure_settings.mjs    |  42 ++++++++
 frontend/src/lib/i18n.tsx                          |  15 +++
 frontend/src/lib/order_actions.ts                  |  18 ++--
 19 files changed, 683 insertions(+), 21 deletions(-)
diff --git a/.superpowers/sdd/final-fix-report.md b/.superpowers/sdd/final-fix-report.md
new file mode 100644
index 0000000..6920c53
--- /dev/null
+++ b/.superpowers/sdd/final-fix-report.md
@@ -0,0 +1,20 @@
+# Final Fix Report: Narrow upload-settings fallback detection
+
+## Changes
+
+- Added a shared runtime-safe `isMissingOrderSettingsColumn` helper.
+- `submitOrder` now falls back only for explicit PostgREST/schema-cache or
+  narrow undefined-column errors (`PGRST204`, `column-not-found`, or matching
+  column absence wording).
+- Constraint and value errors that mention `cabinet_structure` or
+  `trim_loss_mm` are propagated instead of causing a second insert.
+- Added Node regression cases for a schema-cache missing-column error and
+  negative constraint/value errors.
+
+## Verification
+
+- `node frontend/scripts/test-cabinet-structure-settings.mjs` — passed.
+- `npm run build` — passed.
+- `npm run lint` — existing repository errors remain in unrelated files
+  (`colors/page.tsx`, `cut-stats/page.tsx`, `inventory/page.tsx`, `page.tsx`,
+  `CabinetViewer.tsx`, `Topbar.tsx`, and `material_options.ts`).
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
diff --git a/.superpowers/sdd/task-3-report.md b/.superpowers/sdd/task-3-report.md
new file mode 100644
index 0000000..9ba600b
--- /dev/null
+++ b/.superpowers/sdd/task-3-report.md
@@ -0,0 +1,29 @@
+# Task 3 report
+
+Status: complete
+
+Implemented the shared upload setting and serialization:
+
+- Added `CabinetStructure` (`v1`/`v2`) with normalization defaulting missing/invalid values to `v2`.
+- Added `cabinet_structure` to the Supabase order payload and legacy JSON fallback; the fallback now also recognizes a missing `cabinet_structure` column.
+- Added an accessible segmented v1/v2 selector and translated labels/descriptions in English, Chinese, and Spanish.
+- Added `frontend/scripts/test-cabinet-structure-settings.mjs` regression checks.
+
+Verification:
+
+- `node frontend/scripts/test-cabinet-structure-settings.mjs` — passed.
+- `npm run build` — passed.
+- `npm run lint` — existing repository errors remain in unrelated files (8 errors, 26 warnings); no new errors were reported for the changed files.
+
+Commit: `82ed5fe feat: add cabinet structure upload setting`
+
+Concerns: Existing callers that construct `UploadSettings` dynamically should include `cabinetStructure`; the shared modal normalizes legacy/missing initial values to v2.
+
+Review follow-up (on top of 82ed5fe):
+
+- Replaced the source-string regression check with runtime execution of the browser-safe `src/lib/cabinet_structure_settings.mjs` helper. The test now exercises missing/invalid normalization, v1 preservation, and complete payload serialization while retaining cut algorithm and trim values.
+- Wrapped the structure selector in an explicit `fieldset`/`legend` group for accessible labeling.
+- Clarified Spanish v1 copy to identify the outer back as `panel trasero`.
+- `node frontend/scripts/test-cabinet-structure-settings.mjs` — passed.
+- `npm run build` — passed.
+- Targeted ESLint for changed TypeScript/TSX files — passed. Full repository lint still reports the pre-existing unrelated errors/warnings documented above.
diff --git a/.superpowers/sdd/task-4-report.md b/.superpowers/sdd/task-4-report.md
new file mode 100644
index 0000000..900cf45
--- /dev/null
+++ b/.superpowers/sdd/task-4-report.md
@@ -0,0 +1,25 @@
+# Task 4 Report: Verify result metadata and regression behavior
+
+## Changes
+
+- Added `cabinet_structure` to detail result/order types, including summary and upload-settings metadata.
+- Added `resolveCabinetStructure`, which checks order/result metadata and defaults missing or invalid values to `v2` for legacy results.
+- Displayed the resolved structure in the order detail header and order list alongside the cut algorithm.
+- Cut-plan rendering and board filtering paths were not changed.
+
+## Verification
+
+- `node frontend/scripts/test-cabinet-structure-settings.mjs` — passed.
+- `python3 -m compileall backend scripts/setup_schema.py` — passed.
+- `npm run build` (from `frontend/`) — passed; Next.js compiled and TypeScript completed successfully.
+- `npm run lint` (from `frontend/`) — pre-existing repository failures (8 errors, 26 warnings) outside these files; no new errors reported for the modified files.
+- `pytest -q backend/tests` — unavailable because `pytest` is not installed in this environment.
+- `git diff --check` — passed.
+
+## Follow-up runtime regression coverage
+
+- Exported the browser-safe `resolveCabinetStructureMetadata` helper from `frontend/src/lib/cabinet_structure_settings.mjs` and reused it from the detail type resolver.
+- Added runtime checks covering missing metadata → `v2`, invalid metadata → `v2`, and exact persisted `v1` metadata → `v1` without changing cut-plan rendering.
+- `node frontend/scripts/test-cabinet-structure-settings.mjs` — passed (`cabinet structure settings regression checks passed`).
+- `python3 -m compileall backend scripts/setup_schema.py` — passed.
+- `npm run build` (from `frontend/`) — passed; Next.js compilation and TypeScript completed successfully. Existing Recharts width/height warnings remain during static generation.
diff --git a/backend/cabinet_calculator.py b/backend/cabinet_calculator.py
index d98a2e6..456c287 100644
--- a/backend/cabinet_calculator.py
+++ b/backend/cabinet_calculator.py
@@ -28,6 +28,7 @@ Construction:
 import os
 import re
 import pandas as pd
+from typing import Literal
 
 # ─── Constants (mm) ─────────────────────────────────────
 BOARD_THICKNESS = 18.0       # 板材厚度
@@ -173,6 +174,12 @@ def r1(val: float) -> float:
 
 VALID_CABINET_TYPES = ("wall", "base", "tall")
 CUTTABLE_CABINET_TYPES = ("wall", "base", "tall")
+CabinetStructure = Literal["v1", "v2"]
+
+
+def normalize_cabinet_structure(value) -> CabinetStructure:
+    """Normalize a structure selector; unknown or missing values use legacy v2."""
+    return "v1" if str(value or "").strip() == "v1" else "v2"
 
 DEFAULT_CABINET_ITEM_RULES = [
     # Special wall cabinets: identify them, but do not generate production parts yet.
@@ -320,6 +327,7 @@ def calculate_panels(
     fixed_shelf: int,
     cab_id: str = "",
     color: str = DEFAULT_BOX_COLOR,
+    structure: CabinetStructure = "v2",
 ) -> list[dict]:
     """
     Calculate all board pieces for a single cabinet.
@@ -332,18 +340,20 @@ def calculate_panels(
     H = height_mm
     t = BOARD_THICKNESS
     g = GROOVE_DEPTH
+    structure = normalize_cabinet_structure(structure)
 
     parts = []
     eb = EDGE_BAND_THICKNESS
     vertical_cut_reduction = WALL_VERTICAL_CUT_REDUCTION if cab_type == "wall" else 0.0
 
     # ── Side Panels (左右侧板) ── always 2; front edge banded
+    side_depth = D - t if structure == "v1" else D
     parts.append({
         "component": "Side Panel",
         "length": r1(H),
-        "width": r1(D),
+        "width": r1(side_depth),
         "cut_length": r1(H - vertical_cut_reduction),
-        "cut_width": r1(D - eb),
+        "cut_width": r1(side_depth - eb),
         "qty": 2,
     })
 
@@ -369,12 +379,13 @@ def calculate_panels(
     })
 
     # ── Back Panel (背板) ── all types, +6mm for grooves; no banding
+    back_width = W if structure == "v1" else W - t * 2 + g * 2
     parts.append({
         "component": "Back Panel",
         "length": r1(H),
-        "width": r1(W - t * 2 + g * 2),        # W - 30
+        "width": r1(back_width),
         "cut_length": r1(H - vertical_cut_reduction),
-        "cut_width": r1(W - t * 2 + g * 2),
+        "cut_width": r1(back_width),
         "qty": 1,
     })
 
@@ -420,7 +431,12 @@ def calculate_panels(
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
@@ -436,6 +452,7 @@ def process_order(order_path: str, output_path: str = None, include_skipped_item
         (DataFrame, cabinet_breakdown dict, skipped_items list).
         cabinet_breakdown maps cab_id -> {cab_type, count, parts:[{part_id,component,Height,Width}]}
     """
+    structure = normalize_cabinet_structure(structure)
     df = pd.read_excel(order_path)
 
     # Normalize column names (strip whitespace and newlines)
@@ -603,6 +620,7 @@ def process_order(order_path: str, output_path: str = None, include_skipped_item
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
diff --git a/backend/tests/test_cabinet_structure.py b/backend/tests/test_cabinet_structure.py
new file mode 100644
index 0000000..2d47128
--- /dev/null
+++ b/backend/tests/test_cabinet_structure.py
@@ -0,0 +1,65 @@
+import sys
+from pathlib import Path
+
+import pytest
+
+sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
+
+from cabinet_calculator import calculate_panels, EDGE_BAND_THICKNESS
+
+
+def _parts(cab_type, structure="v2"):
+    return {
+        p["component"]: p
+        for p in calculate_panels(
+            width_mm=762.0,
+            depth_mm=609.6,
+            height_mm=876.3,
+            cab_type=cab_type,
+            adj_shelf=1,
+            fixed_shelf=2,
+            structure=structure,
+        )
+    }
+
+
+@pytest.mark.parametrize("cab_type", ["wall", "base", "tall"])
+def test_v2_preserves_current_dimensions(cab_type):
+    parts = _parts(cab_type)
+    assert parts["Side Panel"]["width"] == 609.6
+    assert parts["Side Panel"]["cut_width"] == 608.6
+    assert parts["Back Panel"]["width"] == 732.0
+    assert parts["Back Panel"]["cut_width"] == 732.0
+    assert parts["Bottom Panel"]["width"] == 591.6
+    assert parts["Bottom Panel"]["cut_width"] == 590.6
+
+
+@pytest.mark.parametrize("cab_type", ["wall", "base", "tall"])
+def test_v1_wrap_structure_changes_side_and_back_only(cab_type):
+    parts = _parts(cab_type, "v1")
+    assert parts["Side Panel"]["length"] == 876.3
+    assert parts["Side Panel"]["width"] == 591.6
+    assert parts["Side Panel"]["cut_width"] == 590.6
+    assert parts["Back Panel"]["length"] == 876.3
+    assert parts["Back Panel"]["width"] == 762.0
+    assert parts["Back Panel"]["cut_width"] == 762.0
+    assert parts["Bottom Panel"]["length"] == 726.0
+    assert parts["Bottom Panel"]["width"] == 591.6
+    assert parts["Bottom Panel"]["cut_width"] == 590.6
+    assert parts["Adjustable Shelf"]["width"] == 571.6
+    assert parts["Fixed Shelf"]["width"] == 591.6
+
+
+def test_wall_vertical_cut_reduction_applies_to_both_structures():
+    for structure in ("v1", "v2"):
+        parts = _parts("wall", structure)
+        assert parts["Side Panel"]["cut_length"] == 874.3
+        assert parts["Back Panel"]["cut_length"] == 874.3
+
+
+def test_missing_or_invalid_structure_defaults_to_v2():
+    baseline = _parts("base", "v2")
+    for structure in (None, "", "legacy", "V1"):
+        parts = _parts("base", structure)
+        assert parts["Side Panel"]["width"] == baseline["Side Panel"]["width"]
+        assert parts["Back Panel"]["width"] == baseline["Back Panel"]["width"]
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
diff --git a/docs/superpowers/plans/2026-07-16-cabinet-structure-v1-v2.md b/docs/superpowers/plans/2026-07-16-cabinet-structure-v1-v2.md
new file mode 100644
index 0000000..5d623b0
--- /dev/null
+++ b/docs/superpowers/plans/2026-07-16-cabinet-structure-v1-v2.md
@@ -0,0 +1,88 @@
+# Cabinet Structure v1/v2 Implementation Plan
+
+> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
+
+**Goal:** Add a persisted v1/v2 cabinet-structure choice to upload settings and generate structure-specific cabinet parts while preserving both existing cut algorithms.
+
+**Architecture:** Extend the shared upload settings type and modal, serialize the choice with the order, persist it with a backward-compatible orders column, and pass it into `calculate_cabinet_parts`. Keep cutting engines unchanged; they consume the calculator's existing `cut_length` and `cut_width` fields.
+
+**Tech Stack:** Next.js/React/TypeScript, Python 3, pandas, Supabase SQL, pytest.
+
+## Global Constraints
+
+- v2 is the backward-compatible default and means the current grooved-side construction.
+- v1 means no side grooves, sides wrap top/bottom, and the back is outermost with full width `W`.
+- Board thickness is 18mm; outward side/top/bottom cut dimensions apply the configured 1mm edge-band allowance; back panels are not edge-banded.
+- Existing wall 2mm vertical reduction, base stretchers, shelf formulas, and efficient/stack algorithms remain unchanged.
+
+### Task 1: Define backend structure contract and calculator behavior
+
+**Files:**
+- Modify: `backend/cabinet_calculator.py`
+- Create: `backend/tests/test_cabinet_structure.py`
+
+**Interfaces:**
+- Add `CabinetStructure = Literal["v1", "v2"]` (or equivalent string validation) and a `structure` parameter defaulting to `"v2"` on the cabinet part expansion function.
+- Invalid/missing values normalize to `v2`.
+
+- [ ] **Step 1: Write failing tests** for wall, base, and tall cabinets asserting v2 preserves current dimensions and v1 emits sides `H x (D-18)`, top/bottom `(W-36) x (D-18)`, and back `H x W`; assert `cut_width` subtracts the configured edge-band allowance only on side/top/bottom and wall vertical cut reduction remains 2mm.
+- [ ] **Step 2: Run the focused tests** with `pytest backend/tests/test_cabinet_structure.py -q`; confirm failures identify the missing structure parameter/behavior.
+- [ ] **Step 3: Implement the smallest change** in `calculate_cabinet_parts` (or its actual current name): normalize structure, branch only side/back nominal and cut dimensions, and leave shelves/stretchers unchanged.
+- [ ] **Step 4: Re-run focused tests** and then the existing cabinet calculator tests; expect all pass.
+- [ ] **Step 5: Commit** `git add backend/cabinet_calculator.py backend/tests/test_cabinet_structure.py && git commit -m "feat: support v1 and v2 cabinet structures"`.
+
+### Task 2: Carry structure through backend order processing and persistence
+
+**Files:**
+- Modify: `backend/core/cloud_controller.py`
+- Modify: `backend/config/schema.sql`
+- Modify: `scripts/setup_schema.py` if its schema deployment list requires the new migration
+- Create: `backend/tests/test_cloud_controller_structure.py`
+
+**Interfaces:**
+- Backend order settings use `cabinet_structure` with values `v1`/`v2` and default `v2`.
+- Calculator invocation receives the normalized structure and result metadata includes `cabinet_structure` and `upload_settings.cabinet_structure`.
+
+- [ ] **Step 1: Write failing tests** for an order with `cabinet_structure: "v1"` reaching calculator expansion and for an order with no field resolving to v2; assert fallback insert logic removes the new column only when Supabase reports it missing.
+- [ ] **Step 2: Run the focused backend tests** and verify they fail before implementation.
+- [ ] **Step 3: Add the SQL column** `cabinet_structure text NOT NULL DEFAULT 'v2'` with a check constraint for `v1`/`v2`, and update the setup migration if needed.
+- [ ] **Step 4: Update cloud controller** to read order/upload settings, normalize the value, pass it to cabinet calculation, and expose it in cut-result summary/upload settings while preserving existing `cut_algorithm` handling.
+- [ ] **Step 5: Run focused backend tests plus `python3 -m compileall backend scripts/setup_schema.py`**; expect exit 0.
+- [ ] **Step 6: Commit** `git add backend/core/cloud_controller.py backend/config/schema.sql scripts/setup_schema.py backend/tests/test_cloud_controller_structure.py && git commit -m "feat: persist cabinet structure on orders"`.
+
+### Task 3: Add shared upload-settings UI and order serialization
+
+**Files:**
+- Modify: `frontend/src/lib/order_actions.ts`
+- Modify: `frontend/src/features/orders/components/CutSettingsModal.tsx`
+- Modify: `frontend/src/lib/i18n.tsx`
+- Modify: `frontend/src/app/orders/page.tsx` where its modal defaults or props require the new field
+- Modify: `frontend/src/app/standard-cabinets/page.tsx` where its modal defaults or props require the new field
+
+**Interfaces:**
+- `CabinetStructure = "v1" | "v2"`.
+- `UploadSettings` includes `cabinetStructure: CabinetStructure` defaulting to `"v2"`.
+- `submitOrder` sends `cabinet_structure` and retains current cut algorithm/start/trim fields.
+
+- [ ] **Step 1: Add a small exported `normalizeCabinetStructure`/default-settings helper** and write a Node-compatible regression script at `frontend/scripts/test-cabinet-structure-settings.mjs` that asserts missing values normalize to v2, v1 is preserved, and the submit payload key is `cabinet_structure`.
+- [ ] **Step 2: Run `node frontend/scripts/test-cabinet-structure-settings.mjs`** and confirm it fails before implementation.
+- [ ] **Step 3: Implement the type/default/payload changes** in `order_actions.ts` and add a segmented structure selector to the shared modal with accessible pressed states.
+- [ ] **Step 4: Add English, Chinese, and Spanish translations** for the label and both structure descriptions; use `useLanguage()` like neighboring settings text.
+- [ ] **Step 5: Re-run the Node regression script, `npm run lint`, and `npm run build` from `frontend/`; expect exit 0.
+- [ ] **Step 6: Commit** `git add frontend/src/lib/order_actions.ts frontend/src/features/orders/components/CutSettingsModal.tsx frontend/src/lib/i18n.tsx frontend/src/app/orders/page.tsx frontend/src/app/standard-cabinets/page.tsx frontend/scripts/test-cabinet-structure-settings.mjs && git commit -m "feat: add cabinet structure upload setting"`.
+
+### Task 4: Verify result metadata and regression behavior
+
+**Files:**
+- Modify: `frontend/src/features/orders/detail/OrderDetailPage.tsx`
+- Modify: `frontend/src/features/orders/detail/components/types.ts`
+- Modify: `frontend/src/app/orders/page.tsx`
+
+**Interfaces:**
+- Detail consumers resolve missing `cabinet_structure` as v2 and may display the selected structure without changing cut-plan rendering.
+
+- [ ] **Step 1: Write a regression test** that loads a v2 result without the new metadata and confirms existing labels/rendering remain unchanged, plus a v1 result that exposes v1.
+- [ ] **Step 2: Run the regression test and verify the pre-change failure for v1 metadata.**
+- [ ] **Step 3: Add the minimal type/label resolver and rendering needed by the existing detail UI.**
+- [ ] **Step 4: Run the complete verification commands:** `pytest -q backend/tests`, `python3 -m compileall backend scripts/setup_schema.py`, `node frontend/scripts/test-cabinet-structure-settings.mjs`, `npm run lint`, and `npm run build` from `frontend/`.
+- [ ] **Step 5: Review `git diff --check` and commit** the listed modified files with `git commit -m "test: verify cabinet structure compatibility"`.
diff --git a/frontend/scripts/test-cabinet-structure-settings.mjs b/frontend/scripts/test-cabinet-structure-settings.mjs
new file mode 100644
index 0000000..b8d4512
--- /dev/null
+++ b/frontend/scripts/test-cabinet-structure-settings.mjs
@@ -0,0 +1,60 @@
+import {
+  buildSettingsPayload,
+  isMissingOrderSettingsColumn,
+  normalizeCabinetStructure,
+  resolveCabinetStructureMetadata,
+} from "../src/lib/cabinet_structure_settings.mjs";
+
+if (normalizeCabinetStructure(undefined) !== "v2") {
+  throw new Error("Missing structure must normalize to v2");
+}
+if (normalizeCabinetStructure("invalid") !== "v2") {
+  throw new Error("Invalid structure must normalize to v2");
+}
+if (normalizeCabinetStructure("v1") !== "v1") {
+  throw new Error("v1 must be preserved");
+}
+
+if (resolveCabinetStructureMetadata(undefined, undefined) !== "v2") {
+  throw new Error("Missing detail metadata must resolve to v2");
+}
+if (resolveCabinetStructureMetadata({ cabinet_structure: "legacy" }, {
+  summary: { cabinet_structure: "invalid" },
+}) !== "v2") {
+  throw new Error("Invalid detail metadata must resolve to v2");
+}
+if (resolveCabinetStructureMetadata(undefined, {
+  upload_settings: { cabinet_structure: "v1" },
+}) !== "v1") {
+  throw new Error("Exact v1 detail metadata must resolve to v1");
+}
+
+const payload = buildSettingsPayload({
+  cutAlgorithm: "stack_efficiency",
+  trimLossMm: 2,
+  cabinetStructure: "v1",
+});
+if (payload.cabinet_structure !== "v1") {
+  throw new Error("Submit payload must serialize cabinet_structure");
+}
+if (payload.cut_algorithm !== "stack_efficiency" || payload.trim_loss_mm !== 2) {
+  throw new Error("Submit payload must retain existing cut settings");
+}
+
+if (!isMissingOrderSettingsColumn({
+  message: "PGRST204: Could not find the 'cabinet_structure' column of 'orders' in the schema cache",
+})) {
+  throw new Error("Schema-cache missing column error must allow fallback");
+}
+if (isMissingOrderSettingsColumn({
+  message: "new row violates check constraint orders_cabinet_structure_check: cabinet_structure must be v1 or v2",
+})) {
+  throw new Error("Constraint errors must not trigger the legacy fallback");
+}
+if (isMissingOrderSettingsColumn({
+  message: "invalid input syntax for type numeric in trim_loss_mm",
+})) {
+  throw new Error("Value errors must not trigger the legacy fallback");
+}
+
+console.log("cabinet structure settings regression checks passed");
diff --git a/frontend/src/app/orders/page.tsx b/frontend/src/app/orders/page.tsx
index 9a8ee22..49986e7 100644
--- a/frontend/src/app/orders/page.tsx
+++ b/frontend/src/app/orders/page.tsx
@@ -19,6 +19,7 @@ interface Order {
   total_parts: number | null;
   created_at: string;
   cut_algorithm?: CutAlgorithm | null;
+  cabinet_structure?: "v1" | "v2" | null;
   trim_loss_mm?: number | null;
   cut_result_json: Record<string, unknown> | null;
 }
@@ -40,6 +41,17 @@ function algorithmLabelKey(algorithm: CutAlgorithm): "orders.algorithm.stackEffi
     : "orders.algorithm.efficient";
 }
 
+function orderCabinetStructure(order: Order): "v1" | "v2" {
+  const result = order.cut_result_json || {};
+  const summary = (result.summary || {}) as Record<string, unknown>;
+  const uploadSettings = (result.upload_settings || {}) as Record<string, unknown>;
+  const raw = order.cabinet_structure
+    || (result.cabinet_structure as string | undefined)
+    || (summary.cabinet_structure as string | undefined)
+    || (uploadSettings.cabinet_structure as string | undefined);
+  return raw === "v1" ? "v1" : "v2";
+}
+
 export default function Orders() {
   const { t } = useLanguage();
   const [isDragging, setIsDragging] = useState(false);
@@ -406,6 +418,8 @@ function OrderRow({ order, isSelected, isDeleteMode, onToggle }: { order: Order,
   const algorithm = orderCutAlgorithm(order);
   const algorithmText = t(algorithmLabelKey(algorithm));
   const AlgorithmIcon = algorithm === "stack_efficiency" ? Layers : Zap;
+  const cabinetStructure = orderCabinetStructure(order);
+  const cabinetStructureText = t(`orders.cabinetStructure.${cabinetStructure}`);
 
   // Extract error message from cut_result_json when order failed
   const errorMessage = isFailed && order.cut_result_json
@@ -457,6 +471,9 @@ function OrderRow({ order, isSelected, isDeleteMode, onToggle }: { order: Order,
             <AlgorithmIcon size={13} />
             {algorithmText}
           </span>
+          <span className="inline-flex items-center justify-center rounded-full px-2.5 py-1 text-[12px] font-semibold whitespace-nowrap bg-black/[0.05] text-foreground" title={cabinetStructureText}>
+            {cabinetStructureText}
+          </span>
         </td>
         <td className="py-4 px-4 align-middle text-center">
           <div className="flex flex-col items-center gap-1 w-full max-w-[200px] mx-auto">
diff --git a/frontend/src/features/orders/components/CutSettingsModal.tsx b/frontend/src/features/orders/components/CutSettingsModal.tsx
index c205e29..6070a14 100644
--- a/frontend/src/features/orders/components/CutSettingsModal.tsx
+++ b/frontend/src/features/orders/components/CutSettingsModal.tsx
@@ -6,7 +6,9 @@ import { useLanguage } from "@/lib/i18n";
 import {
   CutAlgorithm,
   CutMode,
+  CabinetStructure,
   DEFAULT_UPLOAD_SETTINGS,
+  normalizeCabinetStructure,
   UploadSettings,
 } from "@/lib/order_actions";
 
@@ -28,7 +30,10 @@ export default function CutSettingsModal({
   onConfirm,
 }: CutSettingsModalProps) {
   const { t } = useLanguage();
-  const [settings, setSettings] = useState<UploadSettings>(initialSettings ?? DEFAULT_UPLOAD_SETTINGS);
+  const [settings, setSettings] = useState<UploadSettings>(() => ({
+    ...(initialSettings ?? DEFAULT_UPLOAD_SETTINGS),
+    cabinetStructure: normalizeCabinetStructure(initialSettings?.cabinetStructure),
+  }));
 
   const setAlgorithm = (cutAlgorithm: CutAlgorithm) => {
     setSettings(prev => ({
@@ -38,6 +43,7 @@ export default function CutSettingsModal({
     }));
   };
   const setCutMode = (cutMode: CutMode) => setSettings(prev => ({ ...prev, cutMode }));
+  const setCabinetStructure = (cabinetStructure: CabinetStructure) => setSettings(prev => ({ ...prev, cabinetStructure }));
   const setTrim = (value: number) => setSettings(prev => ({
     ...prev,
     trimLossMm: Number.isFinite(value) ? Math.max(0, Math.min(10, value)) : 2,
@@ -73,6 +79,32 @@ export default function CutSettingsModal({
         </div>
 
         <div className="space-y-5">
+          <fieldset aria-labelledby="cabinet-structure-label">
+            <legend id="cabinet-structure-label" className="text-[12px] font-semibold text-apple-gray mb-2">
+              {t("orders.cabinetStructure")}
+            </legend>
+            <div className="grid grid-cols-2 gap-1 rounded-full bg-black/5 p-1">
+              {(["v2", "v1"] as CabinetStructure[]).map((cabinetStructure) => (
+                <button
+                  key={cabinetStructure}
+                  type="button"
+                  aria-pressed={settings.cabinetStructure === cabinetStructure}
+                  onClick={() => setCabinetStructure(cabinetStructure)}
+                  className={`rounded-full px-3 py-2 text-[13px] font-semibold transition-colors ${
+                    settings.cabinetStructure === cabinetStructure
+                      ? "bg-white text-foreground shadow-sm"
+                      : "text-apple-gray hover:text-foreground"
+                  }`}
+                >
+                  {t(`orders.cabinetStructure.${cabinetStructure}`)}
+                </button>
+              ))}
+            </div>
+            <p className="text-[12px] text-apple-gray mt-2">
+              {t(`orders.cabinetStructure.${settings.cabinetStructure}.description`)}
+            </p>
+          </fieldset>
+
           <div>
             <div className="text-[12px] font-semibold text-apple-gray mb-2">
               {t("orders.algorithm")}
diff --git a/frontend/src/features/orders/detail/OrderDetailPage.tsx b/frontend/src/features/orders/detail/OrderDetailPage.tsx
index 75a0081..d67d04b 100644
--- a/frontend/src/features/orders/detail/OrderDetailPage.tsx
+++ b/frontend/src/features/orders/detail/OrderDetailPage.tsx
@@ -12,6 +12,7 @@ import { colorLabel, DEFAULT_BOX_COLOR, useBoxColors } from "@/lib/box_colors";
 
 /* ── Component imports ── */
 import type { Part, Board, CutResult, Order, Cabinet } from "./components/types";
+import { resolveCabinetStructure } from "./components/types";
 import { SIZE_COLORS } from "./components/constants";
 import { boardFingerprint, getRipWidth, nominalStockWidthForBoard, safeNum } from "./components/utils";
 import { BoardTile } from "./components/BoardTile";
@@ -82,6 +83,7 @@ export default function OrderDetail() {
   );
   const summary = cutResult?.summary;
   const cutAlgorithm = resolveCutAlgorithm(order, cutResult);
+  const cabinetStructure = resolveCabinetStructure(order, cutResult);
   const CutAlgorithmIcon = cutAlgorithm === "stack_efficiency" ? Layers : Zap;
   const shortages = summary?.inventory_shortage ?? EMPTY_INVENTORY_SHORTAGES;
   const orderDisplayName = formatOrderDisplayName(order?.filename, id as string);
@@ -471,6 +473,11 @@ export default function OrderDetail() {
               <span className="text-apple-gray">{t("orderDetail.algorithm")}</span>
               <span>{t(cutAlgorithmLabelKey(cutAlgorithm))}</span>
             </div>
+            <div className="mt-2 inline-flex items-center gap-2 rounded-full bg-black/[0.04] px-3 py-1.5 text-[13px] font-semibold text-foreground">
+              <Box size={14} className="text-apple-gray" />
+              <span className="text-apple-gray">{t("orders.cabinetStructure")}</span>
+              <span>{t(`orders.cabinetStructure.${cabinetStructure}`)}</span>
+            </div>
           </div>
         </div>
         <div className="flex items-center gap-3">
diff --git a/frontend/src/features/orders/detail/components/types.ts b/frontend/src/features/orders/detail/components/types.ts
index 1fef9ef..ee75a32 100644
--- a/frontend/src/features/orders/detail/components/types.ts
+++ b/frontend/src/features/orders/detail/components/types.ts
@@ -1,5 +1,7 @@
 /* ── Shared types for the Order Detail page ── */
 
+import { resolveCabinetStructureMetadata } from "@/lib/cabinet_structure_settings.mjs";
+
 export interface Part {
   part_id: string;
   Height: number;
@@ -154,6 +156,7 @@ export interface CutResult {
     total_waste: number;
     cut_mode?: "inventory_first" | "t0_start";
     cut_algorithm?: "efficient" | "stack_efficiency";
+    cabinet_structure?: "v1" | "v2";
     config_trim_loss_mm?: number;
     max_stack?: number;
     inventory_shortage?: InventoryShortage[];
@@ -172,10 +175,12 @@ export interface CutResult {
   boards: Board[];
   cut_mode?: "inventory_first" | "t0_start";
   cut_algorithm?: "efficient" | "stack_efficiency";
+  cabinet_structure?: "v1" | "v2";
   upload_settings?: {
     cut_algorithm?: "efficient" | "stack_efficiency";
     cut_mode?: "inventory_first" | "t0_start";
     trim_loss_mm?: number;
+    cabinet_structure?: "v1" | "v2";
   };
   recovered_inventory?: RecoveredStrip[];
   recovery_cutting_boards?: RecoveryCuttingBoard[];
@@ -206,12 +211,23 @@ export interface Order {
   status: string;
   cut_mode?: "inventory_first" | "t0_start";
   cut_algorithm?: "efficient" | "stack_efficiency";
+  cabinet_structure?: "v1" | "v2" | null;
   trim_loss_mm?: number;
   cut_result_json: CutResult | null;
   cabinets_summary: string;
   extra_boards_used?: { board_type: string; color?: string; count: number }[];
 }
 
+export type CabinetStructure = "v1" | "v2";
+
+/** Resolve persisted structure metadata while keeping legacy results on v2. */
+export function resolveCabinetStructure(
+  order: Pick<Order, "cabinet_structure"> | null | undefined,
+  cutResult: Pick<CutResult, "cabinet_structure" | "summary" | "upload_settings"> | null | undefined,
+): CabinetStructure {
+  return resolveCabinetStructureMetadata(order, cutResult);
+}
+
 export interface Cabinet {
   cab_id: string;
   cab_type: string;
diff --git a/frontend/src/lib/cabinet_structure_settings.d.mts b/frontend/src/lib/cabinet_structure_settings.d.mts
new file mode 100644
index 0000000..482b0a7
--- /dev/null
+++ b/frontend/src/lib/cabinet_structure_settings.d.mts
@@ -0,0 +1,20 @@
+export function normalizeCabinetStructure(value: unknown): "v1" | "v2";
+export function resolveCabinetStructureMetadata(
+  order: { cabinet_structure?: unknown } | null | undefined,
+  cutResult: {
+    cabinet_structure?: unknown;
+    summary?: { cabinet_structure?: unknown } | null;
+    upload_settings?: { cabinet_structure?: unknown } | null;
+  } | null | undefined,
+): "v1" | "v2";
+export function buildSettingsPayload(settings: {
+  cutAlgorithm: "efficient" | "stack_efficiency";
+  cutMode?: "inventory_first" | "t0_start";
+  trimLossMm: number;
+  cabinetStructure?: unknown;
+}): {
+  cut_algorithm: "efficient" | "stack_efficiency";
+  cabinet_structure: "v1" | "v2";
+  trim_loss_mm: number;
+};
+export function isMissingOrderSettingsColumn(error: unknown): boolean;
diff --git a/frontend/src/lib/cabinet_structure_settings.mjs b/frontend/src/lib/cabinet_structure_settings.mjs
new file mode 100644
index 0000000..b77bd90
--- /dev/null
+++ b/frontend/src/lib/cabinet_structure_settings.mjs
@@ -0,0 +1,42 @@
+/**
+ * Runtime-safe upload setting helpers shared by the browser code and the
+ * Node regression check. Keep this module free of browser/Supabase imports.
+ */
+export function normalizeCabinetStructure(value) {
+  return value === "v1" ? "v1" : "v2";
+}
+
+/**
+ * Resolve the persisted structure metadata used by the order detail page.
+ * Legacy results may not have any of these fields, so they intentionally use
+ * v2 (the historical structure) as the safe default.
+ */
+export function resolveCabinetStructureMetadata(order, cutResult) {
+  const raw = order?.cabinet_structure
+    || cutResult?.cabinet_structure
+    || cutResult?.summary?.cabinet_structure
+    || cutResult?.upload_settings?.cabinet_structure;
+  return normalizeCabinetStructure(raw);
+}
+
+export function buildSettingsPayload(settings) {
+  return {
+    cut_algorithm: settings.cutAlgorithm,
+    cabinet_structure: normalizeCabinetStructure(settings.cabinetStructure),
+    trim_loss_mm: settings.trimLossMm,
+  };
+}
+
+/**
+ * Detect only explicit PostgREST/SQL undefined-column errors.  Constraint or
+ * value errors may mention a settings column (for example cabinet_structure)
+ * and must be surfaced to the caller instead of silently falling back.
+ */
+export function isMissingOrderSettingsColumn(error) {
+  const text = String(error?.message ?? error ?? "").toLowerCase();
+  if (text.includes("pgrst204") || text.includes("column-not-found")) return true;
+  if (text.includes("schema cache") && text.includes("column")) {
+    return ["could not find", "not found", "does not exist"].some((phrase) => text.includes(phrase));
+  }
+  return /\bcolumn\b[^\n]*(?:does not exist|not found)/.test(text);
+}
diff --git a/frontend/src/lib/i18n.tsx b/frontend/src/lib/i18n.tsx
index db5c84d..c94143d 100644
--- a/frontend/src/lib/i18n.tsx
+++ b/frontend/src/lib/i18n.tsx
@@ -53,6 +53,11 @@ const translations = {
     "orders.cutMode.t0": "T0 Sheet",
     "orders.trim": "Trim",
     "orders.trim.efficientDisabled": "Efficient Algorithm uses the existing engine configuration.",
+    "orders.cabinetStructure": "Cabinet Structure",
+    "orders.cabinetStructure.v1": "v1 Structure",
+    "orders.cabinetStructure.v1.description": "No side grooves; sides wrap top/bottom, and the back wraps the entire cabinet.",
+    "orders.cabinetStructure.v2": "v2 Structure",
+    "orders.cabinetStructure.v2.description": "Side grooves; the back panel inserts into the side panels.",
     
     "dash.overview": "Overview",
     "dash.subtitle": "Real-time factory metrics and system status.",
@@ -294,6 +299,11 @@ const translations = {
     "orders.cutMode.t0": "T0 原板",
     "orders.trim": "扫边长度",
     "orders.trim.efficientDisabled": "高效算法使用现有引擎配置。",
+    "orders.cabinetStructure": "柜体结构",
+    "orders.cabinetStructure.v1": "v1 结构",
+    "orders.cabinetStructure.v1.description": "侧板无凹槽并包住顶底板，背板包住整个柜体。",
+    "orders.cabinetStructure.v2": "v2 结构",
+    "orders.cabinetStructure.v2.description": "侧板有凹槽，背板插入侧板。",
     
     "dash.overview": "总览",
     "dash.subtitle": "实时工厂指标和系统状态。",
@@ -535,6 +545,11 @@ const translations = {
     "orders.cutMode.t0": "Hoja T0",
     "orders.trim": "Recorte",
     "orders.trim.efficientDisabled": "El algoritmo eficiente usa la configuración actual del motor.",
+    "orders.cabinetStructure": "Estructura del gabinete",
+    "orders.cabinetStructure.v1": "Estructura v1",
+    "orders.cabinetStructure.v1.description": "Sin ranuras laterales; los laterales envuelven las tapas y el panel trasero envuelve todo el gabinete.",
+    "orders.cabinetStructure.v2": "Estructura v2",
+    "orders.cabinetStructure.v2.description": "Con ranuras laterales; el panel trasero se inserta en los laterales.",
     
     "dash.overview": "Visión General",
     "dash.subtitle": "Métricas de fábrica y estado del sistema en tiempo real.",
diff --git a/frontend/src/lib/order_actions.ts b/frontend/src/lib/order_actions.ts
index 2a1544d..c0f79fd 100644
--- a/frontend/src/lib/order_actions.ts
+++ b/frontend/src/lib/order_actions.ts
@@ -6,20 +6,29 @@ import {
   logInventoryTransaction,
   summarizeRecoveredInventory,
 } from "@/lib/inventory_movements";
+import {
+  buildSettingsPayload,
+  isMissingOrderSettingsColumn,
+} from "@/lib/cabinet_structure_settings.mjs";
 
 export type CutMode = "inventory_first" | "t0_start";
 export type CutAlgorithm = "efficient" | "stack_efficiency";
+export type CabinetStructure = "v1" | "v2";
+
+export { normalizeCabinetStructure } from "@/lib/cabinet_structure_settings.mjs";
 
 export interface UploadSettings {
   cutAlgorithm: CutAlgorithm;
   cutMode: CutMode;
   trimLossMm: number;
+  cabinetStructure: CabinetStructure;
 }
 
 export const DEFAULT_UPLOAD_SETTINGS: UploadSettings = {
   cutAlgorithm: "stack_efficiency",
   cutMode: "inventory_first",
   trimLossMm: 2,
+  cabinetStructure: "v2",
 };
 
 export interface SubmitOrderInput {
@@ -60,10 +69,7 @@ export async function submitOrder({ blob, filename, settings }: SubmitOrderInput
 
   const fileUrl = supabase.storage.from("order-files").getPublicUrl(storagePath).data.publicUrl;
 
-  const settingsPayload = {
-    cut_algorithm: settings.cutAlgorithm,
-    trim_loss_mm: settings.trimLossMm,
-  };
+  const settingsPayload = buildSettingsPayload(settings);
   const orderPayload = {
     job_id: jobId,
     filename,
@@ -77,9 +83,7 @@ export async function submitOrder({ blob, filename, settings }: SubmitOrderInput
     .insert({ ...orderPayload, ...settingsPayload });
 
   if (insertError) {
-    const missingSettingsColumn = insertError.message.includes("cut_algorithm")
-      || insertError.message.includes("trim_loss_mm");
-    if (!missingSettingsColumn) {
+    if (!isMissingOrderSettingsColumn(insertError)) {
       throw new Error(`订单创建失败: ${insertError.message}`);
     }
     const { error: fallbackError } = await supabase
