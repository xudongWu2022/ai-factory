# Cutting Layout Cut Plan Order Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep the existing Cutting Layout UI unchanged while ordering its T0 cards and T1 stack leaders from the exact canonical sequence produced by Cut Plan.

**Architecture:** Extend Cut Plan's internal pattern/step data just enough to retain the board IDs belonging to each rendered T1 take, then expose one `getCutPlanLayoutOrder()` query containing ordered T0 sheet IDs and T1 board IDs. A small pure helper applies those canonical IDs to the existing grouped UI with stable legacy fallback and a forced-last stretcher predicate; `OrderDetailPage` changes only the arrays passed to its current JSX.

**Tech Stack:** Next.js 16.2.3, React 19.2.4, TypeScript 5, Node.js built-in test runner, ESLint 9.

## Global Constraints

- Preserve all current Cutting Layout sections, cards, dimensions, styles, interactions, and responsive breakpoints.
- Preserve row-major grid flow: left to right, then wrap to the next row.
- Cut Plan is the sole canonical ordering source; do not copy its stack-priority comparator into `OrderDetailPage`.
- Do not change backend packing, coordinates, utilization, stack grouping, maximum stack size four, pattern numbering, or saved result JSON.
- Apply the same path to `efficient`, `stack_efficiency`, and `vertical_rip_stack`; `stack_stretcher` inherits it and dedicated stretcher sheets stay last.
- Legacy/unmatched data follows ranked data and preserves its original relative order.

---

## File Structure

- Create `frontend/src/features/orders/detail/components/cuttingLayoutOrder.ts`: pure stable canonical-rank utilities used by the UI and Cut Plan query.
- Create `frontend/src/features/orders/detail/components/cuttingLayoutOrder.test.mjs`: Node tests for canonical rank, group rank, fallback stability, T1 take flattening, and stretcher-last behavior.
- Modify `frontend/src/features/orders/detail/components/CutPlanTable.tsx`: retain source board IDs in Cut Plan take data and expose one canonical layout-order query.
- Modify `frontend/src/features/orders/detail/OrderDetailPage.tsx`: sort existing T1 groups/leaders and T0 sheet entries before rendering, without changing the rendered components or CSS classes.

### Task 1: Pure canonical layout ordering

**Files:**
- Create: `frontend/src/features/orders/detail/components/cuttingLayoutOrder.ts`
- Create: `frontend/src/features/orders/detail/components/cuttingLayoutOrder.test.mjs`

**Interfaces:**
- Consumes: ordered string IDs supplied by Cut Plan and arbitrary existing UI items.
- Produces: `CutPlanT1OrderGroup`, `CuttingLayoutOrder`, `flattenCutPlanT1BoardOrder(groups)`, and `sortByCutPlanOrder(items, canonicalIds, getIds, forceLast?)`.

- [ ] **Step 1: Write failing tests for the observable ordering contract**

Create `cuttingLayoutOrder.test.mjs`:

```js
import assert from "node:assert/strict";
import test from "node:test";

import {
  flattenCutPlanT1BoardOrder,
  sortByCutPlanOrder,
} from "./cuttingLayoutOrder.ts";

test("orders visible layout items by the IDs emitted from Cut Plan", () => {
  const items = [
    { label: "one-layer", ids: ["B-1"] },
    { label: "three-layer", ids: ["B-3", "B-4", "B-5"] },
  ];
  const ordered = sortByCutPlanOrder(items, ["B-3", "B-4", "B-5", "B-1"], (item) => item.ids);
  assert.deepEqual(ordered.map((item) => item.label), ["three-layer", "one-layer"]);
});

test("ranks a preserved UI group by its earliest member in Cut Plan", () => {
  const groups = [
    { label: "T1-251.8", ids: ["B-1", "B-2"] },
    { label: "T1-302.8", ids: ["B-3", "B-4"] },
  ];
  const ordered = sortByCutPlanOrder(groups, ["B-4", "B-3", "B-1", "B-2"], (group) => group.ids);
  assert.deepEqual(ordered.map((group) => group.label), ["T1-302.8", "T1-251.8"]);
});

test("keeps unmatched legacy items stable after matched items", () => {
  const items = [{ id: "legacy-a" }, { id: "ranked" }, { id: "legacy-b" }];
  const ordered = sortByCutPlanOrder(items, ["ranked"], (item) => [item.id]);
  assert.deepEqual(ordered.map((item) => item.id), ["ranked", "legacy-a", "legacy-b"]);
});

test("keeps dedicated stretcher sheets after normal sheets", () => {
  const items = [
    { id: "STRETCHER", stretcher: true },
    { id: "NORMAL-2", stretcher: false },
    { id: "NORMAL-1", stretcher: false },
  ];
  const ordered = sortByCutPlanOrder(
    items,
    ["STRETCHER", "NORMAL-1", "NORMAL-2"],
    (item) => [item.id],
    (item) => item.stretcher,
  );
  assert.deepEqual(ordered.map((item) => item.id), ["NORMAL-1", "NORMAL-2", "STRETCHER"]);
});

test("flattens Cut Plan take passes without inventing a second priority rule", () => {
  const groups = [
    { entries: [{ boardIds: ["B-3", "B-4", "B-5"] }] },
    { entries: [{ boardIds: ["B-1"] }, { boardIds: ["B-2"] }] },
  ];
  assert.deepEqual(flattenCutPlanT1BoardOrder(groups), ["B-3", "B-4", "B-5", "B-1", "B-2"]);
});
```

