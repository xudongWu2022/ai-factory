import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const source = readFileSync(resolve(root, "src/lib/order_actions.ts"), "utf8");

if (!source.includes('export type CabinetStructure = "v1" | "v2"')) {
  throw new Error("CabinetStructure type must support v1 and v2");
}
if (!source.includes('return value === "v1" ? "v1" : "v2"')) {
  throw new Error("Missing-value normalization must default to v2");
}
if (!source.includes('cabinet_structure: normalizeCabinetStructure(settings.cabinetStructure)')) {
  throw new Error("Submit payload must include cabinet_structure");
}
if (!source.includes('cabinetStructure: "v2"')) {
  throw new Error("Default upload settings must use v2");
}

console.log("cabinet structure settings regression checks passed");
