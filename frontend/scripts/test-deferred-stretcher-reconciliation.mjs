import assert from "node:assert/strict";
import fs from "node:fs";

const reconciliation = fs.readFileSync(
  new URL("../src/features/orders/detail/components/CabinetReconciliation.tsx", import.meta.url),
  "utf8"
);

assert.ok(reconciliation.includes("unmatched_parts"));
assert.ok(reconciliation.includes("deferredUncutPartIds"));
assert.ok(reconciliation.includes("entry.count - deferredUncutCount"));

console.log("Deferred stretcher reconciliation: enabled");