These tests catch ignoring canonical rank, ranking a group by input order instead of its earliest planned member, placing legacy data before ranked data, allowing a stretcher sheet to follow numeric rank, and re-sorting T1 passes independently.

- [ ] **Step 2: Run the new test and verify RED**

Run from `frontend/`:

```bash
node --test src/features/orders/detail/components/cuttingLayoutOrder.test.mjs
```

Expected: FAIL with `ERR_MODULE_NOT_FOUND` for `cuttingLayoutOrder.ts`.

- [ ] **Step 3: Implement the minimal pure helper**

Create `cuttingLayoutOrder.ts`:

```ts
export interface CutPlanT1OrderGroup {
  entries: Array<{ boardIds: string[] }>;
}

export interface CuttingLayoutOrder {
  t0SheetIds: string[];
  t1BoardIds: string[];
}

export function flattenCutPlanT1BoardOrder(groups: CutPlanT1OrderGroup[]): string[] {
  return groups.flatMap((group) => group.entries.flatMap((entry) => entry.boardIds));
}

export function sortByCutPlanOrder<T>(
  items: T[],
  canonicalIds: string[],
  getIds: (item: T) => string[],
  forceLast: (item: T) => boolean = () => false,
): T[] {
  const rank = new Map(canonicalIds.map((id, index) => [id, index]));
  return items
    .map((item, originalOrder) => {
      const ranks = getIds(item)
        .map((id) => rank.get(id))
        .filter((value): value is number => value !== undefined);
      return {
        item,
        originalOrder,
        forceLast: forceLast(item),
        rank: ranks.length > 0 ? Math.min(...ranks) : Number.POSITIVE_INFINITY,
      };
    })
    .sort((a, b) => Number(a.forceLast) - Number(b.forceLast)
      || a.rank - b.rank
      || a.originalOrder - b.originalOrder)
    .map(({ item }) => item);
}
```

- [ ] **Step 4: Run the helper test and verify GREEN**

Run the same Node command. Expected: 5 tests pass, 0 fail.

- [ ] **Step 5: Commit the pure ordering unit**

```bash
git add frontend/src/features/orders/detail/components/cuttingLayoutOrder.ts frontend/src/features/orders/detail/components/cuttingLayoutOrder.test.mjs
git commit -m "test: define cut plan layout ordering"
```

### Task 2: Export exact Cut Plan sheet and take membership

**Files:**
- Modify: `frontend/src/features/orders/detail/components/CutPlanTable.tsx:78-170,1040-1545`
- Use: `frontend/src/features/orders/detail/components/cuttingLayoutOrder.ts`

**Interfaces:**
- Consumes: existing `buildPlanBlocks()`, `buildT1CutPlanGroups()`, `CutPlanPattern`, and `Board.board_id`.
- Produces: `getCutPlanLayoutOrder(boards: Board[], cutResult?: CutResult | null): CuttingLayoutOrder`; `getCutPlanT0SheetOrder()` delegates to it.

- [ ] **Step 1: Extend the fixture before Cut Plan wiring**

Add to `cuttingLayoutOrder.test.mjs`:

```js
test("preserves each board occurrence in the exact take-pass order", () => {
  const groups = [
    { entries: [{ boardIds: ["B-4", "B-3"] }, { boardIds: ["B-2"] }] },
    { entries: [{ boardIds: ["B-1"] }] },
  ];
  assert.deepEqual(flattenCutPlanT1BoardOrder(groups), ["B-4", "B-3", "B-2", "B-1"]);
});
```

