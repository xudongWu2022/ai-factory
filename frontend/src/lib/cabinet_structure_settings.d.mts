export function normalizeCabinetStructure(value: unknown): "v1" | "v2";
export function resolveCabinetStructureMetadata(
  order: { cabinet_structure?: unknown } | null | undefined,
  cutResult: {
    cabinet_structure?: unknown;
    summary?: { cabinet_structure?: unknown } | null;
    upload_settings?: { cabinet_structure?: unknown } | null;
  } | null | undefined,
): "v1" | "v2";
export function buildSettingsPayload(settings: {
  cutAlgorithm: "efficient" | "stack_efficiency";
  cutMode?: "inventory_first" | "t0_start";
  trimLossMm: number;
  cabinetStructure?: unknown;
}): {
  cut_algorithm: "efficient" | "stack_efficiency";
  cabinet_structure: "v1" | "v2";
  trim_loss_mm: number;
};
export function isMissingOrderSettingsColumn(error: unknown): boolean;
