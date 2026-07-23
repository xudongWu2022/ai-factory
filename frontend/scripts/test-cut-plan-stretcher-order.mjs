import assert from "node:assert/strict";
import fs from "node:fs";

const table = fs.readFileSync(
  new URL("../src/features/orders/detail/components/CutPlanTable.tsx", import.meta.url),
  "utf8"
);

assert.match(table, /stretcherBoard:\s*!!sheet\.stretcher_board/, "raw blocks mark stretcher sheets");
assert.match(
  table,
  /if \(!!a\.stretcherBoard !== !!b\.stretcherBoard\) return a\.stretcherBoard \? 1 : -1/,
  "stretcher raw blocks sort after normal T0"
);
assert.match(table, /const stretcherT0Batches/, "stretcher batches are split out");
assert.match(
  table,
  /stretcherT0Batches\.map\(\(batch, index\) =>\s*renderT0Batch\(batch, normalT0Batches\.length \+ index\)/,
  "stretcher boards render as the final cutting steps"
);
const normalIdx = table.indexOf("normalT0Batches.map");
const stockIdx = table.indexOf("stockWidthSteps.length");
const stretcherIdx = table.indexOf("stretcherT0Batches.map");
const wasteIdx = table.indexOf("lc.wasteSectionTitle");
assert.ok(normalIdx > 0 && stockIdx > normalIdx, "normal T0 before stock");
assert.ok(stretcherIdx > stockIdx, "stretcher after stock section");
assert.ok(wasteIdx > stretcherIdx, "waste summary after stretcher cuts");

console.log("Cut plan stretcher order: dedicated boards last");
