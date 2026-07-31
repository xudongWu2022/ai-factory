/* ── Shared types for the Order Detail page ── */

import { resolveCabinetStructureMetadata } from "@/lib/cabinet_structure_settings.mjs";

export type CutAlgorithm = "efficient" | "full_sheet_stack" | "stack_efficiency" | "stack_stretcher" | "vertical_rip_stack";

export interface T0RipStackStage {
  group_id: string;
  stage_index: number;
  stack_size: number;
  stack_layer?: number;
  sheet_ids: string[];
  shared_rip_widths: number[];
  parent_group_ids?: string[];
}

export interface Part {
  part_id: string;
  Height: number;
  Width: number;
  cut_length: number;
  cut_width?: number;
  component: string;
  cab_id: string;
  cab_type: string;
  color?: string;
  thickness?: number;
  rotated?: boolean;
  auto_swapped?: boolean;
  dynamic_rotated?: boolean;
  has_grain?: boolean;
  grain_direction?: "LG" | "SG" | "NONE";
  grain_axis?: "length" | "width" | "none";
  grain_locked?: boolean;
  grain_rotated?: boolean;
  is_pre_cut?: boolean;
  is_cnc?: boolean;
  source_row?: number;
  reason?: string;
}

export interface IntegrityIssue {
  code: string;
  severity: "error" | "warn";
  msg: string;
  ref?: Record<string, unknown>;
}

export interface CabinetBreakdownEntry {
  cab_type: string;
  color?: string;
  thickness?: number;
  has_grain?: boolean;
  sheet_grain_axis?: "long_edge" | "none";
  count: number;
  parts: {
    part_id: string;
    component: string;
    Height: number;
    Width: number;
    cut_length?: number;
    cut_width?: number;
  }[];
  cnc_parts?: {
    part_id: string;
    component: string;
    Height: number;
    Width: number;
    cut_length?: number;
    cut_width?: number;
    color?: string;
  }[];
  pre_cut_parts?: {
    part_id: string;
    component: string;
    Height: number;
    Width: number;
    cut_length?: number;
    cut_width?: number;
    color?: string;
    source_row?: number;
    reason?: string;
  }[];
}

export interface Board {
  board_id: string;
  board: string;
  board_type: string;
  board_size: string;
  strip_width: number;
  rip_width?: number;
  color?: string;
  thickness?: number;
  has_grain?: boolean;
  sheet_grain_axis?: "long_edge" | "none";
  parts: Part[];
  trim_loss: number;
  saw_kerf: number;
  cuts: number;
  parts_total_length: number;
  parts_total_area: number;
  board_area: number;
  kerf_total: number;
  usable_length: number;
  waste: number;
  utilization: number;
  source?: string;
  /* T0 sheet traceability — set when source === "T0" */
  t0_sheet_id?: string;
  t0_sheet_index?: number;
  t0_strip_position?: number;
  t0_total_strips_on_sheet?: number;
  t0_sheet_utilization?: number;
  t0_all_strips?: { strip_width: number; strip_index: number }[];
  t0_remaining_width?: number;
  actual_strip_width?: number;
  layout_orientation?: "portrait_width_axis" | "landscape_long_axis";
  /** Full Sheet Stack chose the material-saving mixed-lane candidate. */
  material_optimized?: boolean;
  /** Parts of different lengths share one rip lane and need final end cuts. */
  mixed_length_lane?: boolean;
  long_edge_trim_parts?: {
    part_id?: string;
    cut_length: number;
    cut_width: number;
  }[];
  long_edge_trim_count?: number;
  long_edge_trim_area?: number;
  t0_rip_stack_group_id?: string;
  t0_rip_stack_size?: number;
  t0_rip_stack_layer?: number;
  t0_shared_rip_widths?: number[];
  t0_individual_rip_widths?: number[];
  t0_rip_stack_stages?: T0RipStackStage[];
  t0_source_strip_width?: number;
  t0_source_strip_label?: string;
  t0_source_strip_secondary?: boolean;
  stack_group_id?: string;
  /** Total members in the stack group (= stack_layers × stack_gang when uniform). */
  stack_size?: number;
  /** Machine 叠切 pile height (1..4). Use this for badges / Text Cut Plan stack column. */
  stack_layers?: number;
  /** Side-by-side lanes in one pile layer. */
  stack_gang?: number;
  stack_layer?: number;
  stack_pattern_key?: string;
  stack_context_key?: string;
  stretcher_phase?: boolean;
  nested_stretcher_phase?: boolean;
  source_stock_group_id?: string;
  source_stock_width?: number;
  source_stock_board_type?: string;
  source_stock_yield_count?: number;
  source_stock_waste_width?: number;
  rip_from?: number;
  rip_leftover?: number;
  rip_leftover_recovered?: boolean;
  recovery_cutting_board_id?: string;
  recovery_source_board_id?: string;
  recovery_origin?: string;
  recovery_lane_index?: number;
}

export interface InventoryShortage {
  board_type: string;
  color?: string;
  thickness?: number;
  needed: number;
  stock: number;
  shortage: number;
}

export interface RecoveredStrip {
  id?: string;
  width: number;
  length?: number;
  board_type: string;
  color?: string;
  type?: string;
  label?: string;
  source?: string;
  source_board_id?: string;
  origin?: string;
}

export interface RecoveryCuttingLane {
  lane_index: number;
  x_position: number;
  width: number;
  used_length?: number;
  parts: Part[];
  length_signature?: number[];
}

