 backend/cabinet_calculator.py                      | 19 ++++-
 backend/tests/test_cabinet_structure.py            | 65 ++++++++++++++++
 .../plans/2026-07-16-cabinet-structure-v1-v2.md    | 88 ++++++++++++++++++++++
 3 files changed, 168 insertions(+), 4 deletions(-)
diff --git a/backend/cabinet_calculator.py b/backend/cabinet_calculator.py
index d98a2e6..2215129 100644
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
