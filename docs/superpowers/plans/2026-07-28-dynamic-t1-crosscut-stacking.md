# Dynamic T1 Cross-Cut Stacking Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add safe post-rip T1-to-T2 dynamic part rebalancing to `stack_efficiency`, `stack_stretcher`, and `vertical_rip_stack`, including single-T0 jobs and dedicated 101.6 mm stretchers.

**Architecture:** Reuse `cutting.efficient.packing.rebalance_for_cross_cut_stacks()` through one stack-domain in-place adapter. The adapter groups compatible physical strips, reassigns only their `parts`, validates identity/count/fit invariants, refreshes engine-specific pattern metadata, and falls back to the original assignments on failure. Stack and vertical-rip orchestrators invoke it after T0 geometry/source allocation is fixed and before existing exact-pattern stack bundling.

**Tech Stack:** Python 3.14, standard-library `unittest`, existing cutting-engine modules, Next.js 16.2.3/React 19 frontend regression build.

## Global Constraints

- Do not change T0 sheet count, lane widths, T0 strip coordinates, inventory consumption, recovery quantities, or output JSON schema.
- Preserve the exact multiset of part IDs and the number of physical T1 strips in every candidate pool.
- Never exchange parts across different colors, target widths, orientations, usable lengths/trim modes, or incompatible inventory sources.
- Keep `MAX_STACK == 4` and retain existing `_bundle_into_stacks()`/`stack_identical_vertical_sheets()` metadata contracts.
- Dedicated 101.6 mm vertical-rip stretchers stay on sequential dedicated T0 sheets; only their post-rip T1-to-T2 assignments may change.
- Every production change follows RED → GREEN using `backend/tests/dynamic_crosscut_rebalance_test.py`.

---

## File Structure

- Create `backend/cutting/stack/crosscut_rebalance.py`: generic in-place adapter, compatibility grouping, validation, and fallback.
- Create `backend/tests/dynamic_crosscut_rebalance_test.py`: focused standard-library regression tests for shared, stack, vertical, and stretcher behavior.
- Modify `backend/cutting/stack/engine.py`: invoke rebalancing for inventory and T0-derived stack strips before bundling.
- Modify `backend/cutting/stack/vertical_rip.py`: rebalance lanes inside each packed T0 and enable dynamic dedicated-stretcher bundling.

---

### Task 1: Safe In-Place Cross-Cut Rebalancer

**Files:**
- Create: `backend/cutting/stack/crosscut_rebalance.py`
- Create: `backend/tests/dynamic_crosscut_rebalance_test.py`

**Interfaces:**
- Consumes: `rebalance_for_cross_cut_stacks(open_strips, axis_length, lane_fill_width, board_height, trim_loss)`.
- Produces: `rebalance_crosscut_strips_in_place(strips, *, axis_length, lane_fill_width, board_length, trim_loss, pool_key, refresh_strip) -> list[dict]`.
- Contract: returns the original list and original strip objects; mutates only `parts` plus fields written by `refresh_strip` when a pool validates.

- [ ] **Step 1: Write the failing three-layer and isolation tests**

Create `backend/tests/dynamic_crosscut_rebalance_test.py` with helpers and these tests:

