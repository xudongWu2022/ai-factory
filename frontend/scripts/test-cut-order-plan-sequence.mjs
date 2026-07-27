import assert from "node:assert/strict";
import fs from "node:fs";

const cutPlan = fs.readFileSync(
  new URL("../src/features/orders/detail/components/CutPlanTable.tsx", import.meta.url),
  "utf8"
);
const cutOrder = fs.readFileSync(
  new URL("../src/features/orders/detail/components/cutOutputOrder.ts", import.meta.url),
  "utf8"
);

assert.match(
  cutPlan,
  /export function getCutPlanT0SheetOrder/,
  "Cut Plan must expose its canonical T0 Cut numbering order"
);
assert.match(
  cutOrder,
  /import \{ getCutPlanT0SheetOrder \} from "\.\/CutPlanTable"/,
  "Cut Order must consume Cut Plan's T0 Cut numbering order"
);
assert.match(
  cutOrder,
  /const cutPlanSheetOrder = new Map\(/,
  "Cut Order must index the canonical Cut Plan sequence"
);
assert.match(
  cutOrder,
  /return cutPlanOrderA - cutPlanOrderB/,
  "Cut Order must order T0 sheets by the canonical Cut Plan sequence"
);

console.log("Cut Order: T0 Cut numbering follows Cut Plan");
