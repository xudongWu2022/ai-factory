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
  const ordered = sortByCutPlanOrder(
    items,
    ["B-3", "B-4", "B-5", "B-1"],
    (item) => item.ids,
  );
  assert.deepEqual(ordered.map((item) => item.label), ["three-layer", "one-layer"]);
});

test("ranks a preserved UI group by its earliest member in Cut Plan", () => {
  const groups = [
    { label: "T1-251.8", ids: ["B-1", "B-2"] },
    { label: "T1-302.8", ids: ["B-3", "B-4"] },
  ];
  const ordered = sortByCutPlanOrder(
    groups,
    ["B-4", "B-3", "B-1", "B-2"],
    (group) => group.ids,
  );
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
  assert.deepEqual(
    flattenCutPlanT1BoardOrder(groups),
    ["B-3", "B-4", "B-5", "B-1", "B-2"],
  );
});

test("preserves each board occurrence in the exact take-pass order", () => {
  const groups = [
    { entries: [{ boardIds: ["B-4", "B-3"] }, { boardIds: ["B-2"] }] },
    { entries: [{ boardIds: ["B-1"] }] },
  ];
  assert.deepEqual(
    flattenCutPlanT1BoardOrder(groups),
    ["B-4", "B-3", "B-2", "B-1"],
  );
});

test("keeps row-major render input in canonical order without changing item shape", () => {
  const cards = [
    { sheetId: "CUT-3", strips: [3] },
    { sheetId: "CUT-1", strips: [1] },
    { sheetId: "CUT-2", strips: [2] },
  ];
  const ordered = sortByCutPlanOrder(
    cards,
    ["CUT-1", "CUT-2", "CUT-3"],
    (card) => [card.sheetId],
  );
  assert.deepEqual(ordered, [cards[1], cards[2], cards[0]]);
  assert.deepEqual(ordered.map((card) => card.strips), [[1], [2], [3]]);
});