- [ ] **Step 2: Run the focused test as a characterization checkpoint**

Run the helper test. Expected: 6 tests pass. This locks the flattening contract before real Cut Plan data is wired into it.

- [ ] **Step 3: Retain source board IDs while Cut Plan builds take passes**

In `CutPlanTable.tsx`:

1. Import `CuttingLayoutOrder` and `flattenCutPlanT1BoardOrder` from `./cuttingLayoutOrder`.
2. Add `boards: Board[]` to `CutPlanPattern`.
3. Add optional `sourceBoardIds?: string[]` to `CutPlanStep`.
4. Add `boardIds: string[]` to every `T1CutPlanGroup.entries` item.
5. In `buildCutSections()`, store the exact `boardsOfPattern.slice(i, i + MACHINE_MAX_STACK_QTY)` in each `CutPlanPattern`.
6. When creating T1-to-T2 steps for raw and stock patterns, set:

```ts
sourceBoardIds: pattern.boards.map((board) => board.board_id),
```

7. In `buildT1CutPlanGroups()`, extend each layout accumulator with `boardIds: string[]`, append `step.sourceBoardIds || []`, and split `layout.boardIds` with the same pass offsets used for `stackQty`:

```ts
boardIds: layout.boardIds.slice(passIdx * MACHINE_MAX_STACK_QTY, (passIdx + 1) * MACHINE_MAX_STACK_QTY),
```

Do not use board IDs to change any Cut Plan comparator or rendered content.

- [ ] **Step 4: Expose the canonical query and keep the existing T0 API compatible**

Add `getCutPlanLayoutOrder()`:

```ts
export function getCutPlanLayoutOrder(
  boards: Board[],
  cutResult?: CutResult | null,
): CuttingLayoutOrder {
  const t0Sheets = resolveCutPlanT0Sheets(boards, cutResult);
  const isVerticalRip = isVerticalRipResult(cutResult);
  const { rawBlocks, stockBlocks } = buildPlanBlocks({
    boards,
    cutResult,
    localeKey: "en",
    lc: copy.en,
    isVerticalRip,
    mergeStandardPool: isStackEfficiencyResult(cutResult),
    t0Sheets,
  });
  const t1Groups = buildT1CutPlanGroups(stockBlocks, copy.en, isVerticalRip);
  return {
    t0SheetIds: rawBlocks.map((block) => block.sheetId).filter((sheetId): sheetId is string => !!sheetId),
    t1BoardIds: flattenCutPlanT1BoardOrder(t1Groups),
  };
}
```

Replace `getCutPlanT0SheetOrder()` body with:

```ts
return getCutPlanLayoutOrder(boards, cutResult).t0SheetIds;
```

- [ ] **Step 5: Verify plan membership types and production compilation**

Run from `frontend/`:

```bash
node --test src/features/orders/detail/components/cuttingLayoutOrder.test.mjs src/features/orders/detail/components/cutPlanSequence.test.mjs
npx eslint src/features/orders/detail/components/CutPlanTable.tsx src/features/orders/detail/components/cuttingLayoutOrder.ts
npm run build
```

Expected: all Node tests pass, ESLint has no errors, and the build exits 0.

- [ ] **Step 6: Commit Cut Plan membership export**

```bash
git add frontend/src/features/orders/detail/components/CutPlanTable.tsx frontend/src/features/orders/detail/components/cuttingLayoutOrder.test.mjs
git commit -m "feat: expose canonical cut plan layout order"
```

### Task 3: Feed canonical order into unchanged Cutting Layout UI

**Files:**
- Modify: `frontend/src/features/orders/detail/OrderDetailPage.tsx:20-280,639-890`
- Use: `frontend/src/features/orders/detail/components/cuttingLayoutOrder.ts`
- Use: `frontend/src/features/orders/detail/components/CutPlanTable.tsx`

**Interfaces:**
- Consumes: `getCutPlanLayoutOrder()` and `sortByCutPlanOrder()` from Tasks 1-2.
- Produces: existing Cutting Layout JSX rendered in plan order with no component or CSS changes.

- [ ] **Step 1: Add a render-input ordering mutation test**

Add:

```js
test("keeps row-major render input in canonical order without changing item shape", () => {
  const cards = [
    { sheetId: "CUT-3", strips: [3] },
    { sheetId: "CUT-1", strips: [1] },
    { sheetId: "CUT-2", strips: [2] },
  ];
  const ordered = sortByCutPlanOrder(cards, ["CUT-1", "CUT-2", "CUT-3"], (card) => [card.sheetId]);
  assert.deepEqual(ordered, [cards[1], cards[2], cards[0]]);
  assert.deepEqual(ordered.map((card) => card.strips), [[1], [2], [3]]);
});
```

