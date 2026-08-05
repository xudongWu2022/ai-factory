import assert from "node:assert/strict";
import test from "node:test";

import { buildChainedEndTrimTakes } from "./cutPlanEndTrim.ts";

test("continues a 876.3 lane with take 285.8 stacked two high", () => {
  const takes = buildChainedEndTrimTakes([
    { sourceWidth: 285.8, targetLength: 608.6, pieces: 2 },
  ]);

  assert.deepEqual(takes, [{
    key: "285.800|608.600|0",
    sourceWidth: 285.8,
    targetLength: 608.6,
    stackQty: 2,
    passIndex: 0,
    passCount: 1,
    components: [],
  }]);
});

test("combines identical short strips from stacked parent lanes", () => {
  const takes = buildChainedEndTrimTakes([
    { sourceWidth: 285.8, targetLength: 608.6, pieces: 2 },
    { sourceWidth: 285.8, targetLength: 608.6, pieces: 2 },
  ]);

  assert.equal(takes.length, 1);
  assert.equal(takes[0].stackQty, 4);
});

test("splits chained takes at the four-strip machine limit", () => {
  const takes = buildChainedEndTrimTakes([
    { sourceWidth: 224, targetLength: 285.8, pieces: 6 },
  ]);

  assert.deepEqual(
    takes.map(({ stackQty, passIndex, passCount }) => ({ stackQty, passIndex, passCount })),
    [
      { stackQty: 4, passIndex: 0, passCount: 2 },
      { stackQty: 2, passIndex: 1, passCount: 2 },
    ],
  );
});

test("does not stack strips going to different final lengths", () => {
  const takes = buildChainedEndTrimTakes([
    { sourceWidth: 285.8, targetLength: 608.6, pieces: 1 },
    { sourceWidth: 285.8, targetLength: 548.2, pieces: 1 },
  ]);

  assert.deepEqual(takes.map((take) => [take.sourceWidth, take.targetLength, take.stackQty]), [
    [285.8, 608.6, 1],
    [285.8, 548.2, 1],
  ]);
});