```python
import sys
import unittest
from collections import Counter
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from cutting.stack.constants import BOARD_HEIGHT
from cutting.stack.crosscut_rebalance import rebalance_crosscut_strips_in_place
from cutting.stack.primitives import _cut_length, _cut_width
from cutting.stack.strips import _refresh_strip_pattern


def part(part_id, length, width, color="WhiteBirch"):
    return {
        "part_id": part_id,
        "Height": length,
        "Width": width,
        "cut_length": length,
        "cut_width": width,
        "color": color,
    }


def strip(strip_id, lengths, width=74.2, color="WhiteBirch", context="T0-001"):
    row = {
        "strip_id": strip_id,
        "strip_width": width,
        "parts": [part(f"{strip_id}-{index}", length, width, color) for index, length in enumerate(lengths)],
        "color": color,
        "no_trim": False,
        "usable_length": BOARD_HEIGHT - 10,
        "stack_context_key": context,
    }
    _refresh_strip_pattern(row)
    return row


class DynamicCrosscutRebalanceTests(unittest.TestCase):
    def test_averages_three_existing_strips_into_one_x3_pattern(self):
        strips = [
            strip("A", [760.0, 760.0, 760.0]),
            strip("B", [715.5, 715.5, 715.5]),
            strip("C", [715.5, 715.5, 715.5]),
        ]
        original_objects = [id(row) for row in strips]
        original_parts = Counter(p["part_id"] for row in strips for p in row["parts"])

        result = rebalance_crosscut_strips_in_place(
            strips,
            axis_length=_cut_length,
            lane_fill_width=_cut_width,
            board_length=BOARD_HEIGHT,
            trim_loss=5,
            pool_key=lambda row: (row["stack_context_key"], row["strip_width"], row["color"]),
            refresh_strip=_refresh_strip_pattern,
        )

        self.assertIs(result, strips)
        self.assertEqual(original_objects, [id(row) for row in result])
        self.assertEqual(original_parts, Counter(p["part_id"] for row in result for p in row["parts"]))
        self.assertEqual(1, len({row["pattern_key"] for row in result}))
        self.assertEqual(
            Counter({760.0: 1, 715.5: 2}),
            Counter(p["cut_length"] for p in result[0]["parts"]),
        )

    def test_does_not_mix_different_physical_pool_keys(self):
        strips = [
            strip("A", [760.0, 760.0], context="T0-001"),
            strip("B", [715.5, 715.5], context="T0-002"),
        ]
        before = [[p["part_id"] for p in row["parts"]] for row in strips]

        rebalance_crosscut_strips_in_place(
            strips,
            axis_length=_cut_length,
            lane_fill_width=_cut_width,
            board_length=BOARD_HEIGHT,
            trim_loss=5,
            pool_key=lambda row: (row["stack_context_key"], row["strip_width"], row["color"]),
            refresh_strip=_refresh_strip_pattern,
        )

        self.assertEqual(before, [[p["part_id"] for p in row["parts"]] for row in strips])
```

- [ ] **Step 2: Run the focused module and verify RED**

Run:

```bash
python3 -m unittest backend.tests.dynamic_crosscut_rebalance_test -v
```

Expected: import error for missing `cutting.stack.crosscut_rebalance`.

- [ ] **Step 3: Implement the minimal adapter**

Create `backend/cutting/stack/crosscut_rebalance.py` with:

```python
from collections import Counter, defaultdict
from collections.abc import Callable, Hashable

from cutting.efficient.packing import rebalance_for_cross_cut_stacks

from .constants import SAW_KERF


def _part_ids(strips):
    return Counter(str(part.get("part_id", "")) for strip in strips for part in strip.get("parts", []))


def _fits(strip, axis_length, board_length, trim_loss):
    parts = strip.get("parts", [])
    usable = board_length if strip.get("no_trim") else board_length - 2 * trim_loss
    used = sum(float(axis_length(part)) for part in parts) + max(0, len(parts) - 1) * SAW_KERF
    return used <= usable + 1e-6


def rebalance_crosscut_strips_in_place(
    strips: list[dict],
    *,
    axis_length: Callable[[dict], float],
    lane_fill_width: Callable[[dict], float],
    board_length: float,
    trim_loss: float,
    pool_key: Callable[[dict], Hashable],
    refresh_strip: Callable[[dict], None],
) -> list[dict]:
    pools = defaultdict(list)
    for strip in strips:
        pools[pool_key(strip)].append(strip)

    for key in sorted(pools, key=str):
        pool = pools[key]
        if len(pool) < 2:
            continue
        original_parts = [list(strip.get("parts", [])) for strip in pool]
        original_ids = _part_ids(pool)
        layouts = rebalance_for_cross_cut_stacks(
            [{"parts": list(strip.get("parts", [])), **({"no_trim": True} if strip.get("no_trim") else {})} for strip in pool],
            axis_length,
            lane_fill_width,
            board_length,
            trim_loss=trim_loss,
        )
        if len(layouts) != len(pool):
            continue
        for strip, layout in zip(pool, layouts):
            strip["parts"] = list(layout.get("parts", []))
        valid = _part_ids(pool) == original_ids and all(
            _fits(strip, axis_length, board_length, trim_loss) for strip in pool
        )
        if not valid:
            for strip, parts in zip(pool, original_parts):
                strip["parts"] = parts
            continue
        for strip in pool:
            refresh_strip(strip)
    return strips
```

- [ ] **Step 4: Run the focused module and verify GREEN**

Run:

```bash
python3 -m unittest backend.tests.dynamic_crosscut_rebalance_test -v
```

Expected: both tests pass.

- [ ] **Step 5: Commit the shared adapter**

```bash
git add backend/cutting/stack/crosscut_rebalance.py backend/tests/dynamic_crosscut_rebalance_test.py
git commit -m "feat: add safe T1 cross-cut rebalancer"
```

