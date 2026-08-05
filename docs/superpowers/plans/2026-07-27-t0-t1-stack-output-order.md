# T0 Output Order for T1 Stacking Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make every cutting algorithm rip T0 lanes in the reverse of the downstream T1 stack-cut priority so the first T1 stack is physically on top.

**Architecture:** Add a small pure TypeScript sequencing module that owns the two inverse comparators: T1 work sorts by highest stack first, while T0 source lanes sort in the exact inverse priority with non-production/recovery lanes first. `CutPlanTable.tsx` derives each T0 source lane's strongest downstream stack from its real boards, uses the T0 comparator before building primary-rip rows, and uses the T1 comparator for rendered `take` groups. Because all algorithms pass through `CutPlanTable`, the rule applies to `efficient`, `stack_efficiency`, `stack_stretcher`, and `vertical_rip_stack` without changing backend geometry.

**Tech Stack:** Next.js 16.2.3, React 19, TypeScript, Node.js built-in test runner.

## Global Constraints

- Apply the rule to `efficient`, `stack_efficiency`, and `vertical_rip_stack`; `stack_stretcher` inherits the stack path.
- Do not change backend T0 packing, strip coordinates, utilization, cut signatures, recovery quantities, or order JSON schema.
- Keep T1 maximum stack size at four and never merge different length-cut layouts.
- Higher T1 stack quantity runs first; equal priorities retain deterministic existing tie-breaks.
- T0 production lanes use the inverse priority; recovery or lanes without current-order T1 work come before production lanes.
- The same logic must work for portrait width-axis and landscape long-axis primary cuts.

---

### Task 1: Add the canonical inverse stack-order helper

**Files:**
- Create: `frontend/src/features/orders/detail/components/cutPlanSequence.ts`
- Create: `frontend/src/features/orders/detail/components/cutPlanSequence.test.mjs`

**Interfaces:**
- Produces: `StackOrderKey` with `width`, `stackQty`, `originalOrder`, and optional `hasWork`.
- Produces: `compareT1StackOrder(a: StackOrderKey, b: StackOrderKey): number`.
- Produces: `compareT0RipOrder(a: StackOrderKey, b: StackOrderKey): number`.
- Consumes: no React or application state; the module stays pure and independently testable.

- [ ] **Step 1: Write the failing sequencing tests**

Create `cutPlanSequence.test.mjs` with Node's test runner. Node.js 24 loads the TypeScript helper directly and the tests assert the confirmed example and stable edge cases:

```ts
import assert from "node:assert/strict";
import test from "node:test";
import { compareT0RipOrder, compareT1StackOrder } from "./cutPlanSequence.ts";

const sortT1 = (items) => [...items].sort(compareT1StackOrder).map((item) => item.width);
const sortT0 = (items) => [...items].sort(compareT0RipOrder).map((item) => item.width);

test("puts the three-layer 302.8 take first and rips it last from T0", () => {
  const items = [
    { width: 302.8, stackQty: 3, originalOrder: 0, hasWork: true },
    { width: 251.8, stackQty: 1, originalOrder: 1, hasWork: true },
  ];
  assert.deepEqual(sortT1(items), [302.8, 251.8]);
  assert.deepEqual(sortT0(items), [251.8, 302.8]);
});

test("uses inverse deterministic width order when stack quantities tie", () => {
  const items = [
    { width: 251.8, stackQty: 2, originalOrder: 0, hasWork: true },
    { width: 302.8, stackQty: 2, originalOrder: 1, hasWork: true },
  ];
  assert.deepEqual(sortT1(items), [251.8, 302.8]);
  assert.deepEqual(sortT0(items), [302.8, 251.8]);
});

test("rips recovery or unmatched lanes before production lanes", () => {
  const items = [
    { width: 302.8, stackQty: 4, originalOrder: 0, hasWork: true },
    { width: 101.6, stackQty: 0, originalOrder: 1, hasWork: false },
  ];
  assert.deepEqual(sortT0(items), [101.6, 302.8]);
});
```

