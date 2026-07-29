import assert from "node:assert/strict";
import test from "node:test";

import {
  compareT0RipOrder,
  compareT1StackOrder,
  strongestStackQty,
} from "./cutPlanSequence.ts";

const sortT1 = (items) => [...items].sort(compareT1StackOrder).map((item) => item.width);
const sortT0 = (items) => [...items].sort(compareT0RipOrder).map((item) => item.width);

test("puts the three-layer 302.8 take first and rips it last from T0", () => {
  const items = [
    { width: 302.8, stackQty: 3, originalOrder: 1, hasWork: true },
    { width: 251.8, stackQty: 1, originalOrder: 0, hasWork: true },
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

test("rips recovery and unmatched lanes before production without reordering them", () => {
  const items = [
    { width: 302.8, stackQty: 4, originalOrder: 2, hasWork: true },
    { width: 100.6, stackQty: 0, originalOrder: 0, hasWork: false },
    { width: 608.6, stackQty: 0, originalOrder: 1, hasWork: false },
  ];

  assert.deepEqual(sortT0(items), [100.6, 608.6, 302.8]);
});

test("uses the strongest capped pass when a layout needs multiple stack passes", () => {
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