---

### Task 2: Integrate Stack-Efficiency Inventory and T0 Strips

**Files:**
- Modify: `backend/cutting/stack/engine.py:138-217`
- Modify: `backend/tests/dynamic_crosscut_rebalance_test.py`

**Interfaces:**
- Consumes: `rebalance_crosscut_strips_in_place()` from Task 1 and `_refresh_strip_pattern()`.
- Produces: `_rebalance_stack_cut_sources(inventory_strips, t0_strips, trim_loss) -> None`, which dynamically averages strip patterns before `_bundle_into_stacks()` stamps existing stack metadata.

- [ ] **Step 1: Add a failing bundling regression test**

Append a test that calls the not-yet-created engine orchestration helper on the
three-strip fixture, then calls `_bundle_into_stacks()`. Assert all three strips
have one `stack_group_id`, identical `stack_pattern_key`, and a machine pile or
gang contract representing all three members without exceeding four layers:

```python
from cutting.stack.t0_packer import _bundle_into_stacks
from cutting.stack.engine import _rebalance_stack_cut_sources

def test_rebalanced_stack_strips_bundle_as_one_three_member_take(self):
    strips = [
        strip("A", [760.0, 760.0, 760.0]),
        strip("B", [715.5, 715.5, 715.5]),
        strip("C", [715.5, 715.5, 715.5]),
    ]
    for index, row in enumerate(strips):
        row["t0_sheet_id"] = "T0-001"
        row["t0_strip_position"] = index * 79.2
    _rebalance_stack_cut_sources([], strips, trim_loss=5)
    _bundle_into_stacks(strips, pattern_prefix="TEST-")
    self.assertEqual(1, len({row["stack_group_id"] for row in strips}))
    self.assertTrue(all(row["stack_size"] == 3 for row in strips))
    self.assertTrue(all(1 <= row["stack_layers"] <= 4 for row in strips))
```

- [ ] **Step 2: Run the test and verify RED at the orchestration expectation**

Run:

```bash
python3 -m unittest backend.tests.dynamic_crosscut_rebalance_test.DynamicCrosscutRebalanceTests.test_rebalanced_stack_strips_bundle_as_one_three_member_take -v
```

Expected: import error for missing `_rebalance_stack_cut_sources`.

- [ ] **Step 3: Wire the adapter into `_run_color()`**

In `backend/cutting/stack/engine.py`:

1. Import `rebalance_crosscut_strips_in_place` and `_refresh_strip_pattern`.
2. Add `_rebalance_stack_cut_sources()` and have it rebalance `t0_strips` with a pool key of
   `(stack_context_key, strip_width, color, no_trim, usable_length)`. The
   existing `sheet_context` assignment keeps unrelated T0 groups isolated;
   dedicated stack-stretcher lanes retain their deliberate shared context.
3. In the same helper, rebalance inventory strips separately for each allocated `board_type`, with
   a pool key including target width, color, no-trim/usable length, `rip_from`,
   `source_stock_width`, and `source_stock_board_type`.
4. Call `_rebalance_stack_cut_sources(inventory_strips, t0_all_strips, trim_loss)`
   before `_finalize_t0_sheets()` and keep both existing
   `_bundle_into_stacks()` calls after rebalancing.

- [ ] **Step 4: Run focused tests and verify GREEN**

```bash
python3 -m unittest backend.tests.dynamic_crosscut_rebalance_test -v
python3 -m unittest backend.tests.efficient_t1_stack_rebalance_test -v
```

Expected: all focused tests pass and the efficient reference behavior remains unchanged.

- [ ] **Step 5: Commit stack-efficiency integration**

```bash
git add backend/cutting/stack/engine.py backend/tests/dynamic_crosscut_rebalance_test.py
git commit -m "feat: dynamically rebalance stack T1 takes"
```

---

### Task 3: Rebalance Vertical-Rip Lanes Inside a Single T0

**Files:**
- Modify: `backend/cutting/stack/vertical_rip.py:381-432,682-755,943-975`
- Modify: `backend/tests/dynamic_crosscut_rebalance_test.py`

**Interfaces:**
- Consumes: the Task 1 adapter with `_vertical_cross_length` as active cut length and `_vertical_lane_width` as the second identity dimension.
- Produces: `_rebalance_vertical_t0_sheet_lanes(sheets, color, trim_loss) -> list[dict]`, preserving sheet/lane objects and widths.