Temporarily reverse the expected card references and verify this test fails, then restore the literal above and verify it passes. This mutation check proves the assertion detects reversed render input.

- [ ] **Step 2: Compute plan order once in `OrderDetailPage`**

Import the query and pure sorter, then add a top-level hook near `selectedCutResult`:

```ts
const cuttingLayoutOrder = useMemo(
  () => getCutPlanLayoutOrder(boards, selectedCutResult),
  [boards, selectedCutResult],
);
```

Do not add hooks inside the conditional layout-rendering IIFE.

- [ ] **Step 3: Sort T1 groups and visible leaders by plan membership**

After `t1Entries` is built, rank intact UI groups by their earliest planned board. Within `renderGroup`, replace the independent stack/pattern comparator with the same canonical IDs:

```ts
const orderedT1Entries = sortByCutPlanOrder(
  t1Entries,
  cuttingLayoutOrder.t1BoardIds,
  ([, indices]) => indices.map((index) => boards[index].board_id),
);

const leaders = sortByCutPlanOrder(
  indices.filter((idx) => stackGroups.lookup[idx]?.isLeader),
  cuttingLayoutOrder.t1BoardIds,
  (idx) => [boards[idx].board_id],
);
```

Render `orderedT1Entries.map(renderGroup)` in the unchanged T1 container.

- [ ] **Step 4: Sort T0 sheet cards and force dedicated stretchers last**

Create a set of sheet IDs whose plan rows have `stretcher_board: true`, then order the existing entries:

```ts
const orderedT0SheetGroups = sortByCutPlanOrder(
  Object.entries(t0SheetGroups),
  cuttingLayoutOrder.t0SheetIds,
  ([sheetId]) => [sheetId],
  ([sheetId]) => stretcherSheetIds.has(sheetId),
);
```

Map `orderedT0SheetGroups` through the exact existing `T0SheetCard` JSX. Do not change grid classes or per-sheet `t0_sheet_index` sorting.

- [ ] **Step 5: Run focused tests and lint the UI wiring**

Run from `frontend/`:

```bash
node --test src/features/orders/detail/components/cuttingLayoutOrder.test.mjs src/features/orders/detail/components/cutPlanSequence.test.mjs
npx eslint src/features/orders/detail/OrderDetailPage.tsx src/features/orders/detail/components/CutPlanTable.tsx src/features/orders/detail/components/cuttingLayoutOrder.ts
```

Expected: all Node tests pass and ESLint reports no errors.

- [ ] **Step 6: Commit UI ordering integration**

```bash
git add frontend/src/features/orders/detail/OrderDetailPage.tsx frontend/src/features/orders/detail/components/cuttingLayoutOrder.test.mjs
git commit -m "feat: order cutting layout from cut plan"
```

### Task 4: Full verification and requirement audit

**Files:**
- Verify only; no planned production edits.

**Interfaces:**
- Consumes: completed Tasks 1-3.
- Produces: fresh evidence for the three-algorithm behavior and unchanged build quality.

- [ ] **Step 1: Run all focused component tests**

From `frontend/` run:

```bash
node --test src/features/orders/detail/components/*.test.mjs
```

Expected: every component Node test passes with 0 failures.

- [ ] **Step 2: Run repository frontend lint**

```bash
npm run lint
```

Expected: exit 0 and no ESLint errors.

- [ ] **Step 3: Run the production build**

```bash
npm run build
```

Expected: Next.js production build exits 0.

- [ ] **Step 4: Audit the final diff against the approved design**

From the repository root run:

```bash
git diff -- frontend/src/features/orders/detail/components/cuttingLayoutOrder.ts frontend/src/features/orders/detail/components/cuttingLayoutOrder.test.mjs frontend/src/features/orders/detail/components/CutPlanTable.tsx frontend/src/features/orders/detail/OrderDetailPage.tsx
git status --short
```

Confirm that all algorithms call the same query, no backend/schema changed, T1 flex-wrap and T0 grid classes are unchanged, T0 coordinate sorting remains intact, stretchers are last, and unmatched items retain input order.

- [ ] **Step 5: Report exact verification evidence**

Report the focused test count, lint exit status, build exit status, changed files, and any pre-existing warnings separately from implementation failures.
