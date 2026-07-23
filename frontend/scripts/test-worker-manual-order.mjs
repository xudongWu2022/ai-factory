import assert from "node:assert/strict";
import fs from "node:fs";

// MachineCutPlan.tsx was removed in c8c771f; WorkerManual in CutPlanTable is the live path.
const source = fs.readFileSync(
  new URL("../src/features/orders/detail/components/CutPlanTable.tsx", import.meta.url),
  "utf8"
);

const sectionsBlock = source.match(
  /const sections: WorkerManualSection\[] = \[([\s\S]*?)\]\.filter/
);
assert.ok(sectionsBlock, "WorkerManual sections definition should exist");

const t1Idx = sectionsBlock[1].indexOf('key: "t1"');
const t0Idx = sectionsBlock[1].indexOf('key: "t0"');
assert.ok(t1Idx >= 0 && t0Idx >= 0, "T1 and T0 sections should both exist");
assert.ok(t1Idx < t0Idx, "Worker manual should render inventory/T1 before raw/T0");

assert.match(source, /config_trim_loss_mm/, "cut plan should read configured trim");
assert.match(
  source,
  /typeof sheet\.trim_loss === "number" \? sheet\.trim_loss : globalTrim/,
  "T0 sheet trim should prefer sheet.trim_loss then configured trim"
);
assert.doesNotMatch(
  source,
  /trim:\s*5\s*,/,
  "machine/plan trim must not hard-code 5 in object literals"
);

console.log("Worker manual order: T1 → T0; trim from config");
