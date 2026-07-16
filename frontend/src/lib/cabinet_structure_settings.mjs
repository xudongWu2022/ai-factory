/**
 * Runtime-safe upload setting helpers shared by the browser code and the
 * Node regression check. Keep this module free of browser/Supabase imports.
 */
export function normalizeCabinetStructure(value) {
  return value === "v1" ? "v1" : "v2";
}

/**
 * Resolve the persisted structure metadata used by the order detail page.
 * Legacy results may not have any of these fields, so they intentionally use
 * v2 (the historical structure) as the safe default.
 */
export function resolveCabinetStructureMetadata(order, cutResult) {
  const raw = order?.cabinet_structure
    || cutResult?.cabinet_structure
    || cutResult?.summary?.cabinet_structure
    || cutResult?.upload_settings?.cabinet_structure;
  return normalizeCabinetStructure(raw);
}

export function buildSettingsPayload(settings) {
  return {
    cut_algorithm: settings.cutAlgorithm,
    cabinet_structure: normalizeCabinetStructure(settings.cabinetStructure),
    trim_loss_mm: settings.trimLossMm,
  };
}

/**
 * Detect only explicit PostgREST/SQL undefined-column errors.  Constraint or
 * value errors may mention a settings column (for example cabinet_structure)
 * and must be surfaced to the caller instead of silently falling back.
 */
export function isMissingOrderSettingsColumn(error) {
  const text = String(error?.message ?? error ?? "").toLowerCase();
  if (text.includes("pgrst204") || text.includes("column-not-found")) return true;
  if (text.includes("schema cache") && text.includes("column")) {
    return ["could not find", "not found", "does not exist"].some((phrase) => text.includes(phrase));
  }
  return /\bcolumn\b[^\n]*(?:does not exist|not found)/.test(text);
}
