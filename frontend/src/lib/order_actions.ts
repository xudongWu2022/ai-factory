import { supabase } from "@/lib/supabase";
import { DEFAULT_BOX_COLOR } from "@/lib/box_colors";
import {
  adjustInventoryStock,
  calculatePlannedBoardUsage,
  logInventoryTransaction,
  summarizeRecoveredInventory,
} from "@/lib/inventory_movements";
import {
  buildSettingsPayload,
  isMissingOrderSettingsColumn,
} from "@/lib/cabinet_structure_settings.mjs";
import { isStretcherWidth } from "@/lib/board_size_presets";

export type CutMode = "inventory_first" | "t0_start";
// stack_stretcher = stack_efficiency + 拉条专用大板（后端同一个引擎，一个开关）。
// 判叠切专属 UI 一律用 isStackAlgorithm，别写 === "stack_efficiency" —— 漏一处
// 就会把新算法的订单当成 efficient，叠切分组显示直接消失。
export type CutAlgorithm = "efficient" | "full_sheet_stack" | "stack_efficiency" | "stack_stretcher" | "vertical_rip_stack";
export const STACK_ALGORITHMS = ["full_sheet_stack", "stack_efficiency", "stack_stretcher", "vertical_rip_stack"] as const;
export const VERTICAL_RIP_ALGORITHMS = ["full_sheet_stack", "vertical_rip_stack"] as const;
export const VERTICAL_RIP_QUEUE_PROTOCOL = "vertical-rip-v1-ready";
export const isStackAlgorithm = (algorithm?: string | null): boolean =>
  !!algorithm && (STACK_ALGORITHMS as readonly string[]).includes(algorithm);
export const isVerticalRipAlgorithm = (algorithm?: string | null): boolean =>
  !!algorithm && (VERTICAL_RIP_ALGORITHMS as readonly string[]).includes(algorithm);
export const normalizeCutAlgorithm = (raw?: string | null): CutAlgorithm =>
  raw === "efficient" || (STACK_ALGORITHMS as readonly string[]).includes(raw || "")
    ? (raw as CutAlgorithm)
    : "efficient";
export type CabinetStructure = "v1" | "v2";

export {
  normalizeCabinetStructure,
  normalizeToeKickHeight,
  normalizeBoardThickness,
  DEFAULT_BOARD_THICKNESS_MM,
} from "@/lib/cabinet_structure_settings.mjs";

export interface UploadSettings {
  cutAlgorithm: CutAlgorithm;
  cutMode: CutMode;
  trimLossMm: number;
  cabinetStructure: CabinetStructure;
  toeKickHeightMm: number;
  // 订单级默认板厚。订单表里的「厚度」列可以逐行覆盖它，所以一张单可以
  // 同时有 18mm 柜体和 15mm 抽屉，排板时两者绝不共用一张大板。
  boardThicknessMm: number;
}

export const DEFAULT_UPLOAD_SETTINGS: UploadSettings = {
  cutAlgorithm: "vertical_rip_stack",
  cutMode: "t0_start",
  trimLossMm: 5,
  cabinetStructure: "v2",
  toeKickHeightMm: 100.6,
  boardThicknessMm: 18,
};

export interface SubmitOrderInput {
  blob: Blob;
  filename: string;
  settings: UploadSettings;
}

export interface SubmitOrderResult {
  jobId: string;
  fileUrl: string;
}