- [ ] **Step 1: Add the failing single-T0 vertical test**

Add a test using one packed sheet with two 1300 mm lanes:

```python
from cutting.stack.vertical_rip import _rebalance_vertical_t0_sheet_lanes

def test_vertical_rip_rebalances_lanes_inside_one_t0_sheet(self):
    lane_a = {
        "lane_width": 1300.0,
        "strip_width": 1300.0,
        "parts": [part("A490-1", 1300, 490), part("A490-2", 1300, 490), part("A200", 1300, 200)],
        "color": "WhiteBirch",
        "pattern_key": "1300|490+490+200",
    }
    lane_b = {
        "lane_width": 1300.0,
        "strip_width": 1300.0,
        "parts": [part(f"B200-{index}", 1300, 200) for index in range(5)],
        "color": "WhiteBirch",
        "pattern_key": "1300|200+200+200+200+200",
    }
    sheet = {"lanes": [lane_a, lane_b], "remaining_x": 0.0, "layout_orientation": "landscape_long_axis"}
    lane_ids = [id(lane) for lane in sheet["lanes"]]

    result = _rebalance_vertical_t0_sheet_lanes([sheet], "WhiteBirch", trim_loss=5)

    self.assertIs(result[0], sheet)
    self.assertEqual(lane_ids, [id(lane) for lane in result[0]["lanes"]])
    self.assertEqual(result[0]["lanes"][0]["pattern_key"], result[0]["lanes"][1]["pattern_key"])
    self.assertEqual([490.0, 200.0, 200.0, 200.0], [p["cut_width"] for p in result[0]["lanes"][0]["parts"]])
```

- [ ] **Step 2: Run the test and verify RED**

```bash
python3 -m unittest backend.tests.dynamic_crosscut_rebalance_test.DynamicCrosscutRebalanceTests.test_vertical_rip_rebalances_lanes_inside_one_t0_sheet -v
```

Expected: import error for missing `_rebalance_vertical_t0_sheet_lanes`.

- [ ] **Step 3: Implement and integrate the vertical sheet adapter**

In `vertical_rip.py`:

1. Add a refresh callback that recalculates `pattern_key`,
   `used_cross_length`, and `usable_cross_length` from the lane's current parts
   while preserving the lane object and all placement/source metadata.
2. Add `_rebalance_vertical_t0_sheet_lanes()` that loops over packed sheets and
   calls the Task 1 adapter on each sheet's `lanes`, grouping by lane width,
   color, and vertical orientation.
3. In `run_engine()`, call it immediately after
   `pack_vertical_t0_lanes(t0_lanes, trim_loss)` and before
   `rebalance_vertical_sheets_for_stacks()`.
4. Keep the existing inventory-lane and equal-rip multi-T0 rebalancers.

- [ ] **Step 4: Run vertical and focused regression tests**

```bash
python3 -m unittest backend.tests.dynamic_crosscut_rebalance_test -v
PYTHONPATH=backend python3 -c "from backend.tests import test_vertical_rip_stack as t; t.test_inventory_t1_lanes_dynamically_average_into_one_x2_take(); t.test_equal_rip_t0_sheets_dynamically_average_crosscuts_before_stack(); t.test_identical_landscape_sheets_stack_in_passes_of_four()"
```

Expected: all commands exit 0.

- [ ] **Step 5: Commit normal vertical-rip integration**

```bash
git add backend/cutting/stack/vertical_rip.py backend/tests/dynamic_crosscut_rebalance_test.py
git commit -m "feat: rebalance T1 takes inside one vertical T0"
```

---

### Task 4: Enable Dynamic 101.6 mm Dedicated-Stretcher Takes

**Files:**
- Modify: `backend/cutting/stack/vertical_rip.py:49-59,1005-1029`
- Modify: `backend/tests/dynamic_crosscut_rebalance_test.py`

**Interfaces:**
- Produces: `_rebalance_vertical_stretcher_strips(strips, color, trim_loss) -> list[dict]`.
- Side effect: refreshes portrait stretcher patterns in place and delegates stack metadata to `_bundle_into_stacks()`.

- [ ] **Step 1: Add a failing dedicated-stretcher test**

Append this finalized-style 101.6 mm one-T0 test:

