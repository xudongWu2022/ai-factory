import assert from "node:assert/strict";
import fs from "node:fs";

const root = new URL("../src/", import.meta.url);
const read = (path) => fs.readFileSync(new URL(path, root), "utf8");

const actions = read("lib/order_actions.ts");
const modal = read("features/orders/components/CutSettingsModal.tsx");
const cutPlan = read("features/orders/detail/components/CutPlanTable.tsx");
const cutOrder = read("features/orders/detail/components/cutOutputOrder.ts");

assert.ok(actions.includes(
  'VERTICAL_RIP_ALGORITHMS = ["full_sheet_stack", "vertical_rip_stack"]',
));
assert.ok(modal.includes('value: "full_sheet_stack"'));
assert.match(
  modal,
  /const usesEfficientTrim = settings\.cutAlgorithm === "efficient";/,
  "Full Sheet Stack must retain the configurable Vertical Rip trim loss",
);
assert.ok(cutPlan.includes("isVerticalRipAlgorithm("));
assert.ok(cutOrder.includes("isVerticalRipAlgorithm("));

console.log("Full Sheet Stack: material-optimized Vertical Rip UI contract enabled");
