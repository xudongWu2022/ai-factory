### Task 2: Carry structure through backend order processing and persistence

**Files:**
- Modify: `backend/core/cloud_controller.py`
- Modify: `backend/config/schema.sql`
- Modify: `scripts/setup_schema.py` if its schema deployment list requires the new migration
- Create: `backend/tests/test_cloud_controller_structure.py`

**Interfaces:**
- Backend order settings use `cabinet_structure` with values `v1`/`v2` and default `v2`.
- Calculator invocation receives the normalized structure and result metadata includes `cabinet_structure` and `upload_settings.cabinet_structure`.

- [ ] **Step 1: Write failing tests** for an order with `cabinet_structure: "v1"` reaching calculator expansion and for an order with no field resolving to v2; assert fallback insert logic removes the new column only when Supabase reports it missing.
- [ ] **Step 2: Run the focused backend tests** and verify they fail before implementation.
- [ ] **Step 3: Add the SQL column** `cabinet_structure text NOT NULL DEFAULT 'v2'` with a check constraint for `v1`/`v2`, and update the setup migration if needed.
- [ ] **Step 4: Update cloud controller** to read order/upload settings, normalize the value, pass it to cabinet calculation, and expose it in cut-result summary/upload settings while preserving existing `cut_algorithm` handling.
- [ ] **Step 5: Run focused backend tests plus `python3 -m compileall backend scripts/setup_schema.py`**; expect exit 0.
- [ ] **Step 6: Commit** `git add backend/core/cloud_controller.py backend/config/schema.sql scripts/setup_schema.py backend/tests/test_cloud_controller_structure.py && git commit -m "feat: persist cabinet structure on orders"`.