```python
from cutting.stack.vertical_rip import _rebalance_vertical_stretcher_strips

def test_vertical_stretchers_rebalance_after_dedicated_t0_rip(self):
    strips = [
        strip("ST-A", [760.0, 760.0, 760.0], width=101.6, context="unused"),
        strip("ST-B", [715.5, 715.5, 715.5], width=101.6, context="unused"),
        strip("ST-C", [715.5, 715.5, 715.5], width=101.6, context="unused"),
    ]
    for index, row in enumerate(strips):
        row.update({
            "t0_sheet_id": "T0-STRETCHER-001",
            "t0_strip_position": index * 106.6,
            "stretcher_phase": True,
            "stretcher_stack_ignored": True,
        })
    original_objects = [id(row) for row in strips]
    original_positions = [row["t0_strip_position"] for row in strips]

    result = _rebalance_vertical_stretcher_strips(strips, "WhiteBirch", trim_loss=5)

    self.assertEqual(original_objects, [id(row) for row in result])
    self.assertEqual(original_positions, [row["t0_strip_position"] for row in result])
    self.assertEqual(1, len({row["pattern_key"] for row in result}))
    self.assertEqual(1, len({row["stack_group_id"] for row in result}))
    self.assertTrue(all(row["stack_size"] == 3 for row in result))
    self.assertTrue(all(1 <= row["stack_layers"] <= 4 for row in result))
    self.assertTrue(all(not row["stack_group_id"].startswith("VRS-STRETCHER-") for row in result))
```

- [ ] **Step 2: Run the new test and verify RED**

```bash
python3 -m unittest backend.tests.dynamic_crosscut_rebalance_test.DynamicCrosscutRebalanceTests.test_vertical_stretchers_rebalance_after_dedicated_t0_rip -v
```

Expected: import error for missing `_rebalance_vertical_stretcher_strips`.

- [ ] **Step 3: Implement and wire stretcher rebalancing**

In `vertical_rip.py`:

1. Import `_bundle_into_stacks`.
2. Add `_rebalance_vertical_stretcher_strips()` using portrait
   `_cut_length`/`_cut_width`, `BOARD_HEIGHT`, and a pool key containing
   `t0_sheet_id`, width, color, no-trim, and usable length.
3. After rebalancing, call `_bundle_into_stacks()` with a vertical-stretcher
   prefix.
4. Replace `_stamp_unstacked_stretcher_strips(dedicated_pack["t0_strips"], color)`
   with the new helper.
5. Leave `plan_sequential_stretcher_boards()` and all T0 sheet entries unchanged.

- [ ] **Step 4: Run all focused backend tests**

```bash
python3 -m unittest backend.tests.dynamic_crosscut_rebalance_test -v
python3 -m unittest backend.tests.efficient_t1_stack_rebalance_test -v
```

Expected: all tests pass.

- [ ] **Step 5: Commit dedicated-stretcher integration**

```bash
git add backend/cutting/stack/vertical_rip.py backend/tests/dynamic_crosscut_rebalance_test.py
git commit -m "feat: dynamically stack vertical stretcher takes"
```

---

### Task 5: Full Verification and Contract Review

**Files:**
- Verify: `backend/cutting/stack/crosscut_rebalance.py`
- Verify: `backend/cutting/stack/engine.py`
- Verify: `backend/cutting/stack/vertical_rip.py`
- Verify: `backend/tests/dynamic_crosscut_rebalance_test.py`

**Interfaces:**
- Confirms no schema, geometry, inventory, recovery, or maximum-stack regression.

- [ ] **Step 1: Run all standard-library backend tests**

```bash
python3 -m unittest discover -s backend/tests -p '*test.py' -v
```

Expected: all discovered tests pass.

- [ ] **Step 2: Run Python compilation**

```bash
python3 -m compileall backend scripts/setup_schema.py
```

Expected: exit 0 with no syntax errors.

- [ ] **Step 3: Run frontend lint and production build**

```bash
cd frontend
npm run lint
npm run build
```

Expected: both commands exit 0.

- [ ] **Step 4: Inspect invariants and diff hygiene**

```bash
git diff --check
git diff --stat HEAD~4..HEAD
git status --short
```

Confirm only the planned backend modules/tests changed, all stack quantities
remain capped at four, and no unrelated user files are staged or modified.

- [ ] **Step 5: Record final verification if cleanup changed files**

If verification required a cleanup edit, rerun the focused test module and
compileall, then commit only that cleanup:

```bash
git add backend/cutting/stack/crosscut_rebalance.py backend/cutting/stack/engine.py backend/cutting/stack/vertical_rip.py backend/tests/dynamic_crosscut_rebalance_test.py
git commit -m "test: verify dynamic T1 stacking contracts"
```