export async function submitOrder({ blob, filename, settings }: SubmitOrderInput): Promise<SubmitOrderResult> {
  const now = new Date();
  const randomSuffix = Math.random().toString(36).substring(2, 6);
  const jobId = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}_${String(now.getHours()).padStart(2, "0")}${String(now.getMinutes()).padStart(2, "0")}${String(now.getSeconds()).padStart(2, "0")}_${randomSuffix}`;
  const uniqueSuffix = Date.now();

  const ext = filename.replace(/^.*\./, ".") || ".xlsx";
  const safeName = filename
    .replace(/\.[^.]+$/, "")
    .replace(/[^\w\s-]/g, "")
    .replace(/\s+/g, "_")
    .substring(0, 60) || "order";
  const storagePath = `orders/${jobId}_${uniqueSuffix}_${safeName}${ext}`;

  const { error: storageError } = await supabase.storage
    .from("order-files")
    .upload(storagePath, blob, { upsert: true });

  if (storageError) {
    const friendly = storageError.message.includes("Bucket not found")
      ? `文件上传失败: Supabase Storage 中 "order-files" bucket 不存在。请在 Supabase Dashboard → Storage 中创建名为 "order-files" 的 bucket。`
      : `文件上传失败: ${storageError.message}`;
    throw new Error(friendly);
  }

  const fileUrl = supabase.storage.from("order-files").getPublicUrl(storagePath).data.publicUrl;

  const settingsPayload = buildSettingsPayload(settings);
  const isVerticalRip = settings.cutAlgorithm === "vertical_rip_stack";
  const initialUploadResult = {
    upload_settings: { ...settingsPayload, cut_mode: settings.cutMode },
    ...(isVerticalRip ? { worker_protocol: VERTICAL_RIP_QUEUE_PROTOCOL } : {}),
  };
  const orderPayload = {
    job_id: jobId,
    filename,
    status: isVerticalRip ? "processing" : "pending",
    file_url: fileUrl,
    cut_mode: settings.cutMode,
  };
  const verticalQueuePayload = isVerticalRip
    ? { cut_result_json: initialUploadResult }
    : {};

  const { error: insertError } = await supabase
    .from("orders")
    .insert({ ...orderPayload, ...settingsPayload, ...verticalQueuePayload });

  if (insertError) {
    if (!isMissingOrderSettingsColumn(insertError)) {
      throw new Error(`订单创建失败: ${insertError.message}`);
    }
    const { error: fallbackError } = await supabase
      .from("orders")
      .insert({
        ...orderPayload,
        cut_result_json: initialUploadResult,
      });
    if (fallbackError) {
      throw new Error(`订单创建失败: ${fallbackError.message}`);
    }
  }

  return { jobId, fileUrl };
}

interface RevertOrder {
  id: string;
  job_id: string;
  status: string;
  cut_result_json: Parameters<typeof calculatePlannedBoardUsage>[0];
  extra_boards_used?: Array<{ board_type: string; color?: string; thickness?: number; count: number }>;
}

export async function revertCut(order: RevertOrder) {
  if (order.status !== "cut_done") return;

  const cutResult = order.cut_result_json;
  if (!cutResult) return;

  // 1. Calculate how many boards/sheets to restore.
  const boardUsage: Record<string, { board_type: string; color: string; thickness: number; count: number }> = {};
  for (const usage of calculatePlannedBoardUsage(cutResult)) {
    boardUsage[usage.key] = {
      board_type: usage.board_type,
      color: usage.color || DEFAULT_BOX_COLOR,
      thickness: usage.thickness,
      count: usage.planned,
    };
  }

  // Add extra boards used. Legacy rows predate the thickness column and are
  // the 18mm carcass standard.
  const extras = order.extra_boards_used || [];
  for (const ex of extras) {
    const color = ex.color || DEFAULT_BOX_COLOR;
    const thickness = Number(ex.thickness ?? 18);
    const key = `${ex.board_type}|${color}|${thickness}`;
    if (!boardUsage[key]) boardUsage[key] = { board_type: ex.board_type, color, thickness, count: 0 };
    boardUsage[key].count += ex.count;
  }

  const recoveredRows = summarizeRecoveredInventory(cutResult);
  const usageColors = Array.from(new Set([
    ...Object.values(boardUsage).map((row) => row.color || DEFAULT_BOX_COLOR),
    ...recoveredRows.map((row) => row.color || DEFAULT_BOX_COLOR),
  ]));
  const stockManagedColors = new Set<string>();
  if (usageColors.length > 0) {
    const { data: colorRows } = await supabase
      .from("inventory")
      .select("color")
      .eq("category", "main")
      .in("color", usageColors);
    for (const row of colorRows || []) {
      stockManagedColors.add(row.color as string);
    }
  }

  // 2. Restore consumed inventory
  for (const row of Object.values(boardUsage)) {
    if (!stockManagedColors.has(row.color || DEFAULT_BOX_COLOR)) continue;
    if (row.count <= 0) continue;
    await adjustInventoryStock(row.board_type, row.color, row.count, { createIfMissing: true, thickness: row.thickness });
    await logInventoryTransaction("revert_consume", row.board_type, row.color, row.count, {
      order_id: order.id,
      job_id: order.job_id,
      notes: "Reverted cut confirmation",
    });
  }

  // 3. Decrement inventory for previously-added recovered scrap (symmetric to ConfirmCutModal)
  // Filter out non-recoverable board types (e.g. T1-100.6x2438.4) that were never
  // added to inventory in the first place (matching ConfirmCutModal's filter).
  const { data: nonRecRows } = await supabase
    .from("board_specs")
    .select("board_type")
    .eq("is_active", true)
    .eq("is_recoverable", false);
  const nonRecoverableBTs = new Set((nonRecRows || []).map((r) => r.board_type as string));

  for (const row of recoveredRows) {
    if (!stockManagedColors.has(row.color || DEFAULT_BOX_COLOR)) continue;
    if (!isStretcherWidth(row.width) && nonRecoverableBTs.has(row.board_type)) continue;
    await adjustInventoryStock(row.board_type, row.color, -row.count, { width: row.width, createIfMissing: true, thickness: row.thickness });
    await logInventoryTransaction("revert_recover", row.board_type, row.color, -row.count, {
      order_id: order.id,
      job_id: order.job_id,
      notes: "Removed recovered stock after revert",
      metadata: { width: row.width },
    });
  }

  // 4. Delete from cutting_stats
  await supabase.from("cutting_stats").delete().eq("job_id", order.job_id);

  // 5. Revert order status
  await supabase
    .from("orders")
    .update({
      status: "completed",
      cut_confirmed_at: null,
      extra_boards_used: null
    })
    .eq("id", order.id);
}
