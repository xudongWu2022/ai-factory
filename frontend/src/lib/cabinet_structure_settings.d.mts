export function normalizeCabinetStructure(value: unknown): "v1" | "v2";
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
