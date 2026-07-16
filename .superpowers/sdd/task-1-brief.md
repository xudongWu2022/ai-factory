### Task 1: Define backend structure contract and calculator behavior

**Files:**
- Modify: `backend/cabinet_calculator.py`
- Create: `backend/tests/test_cabinet_structure.py`

**Interfaces:**
- Add `CabinetStructure = Literal["v1", "v2"]` (or equivalent string validation) and a `structure` parameter defaulting to `"v2"` on the cabinet part expansion function.
- Invalid/missing values normalize to `v2`.

- [ ] **Step 1: Write failing tests** for wall, base, and tall cabinets asserting v2 preserves current dimensions and v1 emits sides `H x (D-18)`, top/bottom `(W-36) x (D-18)`, and back `H x W`; assert `cut_width` subtracts the configured edge-band allowance only on side/top/bottom and wall vertical cut reduction remains 2mm.
- [ ] **Step 2: Run the focused tests** with `pytest backend/tests/test_cabinet_structure.py -q`; confirm failures identify the missing structure parameter/behavior.
- [ ] **Step 3: Implement the smallest change** in `calculate_cabinet_parts` (or its actual current name): normalize structure, branch only side/back nominal and cut dimensions, and leave shelves/stretchers unchanged.
- [ ] **Step 4: Re-run focused tests** and then the existing cabinet calculator tests; expect all pass.
- [ ] **Step 5: Commit** `git add backend/cabinet_calculator.py backend/tests/test_cabinet_structure.py && git commit -m "feat: support v1 and v2 cabinet structures"`.

