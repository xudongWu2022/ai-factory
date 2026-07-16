import {
  buildSettingsPayload,
  isMissingOrderSettingsColumn,
  normalizeCabinetStructure,
  normalizeToeKickHeight,
  resolveCabinetStructureMetadata,
} from "../src/lib/cabinet_structure_settings.mjs";

if (normalizeCabinetStructure(undefined) !== "v2") {
  throw new Error("Missing structure must normalize to v2");
}
if (normalizeCabinetStructure("invalid") !== "v2") {
  throw new Error("Invalid structure must normalize to v2");
}
if (normalizeCabinetStructure("v1") !== "v1") {
  throw new Error("v1 must be preserved");
}
if (normalizeToeKickHeight(undefined) !== 101.6 || normalizeToeKickHeight(0) !== 0) {
  throw new Error("Toe-kick height must default to 101.6mm and preserve zero");
}

if (resolveCabinetStructureMetadata(undefined, undefined) !== "v2") {
  throw new Error("Missing detail metadata must resolve to v2");
}
if (resolveCabinetStructureMetadata({ cabinet_structure: "legacy" }, {
  summary: { cabinet_structure: "invalid" },
}) !== "v2") {
  throw new Error("Invalid detail metadata must resolve to v2");
}
if (resolveCabinetStructureMetadata(undefined, {
  upload_settings: { cabinet_structure: "v1" },
}) !== "v1") {
  throw new Error("Exact v1 detail metadata must resolve to v1");
}

const payload = buildSettingsPayload({
  cutAlgorithm: "stack_efficiency",
  trimLossMm: 2,
  cabinetStructure: "v1",
  toeKickHeightMm: 101.6,
});
if (payload.cabinet_structure !== "v1") {
  throw new Error("Submit payload must serialize cabinet_structure");
}
if (payload.toe_kick_height_mm !== 101.6) {
  throw new Error("Submit payload must serialize toe_kick_height_mm");
}
if (payload.cut_algorithm !== "stack_efficiency" || payload.trim_loss_mm !== 2) {
  throw new Error("Submit payload must retain existing cut settings");
}

if (!isMissingOrderSettingsColumn({
  message: "PGRST204: Could not find the 'cabinet_structure' column of 'orders' in the schema cache",
})) {
  throw new Error("Schema-cache missing column error must allow fallback");
}
if (isMissingOrderSettingsColumn({
  message: "new row violates check constraint orders_cabinet_structure_check: cabinet_structure must be v1 or v2",
})) {
  throw new Error("Constraint errors must not trigger the legacy fallback");
}
if (isMissingOrderSettingsColumn({
  message: "invalid input syntax for type numeric in trim_loss_mm",
})) {
  throw new Error("Value errors must not trigger the legacy fallback");
}

console.log("cabinet structure settings regression checks passed");
