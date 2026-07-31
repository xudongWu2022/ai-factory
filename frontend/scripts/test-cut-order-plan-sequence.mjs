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
  /import \{ getCutPlanLayoutOrder \} from "\.\/CutPlanTable"/,
  "Cut Order must consume Cut Plan's canonical layout order"
);
assert.match(
  cutOrder,
  /const cutPlanLayoutOrder = getCutPlanLayoutOrder/,
  "Cut Order must resolve the canonical Cut Plan layout once"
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
assert.match(
  cutOrder,
  /cutPlanLayoutOrder\.t0BoardIds/,
  "Cut Order must align T0 board output with Cut Plan steps"
);
assert.match(
  cutOrder,
  /cutPlanLayoutOrder\.t1BoardIds/,
  "Cut Order must align T1 board output with Cut Plan takes"
);

console.log("Cut Order: T0 Cut numbering follows Cut Plan");