export interface RecoveryCuttingBoard {
  id: string;
  source?: string;
  origin?: string;
  source_board_id?: string;
  source_board_type?: string;
  board_type?: string;
  color?: string;
  width: number;
  length: number;
  label?: string;
  yield_count?: number;
  status: "used" | "unused";
  lanes: RecoveryCuttingLane[];
  inline_waste_width?: number;
  recovered_inventory?: RecoveredStrip[];
  stack_group_id?: string;
  /** Total members (= layers × gang). Prefer stack_layers for 叠切 UI. */
  stack_size?: number;
  /** Machine 叠切 pile height (1..4). */
  stack_layers?: number;
  stack_gang?: number;
  stack_layer?: number;
}

export interface WasteBlock {
  id: string;
  source?: string;
  origin?: string;
  kind?: string;
  source_board_id?: string;
  source_board_type?: string;
  board_type?: string;
  color?: string;
  width: number;
  length: number;
  label?: string;
}

export interface CutResult {
  summary: {
    boards_used: number;
    total_parts_placed: number;
    overall_utilization: number;
    total_waste: number;
    cut_mode?: "inventory_first" | "t0_start";
    cut_algorithm?: CutAlgorithm;
    cabinet_structure?: "v1" | "v2";
    config_trim_loss_mm?: number;
    max_stack?: number;
    inventory_shortage?: InventoryShortage[];
    inventory_used?: Record<string, number>;
    board_type_breakdown?: Record<string, number>;
    by_color?: Record<string, {
      parts_total?: number;
      parts_placed?: number;
      total_parts_placed?: number;
      boards_used: number;
      t0_sheets_used?: number;
      t0_recovered_strips?: number;
      overall_utilization: number;
      /** Board thicknesses rolled into this colour; >1 entry means a mixed order. */
      thicknesses?: number[];
    }>;
    /** One entry per (colour, thickness) cutting partition. */
    by_material?: Array<{
      color: string;
      thickness: number;
      parts_total?: number;
      parts_placed?: number;
      total_parts_placed?: number;
      boards_used: number;
      t0_sheets_used?: number;
      overall_utilization: number;
    }>;
    thicknesses_used?: number[];
    board_thickness_mm?: number;
  };
  boards: Board[];
  cnc_parts?: Array<{
    part_id: string;
    cab_id: string;
    cab_type: string;
    component: string;
    Height: number;
    Width: number;
    cut_length?: number;
    cut_width?: number;
    color?: string;
    reason?: string;
  }>;
  cut_mode?: "inventory_first" | "t0_start";
  cut_algorithm?: CutAlgorithm;
  cabinet_structure?: "v1" | "v2";
  board_thickness_mm?: number;
  upload_settings?: {
    cut_algorithm?: CutAlgorithm;
    cut_mode?: "inventory_first" | "t0_start";
    trim_loss_mm?: number;
    cabinet_structure?: "v1" | "v2";
    board_thickness_mm?: number;
  };
  recovered_inventory?: RecoveredStrip[];
  recovery_cutting_boards?: RecoveryCuttingBoard[];
  waste_blocks?: WasteBlock[];
  t0_plan?: {
    t0_sheets?: Array<{
      sheet_id: string;
      thickness?: number;
      has_grain?: boolean;
      sheet_grain_axis?: "long_edge" | "none";
      layout_orientation?: "portrait_width_axis" | "landscape_long_axis";
      recovered_strips?: RecoveredStrip[];
      rip_stack_group_id?: string;
      rip_stack_size?: number;
      rip_stack_layer?: number;
      rip_stack_sheet_ids?: string[];
      shared_rip_widths?: number[];
      individual_rip_widths?: number[];
      rip_stack_stages?: T0RipStackStage[];
      fill_status?: string;
      [key: string]: unknown;
    }>;
    [key: string]: unknown;
  };
  cabinet_breakdown?: Record<string, CabinetBreakdownEntry>;
  issues?: {
    integrity?: IntegrityIssue[];
    schema?: IntegrityIssue[];
    oversized_parts?: unknown[];
    unmatched_parts?: unknown[];
    skipped_rows?: unknown[];
    [key: string]: unknown;
  };
}

export interface Order {
  id: string;
  job_id: string;
  filename?: string | null;
  status: string;
  cut_mode?: "inventory_first" | "t0_start";
  cut_algorithm?: CutAlgorithm;
  cabinet_structure?: "v1" | "v2" | null;
  trim_loss_mm?: number;
  cut_result_json: CutResult | null;
  cabinets_summary: string;
  extra_boards_used?: { board_type: string; color?: string; count: number }[];
}

export type CabinetStructure = "v1" | "v2";

/** Resolve persisted structure metadata while keeping legacy results on v2. */
export function resolveCabinetStructure(
  order: Pick<Order, "cabinet_structure"> | null | undefined,
  cutResult: Pick<CutResult, "cabinet_structure" | "summary" | "upload_settings"> | null | undefined,
): CabinetStructure {
  return resolveCabinetStructureMetadata(order, cutResult);
}

export interface Cabinet {
  cab_id: string;
  cab_type: string;
  color?: string;
  parts: Part[];
  dimensions: { width: number; height: number; depth: number };
}

export interface PatternNumbering {
  byIndex: Record<number, number>;
  byFingerprint: Record<string, number>;
  total: number;
}

export interface RipStackInfo {
  stackOf: number;
  isLeader: boolean;
}

export interface SizeColor {
  bg: string;
  border: string;
  text: string;
  light: string;
}
