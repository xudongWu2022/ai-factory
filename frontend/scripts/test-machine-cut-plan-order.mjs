import assert from "node:assert/strict";
import fs from "node:fs";

const source = fs.readFileSync(new URL("../src/features/orders/detail/components/MachineCutPlan.tsx", import.meta.url), "utf8");

const t0Phase = source.match(/data-print-phase=\{`A-\$\{grp\.engNo\}`\}[\s\S]*?className="([^"]+)"/);
const t1Phase = source.match(/data-print-phase=\{`B-\$\{grp\.engNo\}`\}[\s\S]*?className="([^"]+)"/);

assert.ok(t0Phase, "T0 phase should exist");
assert.ok(t1Phase, "T1 phase should exist");
assert.match(t0Phase[1], /\border-1\b/, "T0 phase must render first");
assert.match(t1Phase[1], /\border-2\b/, "T1 phase must render after T0");
assert.match(source, /const configuredTrim = .*config_trim_loss_mm/, "machine plan should read configured trim");
assert.match(source, /trim: sheet\.trim_loss \?\? configuredTrim/, "T0 machine input should use configured trim");
assert.doesNotMatch(source, /trim: 5,/, "T0 machine input must not hard-code trim");
assert.match(source, /const useCrossSheetT0Stack = false/, "T0 sheets should be displayed as separate engineering groups");
assert.match(source, /displayT0Sheets: sheet \? \[sheet\] : \[\]/, "each T0 sheet should own its display group");

console.log("Machine Cut Plan order: T0 → T1");
