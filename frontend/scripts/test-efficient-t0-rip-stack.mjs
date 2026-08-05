import assert from "node:assert/strict";
import fs from "node:fs";

const source = fs.readFileSync(
  new URL("../src/features/orders/detail/components/CutPlanTable.tsx", import.meta.url),
  "utf8",
);

assert.match(source, /sharedT0RipGroups/, "Cut Plan must read Efficient shared T0 rip groups");
assert.match(source, /renderSharedT0RipGroup/, "Cut Plan must render the common stacked-rip phase");
assert.match(source, /T0→T1 开条顺序完全一致/, "Cut Plan must describe complete-pattern-only stacking");
assert.match(source, /rip_stack_stages/, "Cut Plan must preserve layered stack stages");
assert.match(source, /normalT0Workflow\.grouped/, "each stack group must be followed by its own sheet flows");
assert.match(source, /individual_rip_widths/, "each physical T0 must retain its individual rip flow");
assert.match(source, /block\.ripStackGroupId \? 1 : cappedSheetStack/, "post-stack sheet flows must run one physical sheet at a time");
assert.match(source, /lc\.afterSharedRip/, "individual flows must be labeled as branches after the shared rip");
assert.match(source, /lc\.afterSharedRip} · \{lc\.individualFlow} · \{lc\.stack} ×1/, "post-stack branch heading must say single-sheet ×1");

console.log("Efficient T0 Cut Plan: shared stack rip then individual sheet flows");
