import assert from "node:assert/strict";
import fs from "node:fs";

const source = fs.readFileSync(
  new URL("../src/features/orders/detail/components/CutPlanTable.tsx", import.meta.url),
  "utf8"
);

assert.match(source, /const MACHINE_MAX_STACK_QTY = 4/, "machine max stack must be 4");
assert.match(source, /function capStackQty/, "capStackQty should exist");
assert.match(source, /function pileStackQty/, "pileStackQty should prefer stack_layers");
assert.match(source, /passCount/, "multi-pass T1 takes should track passCount");
assert.match(source, /secondaryWidthRipSteps/, "second width rip must surface in text plan");
assert.match(source, /primaryRipSizeHeader/, "primary rip size header should switch W/L");
assert.match(source, /crossCutSizeHeader/, "cross-cut size header should switch W/L");
assert.doesNotMatch(source, /WorkerManual/, "Worker Manual should be removed");
assert.doesNotMatch(source, /workerManualCopy/, "Worker Manual copy should be removed");
assert.match(source, /config_trim_loss_mm/, "cut plan should read configured trim");
assert.match(
  source,
  /typeof sheet\.trim_loss === "number" \? sheet\.trim_loss : globalTrim/,
  "T0 sheet trim should prefer sheet.trim_loss then configured trim"
);
assert.doesNotMatch(
  source,
  /trim:\s*5\s*,/,
  "plan trim must not hard-code 5 in object literals"
);

console.log("Text cut plan: max stack 4, pass labels, width rip, no Worker Manual");