- [ ] **Step 2: Run the tests and verify RED**

Run:

```bash
cd frontend
node --test src/features/orders/detail/components/cutPlanSequence.test.mjs
```

Expected: FAIL because `cutPlanSequence.ts` does not exist.

- [ ] **Step 3: Implement the minimal pure comparators**

Create `cutPlanSequence.ts`:

```ts
export interface StackOrderKey {
  width: number;
  stackQty: number;
  originalOrder: number;
  hasWork?: boolean;
}

export function compareT1StackOrder(a: StackOrderKey, b: StackOrderKey): number {
  return b.stackQty - a.stackQty
    || a.width - b.width
    || a.originalOrder - b.originalOrder;
}

export function compareT0RipOrder(a: StackOrderKey, b: StackOrderKey): number {
  const aHasWork = a.hasWork !== false;
  const bHasWork = b.hasWork !== false;
  if (aHasWork !== bHasWork) return aHasWork ? 1 : -1;
  if (!aHasWork) return a.originalOrder - b.originalOrder;
  return a.stackQty - b.stackQty
    || b.width - a.width
    || b.originalOrder - a.originalOrder;
}
```

- [ ] **Step 4: Run the focused tests and verify GREEN**

Run:

```bash
cd frontend
node --test src/features/orders/detail/components/cutPlanSequence.test.mjs
```

Expected: 3 tests pass, 0 fail.

- [ ] **Step 5: Commit the pure helper and tests**

```bash
git add frontend/src/features/orders/detail/components/cutPlanSequence.ts frontend/src/features/orders/detail/components/cutPlanSequence.test.mjs
git commit -m "test: define inverse T0 and T1 stack order"
```

### Task 2: Apply the canonical order to all cut-plan algorithms

**Files:**
- Modify: `frontend/src/features/orders/detail/components/CutPlanTable.tsx:531-625`
- Modify: `frontend/src/features/orders/detail/components/CutPlanTable.tsx:1173-1220`
- Modify: `frontend/src/features/orders/detail/components/cutOutputOrder.ts:83-127`

**Interfaces:**
- Consumes: `compareT0RipOrder` and `compareT1StackOrder` from Task 1.
- Produces: primary T0 rows ordered for physical top-of-pile handling.
- Produces: T1 `take` groups and finished-board output ordered highest stack first.

- [ ] **Step 1: Extend the failing test with realistic multiple-pass priority**

First extend the import to include `strongestStackQty`, then add a case proving a layout with a four-layer pass outranks a three-layer pass and is ripped last:

```ts
test("keeps the strongest capped stack at the top of T1 priority", () => {
  const layouts = [
    { width: 200, entries: [{ stackQty: 3 }], originalOrder: 0 },
    { width: 300, entries: [{ stackQty: 4 }, { stackQty: 2 }], originalOrder: 1 },
    { width: 400, entries: [{ stackQty: 1 }], originalOrder: 2 },
  ];
  const items = layouts.map((layout) => ({
    width: layout.width,
    stackQty: strongestStackQty(layout.entries),
    originalOrder: layout.originalOrder,
    hasWork: true,
  }));
  assert.deepEqual(sortT1(items), [300, 200, 400]);
  assert.deepEqual(sortT0(items), [400, 200, 300]);
});
```

The import must fail before the new helper is implemented, proving the RED state is caused by the missing behavior.

- [ ] **Step 2: Run the focused test and verify RED**

Run:

```bash
cd frontend
node --test src/features/orders/detail/components/cutPlanSequence.test.mjs
```

Expected: FAIL because `strongestStackQty` is not exported yet.

- [ ] **Step 3: Add a pure strongest-stack helper and integrate T0 rows**

Add to `cutPlanSequence.ts`:

```ts
export function strongestStackQty(entries: Array<{ stackQty: number }>): number {
  return Math.max(0, ...entries.map((entry) => entry.stackQty));
}
```

