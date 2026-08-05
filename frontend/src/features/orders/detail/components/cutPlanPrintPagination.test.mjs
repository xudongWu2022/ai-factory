import assert from "node:assert/strict";
import test from "node:test";

import { sharedRipGroupPrintStyle } from "./cutPlanPrintPagination.ts";

test("starts every shared rip group after Cut 1 on a new printed page", () => {
  assert.equal(sharedRipGroupPrintStyle(0), undefined);
  assert.deepEqual(sharedRipGroupPrintStyle(1), {
    breakBefore: "page",
    pageBreakBefore: "always",
  });
  assert.deepEqual(sharedRipGroupPrintStyle(2), {
    breakBefore: "page",
    pageBreakBefore: "always",
  });
});
