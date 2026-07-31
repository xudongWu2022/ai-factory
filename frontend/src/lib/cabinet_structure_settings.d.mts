export function normalizeCabinetStructure(value: unknown): "v1" | "v2";
export const DEFAULT_TOE_KICK_HEIGHT_MM: number;
export function normalizeToeKickHeight(value: unknown): number;
export const DEFAULT_BOARD_THICKNESS_MM: number;
export const MIN_BOARD_THICKNESS_MM: number;
export const MAX_BOARD_THICKNESS_MM: number;
export function normalizeBoardThickness(value: unknown): number;
export function resolveCabinetStructureMetadata(
  order: { cabinet_structure?: unknown } | null | undefined,
  cutResult: {
    cabinet_structure?: unknown;
    summary?: { cabinet_structure?: unknown } | null;
    upload_settings?: { cabinet_structure?: unknown } | null;
  } | null | undefined,
): "v1" | "v2";
export function buildSettingsPayload(settings: {
  cutAlgorithm: "efficient" | "full_sheet_stack" | "stack_efficiency" | "stack_stretcher" | "vertical_rip_stack";
  cutMode?: "inventory_first" | "t0_start";
  trimLossMm: number;
  cabinetStructure?: unknown;
  toeKickHeightMm?: unknown;
  boardThicknessMm?: unknown;
}): {
  cut_algorithm: "efficient" | "full_sheet_stack" | "stack_efficiency" | "stack_stretcher" | "vertical_rip_stack";
  cabinet_structure: "v1" | "v2";
  trim_loss_mm: number;
  toe_kick_height_mm: number;
  board_thickness_mm: number;
};
export function isMissingOrderSettingsColumn(error: unknown): boolean;