In `CutPlanTable.tsx`:

1. Import the three sequencing helpers.
2. For every `WidthGroup`, derive its downstream pattern stack quantities from `buildCutSections(group.boards, mergeStandardPool)` and use `strongestStackQty`.
3. Establish the existing T1 width tie order (ascending width) before assigning `originalOrder`, then sort a copied `widthGroups` array with `compareT0RipOrder` before assigning `rowNo` and constructing the primary T0 step.
4. Give groups with no boards `hasWork: false`, placing recovery/unmatched lanes before production lanes.
5. Leave leftover information rows appended after ordered production rows.

The adapter shape is:

```ts
const orderedWidthGroups = [...widthGroups]
  .sort((a, b) => a.width - b.width || a.rowNo - b.rowNo)
  .map((group, originalOrder) => {
    const stackEntries = buildCutSections(group.boards, mergeStandardPool)
      .flatMap((section) => section.patterns)
      .map((pattern) => ({ stackQty: capStackQty(pattern.boardCount) }));
    return {
      group,
      key: {
        width: group.width,
        stackQty: strongestStackQty(stackEntries),
        originalOrder,
        hasWork: group.boards.length > 0,
      },
    };
  })
  .sort((a, b) => compareT0RipOrder(a.key, b.key))
  .map(({ group }, index) => ({ ...group, rowNo: index + 1 }));
```

Use `orderedWidthGroups` for both the primary rip rows and downstream source-group iteration so the displayed operation and generated take association remain aligned. Keep recovered rows in their existing relative order while placing them before production lanes.

- [ ] **Step 4: Integrate T1 take ordering**

In `buildT1CutPlanGroups`, preserve exact layout grouping and four-layer chunking, then sort the finished groups with `compareT1StackOrder` using `strongestStackQty(group.entries)`. Retain the current width/longest-cut/order sort as the `originalOrder` tie-break.

In `cutOutputOrder.ts`, keep the existing width/first-length/order sort as the tie order, then apply `compareT1StackOrder` with `Math.min(MACHINE_MAX_STACK, layout.boards.length)`. This keeps the finished-board output list aligned with the visible T1 `take` sequence.

Do not change `cutLayoutSignature`, the grouping key, `passCount`, or the loop that caps entries at `MACHINE_MAX_STACK_QTY`.

- [ ] **Step 5: Run focused tests and verify GREEN**

Run:

```bash
cd frontend
node --test src/features/orders/detail/components/cutPlanSequence.test.mjs
```

Expected: 4 tests pass, 0 fail.

- [ ] **Step 6: Verify type and lint integration**

Run:

```bash
cd frontend
npm run lint
npm run build
```

Expected: both commands exit 0 with no TypeScript or ESLint errors.

- [ ] **Step 7: Run backend regression tests**

Run from the repository root:

```bash
python3 -m unittest discover -s backend/tests -p '*test.py'
python3 -m compileall backend scripts/setup_schema.py
```

Expected: all discovered tests pass and compileall exits 0. This confirms the frontend-only sequencing change did not require backend geometry changes.

- [ ] **Step 8: Inspect the final diff against the design**

Run:

```bash
git diff --check
git diff -- frontend/src/features/orders/detail/components/cutPlanSequence.ts frontend/src/features/orders/detail/components/cutPlanSequence.test.mjs frontend/src/features/orders/detail/components/CutPlanTable.tsx frontend/src/features/orders/detail/components/cutOutputOrder.ts
```

Confirm the diff changes only operation ordering and tests, with no packing, coordinates, utilization, or schema edits.

- [ ] **Step 9: Commit the integration**

```bash
git add frontend/src/features/orders/detail/components/cutPlanSequence.ts frontend/src/features/orders/detail/components/cutPlanSequence.test.mjs frontend/src/features/orders/detail/components/CutPlanTable.tsx frontend/src/features/orders/detail/components/cutOutputOrder.ts
git commit -m "fix: top-stack T1 lanes through T0 cut order"
```
