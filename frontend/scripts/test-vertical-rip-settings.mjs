import assert from "node:assert/strict";
import fs from "node:fs";

const root = new URL("../src/", import.meta.url);
const read = (path) => fs.readFileSync(new URL(path, root), "utf8");
const actions = read("lib/order_actions.ts");
const modal = read("features/orders/components/CutSettingsModal.tsx");
const orders = read("app/orders/page.tsx");
const detail = read("features/orders/detail/OrderDetailPage.tsx");
const types = read("features/orders/detail/components/types.ts");
const i18n = read("lib/i18n.tsx");
const structureSettingsDeclaration = read("lib/cabinet_structure_settings.d.mts");

assert.ok(actions.includes("\"vertical_rip_stack\""));
assert.ok(actions.includes('VERTICAL_RIP_QUEUE_PROTOCOL = "vertical-rip-v1-ready"'));
assert.ok(actions.includes('status: isVerticalRip ? "processing" : "pending"'));
assert.ok(actions.includes("worker_protocol: VERTICAL_RIP_QUEUE_PROTOCOL"));
assert.ok(modal.includes('value: "vertical_rip_stack"'));
assert.ok(!modal.includes('value: "stack_stretcher"'));
assert.ok(modal.includes("orders.algorithm.verticalRipStack"));
assert.ok(orders.includes('algorithm === "vertical_rip_stack"'));
assert.ok(detail.includes('algorithm === "vertical_rip_stack"'));
assert.ok(types.includes("\"vertical_rip_stack\""));
assert.equal(
  (structureSettingsDeclaration.match(/"vertical_rip_stack"/g) ?? []).length,
  2,
  "cabinet structure settings declaration supports vertical rip for input and payload",
);
for (const label of [
  "Vertical Rip Stack Algorithm",
  "纵切叠切算法",
  "Algoritmo de corte longitudinal apilado",
]) assert.ok(i18n.includes(label));

console.log("Vertical rip selection: enabled");
