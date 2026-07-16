### Task 4: Verify result metadata and regression behavior

**Files:**
- Modify: `frontend/src/features/orders/detail/OrderDetailPage.tsx`
- Modify: `frontend/src/features/orders/detail/components/types.ts`
- Modify: `frontend/src/app/orders/page.tsx`

**Interfaces:**
- Detail consumers resolve missing `cabinet_structure` as v2 and may display the selected structure without changing cut-plan rendering.

- [ ] **Step 1: Write a regression test** that loads a v2 result without the new metadata and confirms existing labels/rendering remain unchanged, plus a v1 result that exposes v1.
- [ ] **Step 2: Run the regression test and verify the pre-change failure for v1 metadata.**
- [ ] **Step 3: Add the minimal type/label resolver and rendering needed by the existing detail UI.**
- [ ] **Step 4: Run the complete verification commands:** `pytest -q backend/tests`, `python3 -m compileall backend scripts/setup_schema.py`, `node frontend/scripts/test-cabinet-structure-settings.mjs`, `npm run lint`, and `npm run build` from `frontend/`.
- [ ] **Step 5: Review `git diff --check` and commit** the listed modified files with `git commit -m "test: verify cabinet structure compatibility"`.
