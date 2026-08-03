import assert from "node:assert/strict";
import test from "node:test";

import {
  countBladeActionsInGroups,
  countBladeActionsInRows,
  countBladeActionsInSteps,
  countSharedRipBladeActions,
} from "./cutPlanBladeActions.ts";

test("counts Pieces as blade actions and ignores leftover rows", () => {
  assert.equal(countBladeActionsInRows([
    { pieces: 2 },
    { pieces: 3 },
    { pieces: 9, isLeftover: true },
  ]), 5);
});

test("counts each stacked pass once without multiplying by its stack quantity", () => {
  const groups = [{
    entries: [
      { stackQty: 4, rows: [{ pieces: 2 }] },
      { stackQty: 2, rows: [{ pieces: 2 }] },
    ],
  }];

  assert.equal(countBladeActionsInGroups(groups), 4);
});

test("counts the chained end trims that follow a width cut", () => {
  // A Full Sheet Stack take whose short strips each need a final end trim.
  // The trims are separate stacked passes on the saw, not free.
  const groups = [{
    entries: [{
      stackQty: 4,
      rows: [{ pieces: 2 }],
      chainedTakes: [
        { rows: [{ pieces: 1 }] },
        { rows: [{ pieces: 1 }] },
      ],
    }],
  }];

  assert.equal(countBladeActionsInGroups(groups), 4);
  // Entries without follow-up trims keep their previous count.
  assert.equal(countBladeActionsInGroups([{ entries: [{ rows: [{ pieces: 2 }] }] }]), 2);
});

test("includes width, recovery, and shared-rip operations", () => {
  assert.equal(countBladeActionsInSteps([
    { rows: [{ pieces: 2 }] },
    { rows: [{ pieces: 1 }, { pieces: 1, isLeftover: true }] },
  ]), 3);
  assert.equal(countSharedRipBladeActions([
    { shared_rip_widths: [303.8, 303.8, 608.6] },
    { shared_rip_widths: [100.6] },
  ]), 4);
});
