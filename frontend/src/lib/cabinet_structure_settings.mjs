/**
 * Runtime-safe upload setting helpers shared by the browser code and the
 * Node regression check. Keep this module free of browser/Supabase imports.
 */
export function normalizeCabinetStructure(value) {
  return value === "v1" ? "v1" : "v2";
}

export function buildSettingsPayload(settings) {
  return {
    cut_algorithm: settings.cutAlgorithm,
    cabinet_structure: normalizeCabinetStructure(settings.cabinetStructure),
    trim_loss_mm: settings.trimLossMm,
  };
}
