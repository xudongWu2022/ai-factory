"use client";

import type { ReactNode } from "react";
import { useCallback, useMemo, useState, useEffect } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Download,
  FileSpreadsheet,
  Search,
  Send,
  Upload,
} from "lucide-react";
import clsx from "clsx";
import { useRouter } from "next/navigation";
import readXlsxFile from "read-excel-file/browser";
import writeXlsxFile from "write-excel-file/browser";
import type { SheetData } from "write-excel-file/browser";
import { normalizeCabinetItem, resolveCabinetDimensions } from "@/lib/cabinet_catalog";
import type { CabinetCatalogRecord, CabinetDimensionResolution } from "@/lib/cabinet_catalog";
import { submitOrder, UploadSettings } from "@/lib/order_actions";
import {
  isUnsupportedEmptyInlineStringError,
  normalizeEmptyInlineStringsForUpload,
} from "@/lib/xlsx_compat";
import CutSettingsModal from "@/features/orders/components/CutSettingsModal";

type ResolvedOrderStatus = "ready" | "skip" | "error";

interface ResolvedOrderRow {
  rowNumber: number;
  cabinetNo: string;
  abcItem: string;
  unstandardCabinetName: string;
  cabinetName: string;
  width: number | "";
  height: number | "";
  depth: number | "";
  qty: number;
  doorQty: number;
  hingeQty: number;
  adjustableShelfQty: number;
  fixedShelfQty: number;
  drawerQty: number;
  boxColor: string;
  grainDirection: string;
  grainOverrides: string;
  cncParts: string;
  type: string;
  source: string;
  catalogRecord?: CabinetCatalogRecord;
  baseCatalogRecord?: CabinetCatalogRecord;
  needsDatabaseAdd: boolean;
  status: ResolvedOrderStatus;
  message: string;
}

type EditablePreviewQuantityField =
  | "doorQty"
  | "hingeQty"
  | "adjustableShelfQty"
  | "fixedShelfQty"
  | "drawerQty";

const EDITABLE_PREVIEW_QUANTITY_FIELDS: EditablePreviewQuantityField[] = [
  "doorQty",
  "hingeQty",
  "adjustableShelfQty",
  "fixedShelfQty",
  "drawerQty",
];

type EditablePreviewDimensionField = "width" | "height" | "depth";

const EDITABLE_PREVIEW_DIMENSION_FIELDS: EditablePreviewDimensionField[] = [
  "width",
  "height",
  "depth",
];

interface MissingCabinetDraft {
  id: string;
  selected: boolean;
  abcItem: string;
  unstandardCabinetName: string;
  type: string;
  width: string;
  height: string;
  depth: string;
  qty: string;
  doorQty: string;
  hingeQty: string;
  adjustableShelfQty: string;
  fixedShelfQty: string;
  drawerQty: string;
  doorPanelArea: string;
  boxArea: string;
  edgeBandingLength: string;
  edgeFinished: string;
  doorPanelColor: string;
  boxColor: string;
  specialHardware: string;
}

interface StandardCabinetOrderDraft {
  id: string;
  filename: string;
  createdAt: string;
  uploadRows: Record<string, unknown>[];
  preCutRows: Record<string, unknown>[];
  standaloneRows: Record<string, unknown>[];
  resolvedRows: ResolvedOrderRow[];
  originalResolvedRows: ResolvedOrderRow[];
  standardResolvedRows: ResolvedOrderRow[];
  missingDrafts: MissingCabinetDraft[];
  submittedJobId?: string | null;
}

const ORDER_DRAFTS_STORAGE_KEY = "standard-cabinet-order-drafts-v1";

function formatInches(value: number | null) {
  if (value === null) return "N/A";
  return `${Number.isInteger(value) ? value : Number(value.toFixed(3))}"`;
}

function normalizeHeader(value: string) {
  return value.toLowerCase().replace(/[\s"'._-]+/g, "");
}

function readCell(row: Record<string, unknown>, aliases: string[]) {
  const wanted = new Set(aliases.map(normalizeHeader));
  for (const [key, value] of Object.entries(row)) {
    if (wanted.has(normalizeHeader(key))) return value;
  }
  return "";
}

function asText(value: unknown) {
  if (value === null || value === undefined) return "";
  return String(value).trim();
}

function asQty(value: unknown) {
  const parsed = Number(asText(value));
  if (!Number.isFinite(parsed) || parsed <= 0) return 1;
  return Math.max(1, Math.floor(parsed));
}

function asOptionalCount(value: unknown) {
  const text = asText(value);
  if (!text) return { hasValue: false, value: null };
  const parsed = Number(text);
  if (!Number.isFinite(parsed)) return { hasValue: false, value: null };
  return { hasValue: true, value: Math.max(0, Math.floor(parsed)) };
}

function asCount(value: number | null | undefined) {
  if (value === null || value === undefined || !Number.isFinite(value)) return 0;
  return Math.max(0, Math.floor(value));
}

function parsePreviewCount(value: string) {
  const parsed = Number(value);
  if (!Number.isFinite(parsed)) return 0;
  return Math.max(0, Math.floor(parsed));
}

function parsePreviewDimension(value: string): number | "" {
  const trimmed = value.trim();
  if (trimmed === "") return "";
  const parsed = Number(trimmed);
  if (!Number.isFinite(parsed)) return "";
  return Math.max(0, parsed);
}

function asOptionalNumber(value: unknown) {
  const text = asText(value);
  if (!text) return { hasValue: false, value: null };
  const parsed = Number(text);
  if (!Number.isFinite(parsed)) return { hasValue: false, value: null };
  return { hasValue: true, value: parsed };
}

function shouldSkipByCabinetName(value: string) {
  return /\bscribe\s+molding\b/i.test(value);
}

function findCatalogRecord(records: CabinetCatalogRecord[], item: string) {
  const normalized = normalizeCabinetItem(item);
  if (!normalized) return undefined;
  return records.find((record) => normalizeCabinetItem(record.abcItem) === normalized);
}

function createCatalogResolver(extraRecords: CabinetCatalogRecord[] = []) {
  return (item: string): CabinetDimensionResolution => {
    const record = findCatalogRecord(extraRecords, item);
    if (record) {
      return {
        resolved: true,
        source: "database",
        abcItem: record.abcItem,
        normalizedItem: normalizeCabinetItem(item),
        type: record.type,
        width: record.width,
        height: record.height,
        depth: record.depth,
        record,
      };
    }
    return resolveCabinetDimensions(item);
  };
}

function asExportValue(value: number | "") {
  return value === "" ? null : value;
}

function toDraftText(value: string | number | null | undefined) {
  return value === null || value === undefined ? "" : String(value);
}

function parseDraftNumber(value: string, fallback: number | null = null) {
  const text = value.trim();
  if (!text) return fallback;
  const parsed = Number(text);
  return Number.isFinite(parsed) ? parsed : fallback;
}

function loadStoredOrderDrafts(): StandardCabinetOrderDraft[] {
  if (typeof window === "undefined") return [];
  try {
    const raw = window.localStorage.getItem(ORDER_DRAFTS_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter((draft) =>
        Boolean(
          draft &&
          typeof draft === "object" &&
          typeof draft.id === "string" &&
          typeof draft.filename === "string" &&
          Array.isArray(draft.resolvedRows)
        )
      )
      .map((draft) => {
        const typed = draft as Partial<StandardCabinetOrderDraft> & Pick<StandardCabinetOrderDraft, "id" | "filename" | "resolvedRows">;
        return {
          id: typed.id,
          filename: typed.filename,
          createdAt: typed.createdAt || new Date().toISOString(),
          uploadRows: Array.isArray(typed.uploadRows) ? typed.uploadRows : [],
          preCutRows: Array.isArray(typed.preCutRows) ? typed.preCutRows : [],
          standaloneRows: Array.isArray(typed.standaloneRows) ? typed.standaloneRows : [],
          resolvedRows: typed.resolvedRows,
          originalResolvedRows: Array.isArray(typed.originalResolvedRows) ? typed.originalResolvedRows : typed.resolvedRows,
          standardResolvedRows: Array.isArray(typed.standardResolvedRows) ? typed.standardResolvedRows : typed.resolvedRows,
          missingDrafts: Array.isArray(typed.missingDrafts) ? typed.missingDrafts : [],
          submittedJobId: typed.submittedJobId ?? null,
        };
      });
  } catch {
    return [];
  }
}

function storeOrderDrafts(drafts: StandardCabinetOrderDraft[]) {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(ORDER_DRAFTS_STORAGE_KEY, JSON.stringify(drafts));
}

function summarizeDraftRows(rows: ResolvedOrderRow[]) {
  return rows.reduce(
    (acc, row) => {
      acc.total += 1;
      acc[row.status] += 1;
      if (row.needsDatabaseAdd) acc.missingDatabase += 1;
      return acc;
    },
    { total: 0, ready: 0, skip: 0, error: 0, missingDatabase: 0 }
  );
}

function formatDraftTime(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function hasPreviewRowEdits(row: ResolvedOrderRow, original?: ResolvedOrderRow) {
  if (!original) return false;
  if (EDITABLE_PREVIEW_QUANTITY_FIELDS.some((field) => row[field] !== original[field])) {
    return true;
  }
  return EDITABLE_PREVIEW_DIMENSION_FIELDS.some((field) => row[field] !== original[field]);
}

function countPreviewRowEdits(rows: ResolvedOrderRow[], originalRows: ResolvedOrderRow[]) {
  const originals = new Map(originalRows.map((row) => [row.rowNumber, row]));
  return rows.reduce((count, row) => count + (hasPreviewRowEdits(row, originals.get(row.rowNumber)) ? 1 : 0), 0);
}

function resolveOrderRows(
  rows: Record<string, unknown>[],
  resolver: (item: string) => CabinetDimensionResolution = resolveCabinetDimensions,
  options: { applyQuantityOverrides?: boolean } = {}
) {
  const applyQuantityOverrides = options.applyQuantityOverrides ?? true;
  return rows
    .map((row, index): ResolvedOrderRow => {
      const abcItem = asText(readCell(row, ["ABC Item", "ABCItem", "Item", "SKU"]));
      const unstandardCabinetName = asText(
        readCell(row, [
          "Unstandard Cabinets Name",
          "Unstandard Cabinet Name",
          "UnstandardCabinetsName",
          "UnstandardCabinetName",
          "Cabinet Name",
          "柜名",
          "非标柜名",
        ])
      );
      const cabinetName = unstandardCabinetName || abcItem;
      const cabinetNo = asText(readCell(row, ["Cabinet No.", "Cabinet No", "No.", "No", "柜号"])) || String(index + 1);
      const qty = asQty(readCell(row, ["Qty", "Quantity", "Count", "数量"]));
      const boxColor = asText(readCell(row, ["Box Color", "BoxColor", "Color", "颜色", "箱体颜色"]));
      const grainDirection = asText(readCell(row, ["Grain Direction", "GrainDirection", "纹路方向", "木纹方向"])).toUpperCase();
      const grainOverrides = asText(readCell(row, ["Grain Overrides", "Grain Override", "纹路覆盖", "木纹覆盖"]));
      const inputWidth = asOptionalNumber(readCell(row, ["W", "W\"", "Width", "宽", "宽度"]));
      const inputHeight = asOptionalNumber(readCell(row, ["H", "H\"", "Height", "高", "高度"]));
      const inputDepth = asOptionalNumber(readCell(row, ["D", "D\"", "Depth", "深", "深度"]));
      const inputDoorQty = asOptionalCount(readCell(row, ["Door Qty", "DoorQty", "Door", "门数"]));
      const inputHingeQty = asOptionalCount(readCell(row, ["Hinge Qty", "HingeQty", "Hinge", "铰链数量"]));
      const inputAdjustableShelfQty = asOptionalCount(readCell(row, ["Adjustable Shelf Qty", "AdjustableShelfQty", "Adj Shelf", "活动层板数量"]));
      const inputFixedShelfQty = asOptionalCount(readCell(row, ["Fixed Shelf Qty", "FixedShelfQty", "Fixed Shelf", "固定层板数量"]));
      const inputDrawerQty = asOptionalCount(readCell(row, ["Drawer Qty", "DrawerQty", "Drawer", "抽屉数量"]));
      const cncParts = asText(readCell(row, ["CNC", "CNC Parts", "CNC Part", "CNC部件", "CNC板件"]));

      if (shouldSkipByCabinetName(cabinetName)) {
        return {
          rowNumber: index + 2,
          cabinetNo,
          abcItem,
          unstandardCabinetName,
          cabinetName,
          width: "",
          height: "",
          depth: 0,
          qty,
          doorQty: applyQuantityOverrides ? inputDoorQty.value ?? 0 : 0,
          hingeQty: applyQuantityOverrides ? inputHingeQty.value ?? 0 : 0,
          adjustableShelfQty: applyQuantityOverrides ? inputAdjustableShelfQty.value ?? 0 : 0,
          fixedShelfQty: applyQuantityOverrides ? inputFixedShelfQty.value ?? 0 : 0,
          drawerQty: applyQuantityOverrides ? inputDrawerQty.value ?? 0 : 0,
          boxColor,
          grainDirection,
          grainOverrides,
          cncParts,
          type: "skip",
          source: "input",
          needsDatabaseAdd: false,
          status: "skip",
          message: "Scribe Molding",
        };
      }

      if (!cabinetName) {
        return {
          rowNumber: index + 2,
          cabinetNo,
          abcItem: "",
          unstandardCabinetName,
          cabinetName: unstandardCabinetName,
          width: "",
          height: "",
          depth: "",
          qty,
          doorQty: applyQuantityOverrides ? inputDoorQty.value ?? 0 : 0,
          hingeQty: applyQuantityOverrides ? inputHingeQty.value ?? 0 : 0,
          adjustableShelfQty: applyQuantityOverrides ? inputAdjustableShelfQty.value ?? 0 : 0,
          fixedShelfQty: applyQuantityOverrides ? inputFixedShelfQty.value ?? 0 : 0,
          drawerQty: applyQuantityOverrides ? inputDrawerQty.value ?? 0 : 0,
          boxColor,
          grainDirection,
          grainOverrides,
          cncParts,
          type: "",
          source: "",
          needsDatabaseAdd: false,
          status: "error",
          message: "Missing ABC Item",
        };
      }

      if (inputDepth.hasValue && inputDepth.value === 0) {
        return {
          rowNumber: index + 2,
          cabinetNo,
          abcItem,
          unstandardCabinetName,
          cabinetName,
          width: inputWidth.value ?? "",
          height: inputHeight.value ?? "",
          depth: 0,
          qty,
          doorQty: applyQuantityOverrides ? inputDoorQty.value ?? 0 : 0,
          hingeQty: applyQuantityOverrides ? inputHingeQty.value ?? 0 : 0,
          adjustableShelfQty: applyQuantityOverrides ? inputAdjustableShelfQty.value ?? 0 : 0,
          fixedShelfQty: applyQuantityOverrides ? inputFixedShelfQty.value ?? 0 : 0,
          drawerQty: applyQuantityOverrides ? inputDrawerQty.value ?? 0 : 0,
          boxColor,
          grainDirection,
          grainOverrides,
          cncParts,
          type: "skip",
          source: "input",
          needsDatabaseAdd: false,
          status: "skip",
          message: "D=0",
        };
      }

      const resolution = resolver(cabinetName);
      if (!resolution.resolved) {
        return {
          rowNumber: index + 2,
          cabinetNo,
          abcItem,
          unstandardCabinetName,
          cabinetName,
          width: "",
          height: "",
          depth: "",
          qty,
          doorQty: applyQuantityOverrides ? inputDoorQty.value ?? 0 : 0,
          hingeQty: applyQuantityOverrides ? inputHingeQty.value ?? 0 : 0,
          adjustableShelfQty: applyQuantityOverrides ? inputAdjustableShelfQty.value ?? 0 : 0,
          fixedShelfQty: applyQuantityOverrides ? inputFixedShelfQty.value ?? 0 : 0,
          drawerQty: applyQuantityOverrides ? inputDrawerQty.value ?? 0 : 0,
          boxColor,
          grainDirection,
          grainOverrides,
          cncParts,
          type: "",
          source: "",
          needsDatabaseAdd: false,
          status: "error",
          message: resolution.error,
        };
      }

      const originalResolution =
        unstandardCabinetName && abcItem ? resolver(abcItem) : null;
      const originalRecord =
        originalResolution?.resolved ? originalResolution.record : undefined;
      const needsDatabaseAdd = resolution.source === "inferred" && resolution.type !== "skip";
      const standardDoorQty = asCount(resolution.record?.doorQty ?? originalRecord?.doorQty);
      const standardHingeQty = asCount(resolution.record?.hingeQty ?? originalRecord?.hingeQty);
      const standardAdjustableShelfQty = asCount(resolution.record?.adjustableShelfQty ?? originalRecord?.adjustableShelfQty);
      const standardFixedShelfQty = asCount(resolution.record?.fixedShelfQty ?? originalRecord?.fixedShelfQty);
      const standardDrawerQty = asCount(resolution.record?.drawerQty ?? originalRecord?.drawerQty);

      return {
        rowNumber: index + 2,
        cabinetNo,
        abcItem: abcItem || resolution.abcItem,
        unstandardCabinetName,
        cabinetName: unstandardCabinetName || resolution.abcItem,
        width: inputWidth.value ?? resolution.width,
        height: inputHeight.value ?? resolution.height,
        depth: inputDepth.value ?? resolution.depth ?? "",
        qty,
        doorQty: applyQuantityOverrides ? inputDoorQty.value ?? standardDoorQty : standardDoorQty,
        hingeQty: applyQuantityOverrides ? inputHingeQty.value ?? standardHingeQty : standardHingeQty,
        adjustableShelfQty: applyQuantityOverrides ? inputAdjustableShelfQty.value ?? standardAdjustableShelfQty : standardAdjustableShelfQty,
        fixedShelfQty: applyQuantityOverrides ? inputFixedShelfQty.value ?? standardFixedShelfQty : standardFixedShelfQty,
        drawerQty: applyQuantityOverrides ? inputDrawerQty.value ?? standardDrawerQty : standardDrawerQty,
        boxColor,
        grainDirection,
        grainOverrides,
        cncParts,
        type: resolution.type ?? "",
        source: resolution.source,
        catalogRecord: resolution.record,
        baseCatalogRecord: originalRecord,
        needsDatabaseAdd,
        status: resolution.type === "skip" ? "skip" : "ready",
        message: resolution.type === "skip"
          ? "Non-cabinet item"
          : needsDatabaseAdd
            ? "Not in database, please add to database"
            : "",
      };
    })
    .filter((row) => row.abcItem || row.cabinetName || row.status === "error");
}

function toExportRows(rows: ResolvedOrderRow[]) {
  return rows.map((row) => ({
    "ABC Item": row.cabinetName || row.abcItem,
    W: row.width,
    H: row.height,
    D: row.depth,
    Qty: row.qty,
    "Door Qty": row.doorQty,
    "Hinge Qty": row.hingeQty,
    "Adjustable Shelf Qty": row.adjustableShelfQty,
    "Fixed Shelf Qty": row.fixedShelfQty,
    "Drawer Qty": row.drawerQty,
    "Box Color": row.boxColor,
    "Grain Direction": row.grainDirection,
    "Grain Overrides": row.grainOverrides,
    CNC: row.cncParts,
    Type: row.type,
  }));
}

function recordForDetails(row: ResolvedOrderRow) {
  return row.catalogRecord ?? row.baseCatalogRecord;
}

function combinedEdgeBanding(record: CabinetCatalogRecord | undefined) {
  const door = record?.doorEdgeBandingLength ?? 0;
  const cabinet = record?.cabinetEdgeBandingLength ?? 0;
  const total = door + cabinet;
  return total > 0 ? total : null;
}

function toDetailedExportRows(rows: ResolvedOrderRow[]) {
  return rows.map((row) => {
    const record = recordForDetails(row);
    return {
      "Cabinet No.": row.cabinetNo,
      "ABC Item": row.abcItem,
      "Unstandard Cabinets Name": row.unstandardCabinetName,
      'W"': asExportValue(row.width),
      'H"': asExportValue(row.height),
      'D"': asExportValue(row.depth),
      Qty: row.qty,
      "Door Qty": row.doorQty,
      "Hinge Qty": row.hingeQty,
      "Adjustable Shelf Qty": row.adjustableShelfQty,
      "Fixed Shelf Qty": row.fixedShelfQty,
      "Drawer Qty": row.drawerQty,
      "Door Panel Area": record?.doorPlankArea ?? null,
      "Box Area": record?.boxFaceArea ?? null,
      "Edge banding Length": combinedEdgeBanding(record),
      "Edge finished": "",
      "Door Panel Color": "",
      "Box Color": row.boxColor,
      "Grain Direction": row.grainDirection,
      "Grain Overrides": row.grainOverrides,
      "Special Hardware": "",
    };
  });
}

const RESOLVED_SHEET_HEADERS = [
  "ABC Item",
  "W",
  "H",
  "D",
  "Qty",
  "Door Qty",
  "Hinge Qty",
  "Adjustable Shelf Qty",
  "Fixed Shelf Qty",
  "Drawer Qty",
  "Box Color",
  "Grain Direction",
  "Grain Overrides",
  "CNC",
  "Type",
];

const RESOLVED_SHEET_COLUMNS = [
  { width: 18 },
  { width: 8 },
  { width: 8 },
  { width: 8 },
  { width: 8 },
  { width: 10 },
  { width: 11 },
  { width: 22 },
  { width: 18 },
  { width: 11 },
  { width: 16 },
  { width: 16 },
  { width: 32 },
  { width: 28 },
  { width: 10 },
];

const PRE_CUT_PARTS_HEADERS = [
  "Cut Length (mm)",
  "Cut Width (mm)",
  "Qty",
];

const PRE_CUT_PARTS_COLUMNS = [
  { width: 18 },
  { width: 18 },
  { width: 8 },
];

const STANDALONE_BOARD_HEADERS = [
  "Cut Length (mm)",
  "Cut Width (mm)",
  "Qty",
  "Box Color",
  "Grain Direction",
];

const STANDALONE_BOARD_COLUMNS = [
  { width: 18 },
  { width: 18 },
  { width: 8 },
  { width: 18 },
  { width: 18 },
];

const STANDALONE_BOARD_SHEET_NAME = "单独板子裁切";
const STANDALONE_BOARD_SHEET_ALIASES = new Set([
  normalizeHeader(STANDALONE_BOARD_SHEET_NAME),
  normalizeHeader("单独板材裁切"),
  normalizeHeader("Standalone Board Cutting"),
  normalizeHeader("Standalone Boards"),
  normalizeHeader("Single Board Cutting"),
  normalizeHeader("Single Boards"),
  normalizeHeader("Individual Board Cutting"),
]);

const DETAILED_SHEET_HEADERS = [
  "Cabinet No.",
  "ABC Item",
  "Unstandard Cabinets Name",
  'W"',
  'H"',
  'D"',
  "Qty",
  "Door Qty",
  "Hinge Qty",
  "Adjustable Shelf Qty",
  "Fixed Shelf Qty",
  "Drawer Qty",
  "Door Panel Area",
  "Box Area",
  "Edge banding Length",
  "Edge finished",
  "Door Panel Color",
  "Box Color",
  "Grain Direction",
  "Grain Overrides",
  "Special Hardware",
];

const DETAILED_SHEET_COLUMNS = [
  { width: 14 },
  { width: 18 },
  { width: 28 },
  { width: 8 },
  { width: 8 },
  { width: 8 },
  { width: 8 },
  { width: 10 },
  { width: 11 },
  { width: 22 },
  { width: 18 },
  { width: 11 },
  { width: 17 },
  { width: 14 },
  { width: 20 },
  { width: 14 },
  { width: 18 },
  { width: 16 },
  { width: 16 },
  { width: 32 },
  { width: 18 },
];

function buildResolvedSheetData(rows: ResolvedOrderRow[]): SheetData {
  return [
    RESOLVED_SHEET_HEADERS,
    ...toExportRows(rows.filter((r) => r.status === "ready")).map((row) => [
      row["ABC Item"],
      row.W === "" ? null : row.W,
      row.H === "" ? null : row.H,
      row.D === "" ? null : row.D,
      row.Qty,
      row["Door Qty"],
      row["Hinge Qty"],
      row["Adjustable Shelf Qty"],
      row["Fixed Shelf Qty"],
      row["Drawer Qty"],
      row["Box Color"],
      row["Grain Direction"],
      row["Grain Overrides"],
      row.CNC,
      row.Type,
    ]),
  ];
}

function buildCutDimensionSheetData(rows: Record<string, unknown>[], includeMaterial = false): SheetData {
  return [
    includeMaterial ? STANDALONE_BOARD_HEADERS : PRE_CUT_PARTS_HEADERS,
    ...rows.map((row) => [
      asText(readCell(row, ["Cut Length (mm)", "Cut Length", "Cut_Length"])),
      asText(readCell(row, ["Cut Width (mm)", "Cut Width", "Cut_Width"])),
      asText(readCell(row, ["Qty", "Quantity"])),
      ...(includeMaterial ? [
        asText(readCell(row, ["Box Color", "BoxColor", "Color", "颜色"])),
        asText(readCell(row, ["Grain Direction", "GrainDirection", "纹路方向", "木纹方向"])).toUpperCase(),
      ] : []),
    ]),
  ];
}

function buildPipelineSheets(
  rows: ResolvedOrderRow[],
  preCutRows: Record<string, unknown>[],
  standaloneRows: Record<string, unknown>[]
) {
  return [
    {
      sheet: "Resolved Order",
      data: buildResolvedSheetData(rows),
      columns: RESOLVED_SHEET_COLUMNS,
    },
    {
      sheet: "Pre-Cut Parts",
      data: buildCutDimensionSheetData(preCutRows),
      columns: PRE_CUT_PARTS_COLUMNS,
    },
    {
      sheet: STANDALONE_BOARD_SHEET_NAME,
      data: buildCutDimensionSheetData(standaloneRows, true),
      columns: STANDALONE_BOARD_COLUMNS,
    },
  ];
}

function recordsFromSheetRows(sheetRows: unknown[][]): Record<string, unknown>[] {
  const [headersRow = [], ...bodyRows] = sheetRows;
  const headers = headersRow.map((header) => asText(header));
  return bodyRows.reduce<Record<string, unknown>[]>((acc, row) => {
    const record: Record<string, unknown> = {};
    let hasValue = false;
    headers.forEach((header, index) => {
      if (!header) return;
      const value = asText(row[index]);
      record[header] = value;
      if (value) hasValue = true;
    });
    if (hasValue) acc.push(record);
    return acc;
  }, []);
}

function buildDetailedSheetData(rows: ResolvedOrderRow[]): SheetData {
  return [
    DETAILED_SHEET_HEADERS,
    ...toDetailedExportRows(rows).map((row) =>
      DETAILED_SHEET_HEADERS.map((header) => row[header as keyof typeof row])
    ),
  ];
}

function uniqueMissingRows(rows: ResolvedOrderRow[]) {
  const byItem = new Map<string, ResolvedOrderRow>();
  for (const row of rows) {
    const isNeedsAdd = row.needsDatabaseAdd && row.status === "ready";
    const isUnknownItem = row.status === "error" && !!(row.cabinetName || row.abcItem);
    if (!isNeedsAdd && !isUnknownItem) continue;
    const key = normalizeCabinetItem(row.cabinetName || row.abcItem);
    const existing = byItem.get(key);
    if (existing) {
      byItem.set(key, { ...existing, qty: existing.qty + row.qty });
    } else {
      byItem.set(key, row);
    }
  }
  return Array.from(byItem.values());
}

function buildMissingDraft(row: ResolvedOrderRow): MissingCabinetDraft {
  const record = recordForDetails(row);
  const resolvedType = row.type || record?.type || "wall";
  const hasDepth = (row.depth !== null && row.depth !== "") || record?.depth != null;
  const cabinetNeedsDepth = ["base", "wall", "tall"].includes(resolvedType) && !hasDepth;
  return {
    id: `${row.rowNumber}-${row.cabinetName || row.abcItem}`,
    selected: true,
    abcItem: row.abcItem,
    unstandardCabinetName: row.unstandardCabinetName,
    type: cabinetNeedsDepth ? "" : resolvedType,
    width: toDraftText(row.width),
    height: toDraftText(row.height),
    depth: toDraftText(row.depth),
    qty: toDraftText(row.qty),
    doorQty: toDraftText(record?.doorQty),
    hingeQty: toDraftText(record?.hingeQty),
    adjustableShelfQty: toDraftText(record?.adjustableShelfQty),
    fixedShelfQty: toDraftText(record?.fixedShelfQty),
    drawerQty: toDraftText(record?.drawerQty),
    doorPanelArea: toDraftText(record?.doorPlankArea),
    boxArea: toDraftText(record?.boxFaceArea),
    edgeBandingLength: toDraftText(combinedEdgeBanding(record)),
    edgeFinished: "",
    doorPanelColor: "",
    boxColor: row.boxColor,
    specialHardware: "",
  };
}

function draftToCatalogRecord(draft: MissingCabinetDraft): CabinetCatalogRecord | null {
  const abcItem = (draft.unstandardCabinetName || draft.abcItem).trim();
  const width = parseDraftNumber(draft.width);
  const height = parseDraftNumber(draft.height);
  const depth = parseDraftNumber(draft.depth);
  if (!abcItem || width === null || height === null) return null;
  if (!["base", "wall", "tall", "skip"].includes(draft.type)) return null;
  if (["base", "wall", "tall"].includes(draft.type) && depth === null) return null;

  return {
    abcItem,
    type: draft.type as CabinetCatalogRecord["type"],
    width,
    height,
    depth,
    listPrice: null,
    doorQty: parseDraftNumber(draft.doorQty),
    hingeQty: parseDraftNumber(draft.hingeQty),
    adjustableShelfQty: parseDraftNumber(draft.adjustableShelfQty),
    fixedShelfQty: parseDraftNumber(draft.fixedShelfQty),
    drawerQty: parseDraftNumber(draft.drawerQty),
    doorPlankArea: parseDraftNumber(draft.doorPanelArea),
    leftPanelArea: null,
    rightPanelArea: null,
    topPanelArea: null,
    basePanelArea: null,
    backboardArea: null,
    laminateArea: null,
    boxFaceArea: parseDraftNumber(draft.boxArea),
    doorEdgeBandingLength: null,
    cabinetEdgeBandingLength: parseDraftNumber(draft.edgeBandingLength),
    straightBlindHinge: null,
    lazySusan155Hinge: null,
    lazySusanPieCut: null,
    pentagonHinge: null,
  };
}


export default function StandardCabinetsPage() {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [resolvedRows, setResolvedRows] = useState<ResolvedOrderRow[]>([]);
  const [originalResolvedRows, setOriginalResolvedRows] = useState<ResolvedOrderRow[]>([]);
  const [standardResolvedRows, setStandardResolvedRows] = useState<ResolvedOrderRow[]>([]);
  const [uploadRows, setUploadRows] = useState<Record<string, unknown>[]>([]);
  const [preCutRows, setPreCutRows] = useState<Record<string, unknown>[]>([]);
  const [standaloneRows, setStandaloneRows] = useState<Record<string, unknown>[]>([]);
  const [uploadName, setUploadName] = useState("");
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [orderDrafts, setOrderDrafts] = useState<StandardCabinetOrderDraft[]>([]);
  const [activeDraftId, setActiveDraftId] = useState<string | null>(null);
  const [addedCatalogRecords, setAddedCatalogRecords] = useState<CabinetCatalogRecord[]>([]);
  const [missingPromptOpen, setMissingPromptOpen] = useState(false);
  const [missingReviewOpen, setMissingReviewOpen] = useState(false);
  const [missingDrafts, setMissingDrafts] = useState<MissingCabinetDraft[]>([]);
  const [savingMissing, setSavingMissing] = useState(false);
  const [missingSaveError, setMissingSaveError] = useState<string | null>(null);
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const [submitOpen, setSubmitOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [submittedJobId, setSubmittedJobId] = useState<string | null>(null);

  const trimmedQuery = query.trim();
  const catalogResolver = useMemo(
    () => createCatalogResolver(addedCatalogRecords),
    [addedCatalogRecords]
  );
  const loadDraftIntoEditor = useCallback((draft: StandardCabinetOrderDraft) => {
    setActiveDraftId(draft.id);
    setUploadName(draft.filename);
    setUploadRows(draft.uploadRows);
    setPreCutRows(draft.preCutRows);
    setStandaloneRows(draft.standaloneRows);
    setResolvedRows(draft.resolvedRows);
    setOriginalResolvedRows(draft.originalResolvedRows);
    setStandardResolvedRows(draft.standardResolvedRows);
    setMissingDrafts(draft.missingDrafts);
    setMissingPromptOpen(draft.missingDrafts.length > 0);
    setMissingReviewOpen(false);
    setMissingSaveError(null);
    setSubmittedJobId(draft.submittedJobId ?? null);
    setSubmitError(null);
    setExportMenuOpen(false);
  }, []);

  useEffect(() => {
    const drafts = loadStoredOrderDrafts();
    setOrderDrafts(drafts);
    if (drafts.length > 0) {
      loadDraftIntoEditor(drafts[0]);
    }
  }, [loadDraftIntoEditor]);

  const replaceOrderDrafts = (updater: (drafts: StandardCabinetOrderDraft[]) => StandardCabinetOrderDraft[]) => {
    setOrderDrafts((drafts) => {
      const nextDrafts = updater(drafts);
      storeOrderDrafts(nextDrafts);
      return nextDrafts;
    });
  };

  const updateActiveDraft = (updates: Partial<StandardCabinetOrderDraft>) => {
    if (!activeDraftId) return;
    replaceOrderDrafts((drafts) =>
      drafts.map((draft) => (draft.id === activeDraftId ? { ...draft, ...updates } : draft))
    );
  };

  const handleSelectDraft = (draftId: string) => {
    const draft = orderDrafts.find((candidate) => candidate.id === draftId);
    if (draft) loadDraftIntoEditor(draft);
  };

  const handleDeleteDraft = (draftId: string) => {
    replaceOrderDrafts((drafts) => drafts.filter((draft) => draft.id !== draftId));
    if (activeDraftId !== draftId) return;
    const remaining = orderDrafts.filter((draft) => draft.id !== draftId);
    if (remaining.length > 0) {
      loadDraftIntoEditor(remaining[0]);
      return;
    }
    setActiveDraftId(null);
    setUploadName("");
    setUploadRows([]);
    setPreCutRows([]);
    setStandaloneRows([]);
    setResolvedRows([]);
    setOriginalResolvedRows([]);
    setStandardResolvedRows([]);
    setMissingDrafts([]);
    setMissingPromptOpen(false);
    setMissingReviewOpen(false);
    setSubmittedJobId(null);
  };

  const resolution = useMemo(
    () => (trimmedQuery ? catalogResolver(trimmedQuery) : null),
    [catalogResolver, trimmedQuery]
  );

  const uploadStats = useMemo(() => {
    return resolvedRows.reduce(
      (acc, row) => {
        acc.total += 1;
        acc[row.status] += 1;
        if (row.needsDatabaseAdd) acc.missingDatabase += 1;
        return acc;
      },
      { total: 0, ready: 0, skip: 0, error: 0, missingDatabase: 0 }
    );
  }, [resolvedRows]);
  const hasPipelineData = resolvedRows.length > 0 || standaloneRows.length > 0;
  const databaseSourceRows = standardResolvedRows.length > 0 ? standardResolvedRows : resolvedRows;
  const missingRows = useMemo(() => uniqueMissingRows(databaseSourceRows), [databaseSourceRows]);
  const originalRowByNumber = useMemo(() => {
    return new Map(originalResolvedRows.map((row) => [row.rowNumber, row]));
  }, [originalResolvedRows]);
  const editedRowCount = useMemo(() => {
    return countPreviewRowEdits(resolvedRows, originalResolvedRows);
  }, [originalResolvedRows, resolvedRows]);
  const reviewRows = useMemo(() => {
    return [...resolvedRows].sort((a, b) => {
      const aEdited = hasPreviewRowEdits(a, originalRowByNumber.get(a.rowNumber));
      const bEdited = hasPreviewRowEdits(b, originalRowByNumber.get(b.rowNumber));
      if (aEdited !== bEdited) return aEdited ? -1 : 1;
      return a.rowNumber - b.rowNumber;
    });
  }, [originalRowByNumber, resolvedRows]);
  const reviewDrafts = useMemo(() => {
    return orderDrafts
      .map((draft, index) => ({
        draft,
        index,
        editedCount: countPreviewRowEdits(draft.resolvedRows, draft.originalResolvedRows),
      }))
      .sort((a, b) => {
        if ((a.editedCount > 0) !== (b.editedCount > 0)) return a.editedCount > 0 ? -1 : 1;
        return a.index - b.index;
      });
  }, [orderDrafts]);

  const handleOrderUpload = async (file: File | null) => {
    if (!file) return;
    setUploadError(null);
    setUploadName(file.name);
    setMissingPromptOpen(false);
    setMissingReviewOpen(false);
    setMissingSaveError(null);

    try {
      let sheets;
      try {
        sheets = await readXlsxFile(file);
      } catch (error) {
        if (!isUnsupportedEmptyInlineStringError(error)) throw error;

        const compatibleFile = await normalizeEmptyInlineStringsForUpload(file);
        if (compatibleFile === file) throw error;
        sheets = await readXlsxFile(compatibleFile);
      }
      const preCutSheet = sheets.find((sheet) => normalizeHeader(sheet.sheet) === "precutparts");
      const standaloneSheet = sheets.find((sheet) => STANDALONE_BOARD_SHEET_ALIASES.has(normalizeHeader(sheet.sheet)));
      // read-excel-file does not preserve the workbook's sheet order, so the order
      // sheet is NOT reliably sheets[0] — it can hand back "Pre-Cut Parts" first,
      // which has no "ABC Item" column and makes every row fail to resolve (0 cabinets).
      // Select the order sheet by name: fresh templates use "Order Input", pipeline
      // re-exports use "Resolved Order"; otherwise fall back to the first non-helper sheet.
      const orderSheet =
        sheets.find((sheet) => {
          const name = normalizeHeader(sheet.sheet);
          return name === "orderinput" || name === "resolvedorder";
        }) ??
        sheets.find((sheet) => sheet !== preCutSheet && sheet !== standaloneSheet) ??
        sheets[0];
      const sheetRows = orderSheet?.data ?? [];
      const [headerRow, ...bodyRows] = sheetRows;
      if (!headerRow) throw new Error("No worksheet found");

      const headers = headerRow.map((cell) => asText(cell));
      const rows = bodyRows.reduce<Record<string, unknown>[]>((acc, row) => {
        const record: Record<string, unknown> = {};
        let hasValue = false;
        headers.forEach((header, index) => {
          if (!header) return;
          const value = asText(row[index]);
          record[header] = value;
          if (value) hasValue = true;
        });
        if (hasValue) acc.push(record);
        return acc;
      }, []);
      const preCutRows = recordsFromSheetRows(preCutSheet?.data ?? []);
      const standaloneRows = recordsFromSheetRows(standaloneSheet?.data ?? []);

      const resolved = resolveOrderRows(rows, catalogResolver, { applyQuantityOverrides: true });
      const standardResolved = resolveOrderRows(rows, catalogResolver, { applyQuantityOverrides: false });
      if (resolved.length === 0 && standaloneRows.length === 0) throw new Error("No rows found");
      const missing = uniqueMissingRows(standardResolved);
      const nextMissingDrafts = missing.map(buildMissingDraft);
      const draft: StandardCabinetOrderDraft = {
        id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
        filename: file.name,
        createdAt: new Date().toISOString(),
        uploadRows: rows,
        preCutRows,
        standaloneRows,
        resolvedRows: resolved,
        originalResolvedRows: resolved,
        standardResolvedRows: standardResolved,
        missingDrafts: nextMissingDrafts,
        submittedJobId: null,
      };
      replaceOrderDrafts((drafts) => [draft, ...drafts]);
      setActiveDraftId(draft.id);
      setUploadRows(rows);
      setPreCutRows(preCutRows);
      setStandaloneRows(standaloneRows);
      setResolvedRows(resolved);
      setOriginalResolvedRows(resolved);
      setStandardResolvedRows(standardResolved);
      setMissingDrafts(nextMissingDrafts);
      setMissingPromptOpen(missing.length > 0);
      setSubmittedJobId(null);
    } catch (error) {
      setActiveDraftId(null);
      setUploadRows([]);
      setPreCutRows([]);
      setStandaloneRows([]);
      setResolvedRows([]);
      setOriginalResolvedRows([]);
      setStandardResolvedRows([]);
      setMissingDrafts([]);
      setSubmittedJobId(null);
      setUploadError(error instanceof Error ? error.message : "Unable to read Excel file");
    }
  };

  const updatePreviewQuantity = (
    rowNumber: number,
    field: EditablePreviewQuantityField,
    value: string
  ) => {
    const nextValue = parsePreviewCount(value);
    setResolvedRows((rows) =>
      {
        const nextRows = rows.map((row) => (row.rowNumber === rowNumber ? { ...row, [field]: nextValue } : row));
        updateActiveDraft({ resolvedRows: nextRows });
        return nextRows;
      }
    );
  };

  const updatePreviewDimension = (
    rowNumber: number,
    field: EditablePreviewDimensionField,
    value: string
  ) => {
    const nextValue = parsePreviewDimension(value);
    setResolvedRows((rows) => {
      const nextRows = rows.map((row) => (row.rowNumber === rowNumber ? { ...row, [field]: nextValue } : row));
      updateActiveDraft({ resolvedRows: nextRows });
      return nextRows;
    });
  };

  const resetPreviewRow = (rowNumber: number) => {
    const original = originalRowByNumber.get(rowNumber);
    if (!original) return;
    setResolvedRows((rows) => {
      const nextRows = rows.map((row) =>
        row.rowNumber === rowNumber
          ? {
              ...row,
              width: original.width,
              height: original.height,
              depth: original.depth,
              doorQty: original.doorQty,
              hingeQty: original.hingeQty,
              adjustableShelfQty: original.adjustableShelfQty,
              fixedShelfQty: original.fixedShelfQty,
              drawerQty: original.drawerQty,
            }
          : row
      );
      updateActiveDraft({ resolvedRows: nextRows });
      return nextRows;
    });
  };

  const resetAllPreviewEdits = () => {
    setResolvedRows((rows) => {
      const nextRows = rows.map((row) => {
        const original = originalRowByNumber.get(row.rowNumber);
        return original
          ? {
              ...row,
              width: original.width,
              height: original.height,
              depth: original.depth,
              doorQty: original.doorQty,
              hingeQty: original.hingeQty,
              adjustableShelfQty: original.adjustableShelfQty,
              fixedShelfQty: original.fixedShelfQty,
              drawerQty: original.drawerQty,
            }
          : row;
      });
      updateActiveDraft({ resolvedRows: nextRows });
      return nextRows;
    });
  };

  const handleExportResolvedRows = async () => {
    if (resolvedRows.length === 0 && standaloneRows.length === 0) return;
    const baseName = uploadName.replace(/\.(xlsx|xls|csv)$/i, "") || "resolved_order";
    await writeXlsxFile(buildPipelineSheets(resolvedRows, preCutRows, standaloneRows)).toFile(`${baseName}_standard_cabinets.xlsx`);
    setExportMenuOpen(false);
  };

  const handleExportDetailedRows = async () => {
    if (resolvedRows.length === 0) return;
    const baseName = uploadName.replace(/\.(xlsx|xls|csv)$/i, "") || "resolved_order";
    await writeXlsxFile(buildDetailedSheetData(resolvedRows), {
      sheet: "Cabinet Details",
      columns: DETAILED_SHEET_COLUMNS,
    }).toFile(`${baseName}_cabinet_details.xlsx`);
    setExportMenuOpen(false);
  };

  const openMissingReview = () => {
    const nextDrafts = missingRows.map(buildMissingDraft);
    setMissingDrafts(nextDrafts);
    setMissingSaveError(null);
    setMissingPromptOpen(false);
    setMissingReviewOpen(nextDrafts.length > 0);
  };

  const updateMissingDraft = (
    id: string,
    field: keyof MissingCabinetDraft,
    value: string | boolean
  ) => {
    setMissingDrafts((drafts) => {
      const nextDrafts = drafts.map((draft) => (draft.id === id ? { ...draft, [field]: value } : draft));
      updateActiveDraft({ missingDrafts: nextDrafts });
      return nextDrafts;
    });
  };

  const selectedMissingRecords = () => {
    const records = missingDrafts
      .filter((draft) => draft.selected)
      .map(draftToCatalogRecord)
      .filter((record): record is CabinetCatalogRecord => Boolean(record));

    if (records.length === 0) {
      setMissingSaveError("No valid selected rows to add.");
      return null;
    }
    return records;
  };

  const applyMissingRecordsToCurrentUpload = (records: CabinetCatalogRecord[], rememberForSession: boolean) => {
    const nextAddedRecords = [...addedCatalogRecords, ...records];
    if (rememberForSession) {
      setAddedCatalogRecords(nextAddedRecords);
    }
    setMissingReviewOpen(false);
    setMissingPromptOpen(false);
    setMissingDrafts([]);
    if (uploadRows.length > 0) {
      const nextResolver = createCatalogResolver(nextAddedRecords);
      const nextResolved = resolveOrderRows(uploadRows, nextResolver, { applyQuantityOverrides: true });
      const nextStandardResolved = resolveOrderRows(uploadRows, nextResolver, { applyQuantityOverrides: false });
      setResolvedRows(nextResolved);
      setOriginalResolvedRows(nextResolved);
      setStandardResolvedRows(nextStandardResolved);
      updateActiveDraft({
        resolvedRows: nextResolved,
        originalResolvedRows: nextResolved,
        standardResolvedRows: nextStandardResolved,
        missingDrafts: [],
      });
    }
  };

  const handleUseMissingForUploadOnly = () => {
    const records = selectedMissingRecords();
    if (!records) return;
    setMissingSaveError(null);
    applyMissingRecordsToCurrentUpload(records, false);
  };

  const handleAddMissingToDatabase = async () => {
    const records = selectedMissingRecords();
    if (!records) return;

    setSavingMissing(true);
    setMissingSaveError(null);
    try {
      const response = await fetch("/api/cabinets/catalog", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ records }),
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(payload?.error || "Unable to add cabinets to database");
      }

      const added = (payload.added || []) as CabinetCatalogRecord[];
      applyMissingRecordsToCurrentUpload(added.length > 0 ? added : records, true);
    } catch (error) {
      setMissingSaveError(error instanceof Error ? error.message : "Unable to add cabinets to database");
    } finally {
      setSavingMissing(false);
    }
  };

  const openSubmitModal = () => {
    if (!hasPipelineData) return;
    setSubmitError(null);
    setSubmitOpen(true);
  };

  const handleSubmitToPipeline = async (settings: UploadSettings) => {
    setSubmitting(true);
    setSubmitError(null);
    try {
      // Guard against submitting an empty order. Only "ready" cabinet rows are
      // written to the "Resolved Order" sheet; standalone board rows are also
      // valid cutting demand.
      const readyCount = resolvedRows.filter((row) => row.status === "ready").length;
      if (readyCount === 0 && standaloneRows.length === 0) {
        throw new Error(
          "没有可裁切的柜体或单独板件。请重新上传订单文件后再提交——如果这是旧的解析记录，请先删除该记录并重新上传。"
        );
      }

      const blob = await writeXlsxFile(buildPipelineSheets(resolvedRows, preCutRows, standaloneRows)).toBlob();

      const baseName = uploadName.replace(/\.(xlsx|xls|csv)$/i, "") || "resolved_order";
      const filename = `${baseName}.xlsx`;

      const result = await submitOrder({ blob, filename, settings });
      setSubmitOpen(false);
      setSubmittedJobId(result.jobId);
      updateActiveDraft({ submittedJobId: result.jobId });
    } catch (e) {
      setSubmitError(e instanceof Error ? e.message : "Unknown error");
    } finally {
      setSubmitting(false);
    }
  };

  const handleDownloadTemplate = async () => {
    const data: SheetData = [
      [
        "ABC Item",
        "Unstandard Cabinets Name",
        "Qty",
        "W",
        "H",
        "D",
        "Box Color",
        "Grain Direction",
        "Grain Overrides",
        "Door Qty",
        "Hinge Qty",
        "Adjustable Shelf Qty",
        "Fixed Shelf Qty",
        "Drawer Qty",
        "CNC",
      ],
    ];
    const preCutData: SheetData = [
      PRE_CUT_PARTS_HEADERS,
      ["", "", ""],
    ];
    const standaloneData: SheetData = [
      STANDALONE_BOARD_HEADERS,
      ["", "", "", "", ""],
    ];
    await writeXlsxFile([
      {
        sheet: "Order Input",
        data,
        columns: [
        { width: 18 },
        { width: 28 },
        { width: 8 },
        { width: 8 },
        { width: 8 },
        { width: 8 },
        { width: 16 },
        { width: 16 },
        { width: 32 },
        { width: 10 },
        { width: 10 },
        { width: 20 },
        { width: 18 },
        { width: 12 },
        { width: 28 },
        ],
      },
      {
        sheet: "Pre-Cut Parts",
        data: preCutData,
        columns: PRE_CUT_PARTS_COLUMNS,
      },
      {
        sheet: STANDALONE_BOARD_SHEET_NAME,
        data: standaloneData,
        columns: STANDALONE_BOARD_COLUMNS,
      },
    ]).toFile("standard_cabinet_order_template.xlsx");
  };

  return (
    <div className="w-full space-y-6 py-4">
      <div className="flex flex-col gap-2">
        <h1 className="text-[32px] font-semibold tracking-tight">Standard Cabinets Database</h1>
        <p className="text-apple-gray text-[15px]">
          ABC Item dimensions, prices, and production parameters.
        </p>
      </div>

      <div className="bg-card rounded-xl shadow-apple border border-border overflow-hidden">
        <div className="p-5 border-b border-border flex flex-col xl:flex-row gap-4 xl:items-center xl:justify-between">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-lg bg-apple-blue/10 text-apple-blue flex items-center justify-center shrink-0">
              <FileSpreadsheet size={19} />
            </div>
            <div>
              <h2 className="text-[18px] font-semibold tracking-tight">Order Excel Resolver</h2>
              <div className="text-[13px] text-apple-gray mt-0.5">
                ABC Item, Unstandard Cabinets Name, Qty, Box Color
              </div>
            </div>
          </div>

          <div className="flex flex-col sm:flex-row gap-2">
            <button
              type="button"
              onClick={() => void handleDownloadTemplate()}
              className="h-10 px-4 rounded-lg bg-black/[0.04] hover:bg-black/[0.08] text-[13px] font-medium flex items-center justify-center gap-2 transition-colors"
            >
              <Download size={16} />
              Template
            </button>
            <label className="h-10 px-4 rounded-lg bg-apple-blue text-white text-[13px] font-medium flex items-center justify-center gap-2 cursor-pointer hover:bg-apple-blue/90 transition-colors">
              <Upload size={16} />
              Upload Excel
              <input
                type="file"
                accept=".xlsx"
                className="hidden"
                onChange={(event) => {
                  void handleOrderUpload(event.target.files?.[0] ?? null);
                  event.currentTarget.value = "";
                }}
              />
            </label>
            <div className="relative">
              <button
                type="button"
                onClick={() => setExportMenuOpen((open) => !open)}
                disabled={!hasPipelineData}
                className="h-10 px-4 rounded-lg bg-apple-green text-white text-[13px] font-medium flex items-center justify-center gap-2 transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
              >
                <Download size={16} />
                Export Result
              </button>
              {exportMenuOpen && hasPipelineData && (
                <div className="absolute right-0 top-11 z-20 w-56 rounded-lg border border-border bg-white shadow-apple overflow-hidden">
                  <button
                    type="button"
                    onClick={() => void handleExportResolvedRows()}
                    className="w-full px-4 py-3 text-left text-[13px] hover:bg-black/[0.04] transition-colors"
                  >
                    Current pipeline data
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleExportDetailedRows()}
                    className="w-full px-4 py-3 text-left text-[13px] hover:bg-black/[0.04] transition-colors"
                  >
                    Detailed cabinet data
                  </button>
                </div>
              )}
            </div>
            <button
              type="button"
              onClick={openSubmitModal}
              disabled={!hasPipelineData}
              className="h-10 px-4 rounded-lg bg-apple-blue text-white text-[13px] font-medium flex items-center justify-center gap-2 transition-colors disabled:opacity-45 disabled:cursor-not-allowed"
            >
              <Send size={16} />
              Submit to Pipeline
            </button>
          </div>
        </div>

        {orderDrafts.length > 0 && (
          <div className="px-5 py-4 border-b border-border bg-black/[0.015]">
            <div className="flex items-center justify-between gap-3 mb-3">
              <div className="text-[13px] font-semibold text-foreground">Uploaded Orders</div>
              <div className="text-[12px] text-apple-gray">{orderDrafts.length} saved locally</div>
            </div>
            <div className="flex gap-2 overflow-x-auto pb-1">
              {reviewDrafts.map(({ draft, editedCount }) => {
                const stats = summarizeDraftRows(draft.resolvedRows);
                const isActive = draft.id === activeDraftId;
                const isEdited = editedCount > 0;
                return (
                  <div
                    key={draft.id}
                    role="button"
                    tabIndex={0}
                    onClick={() => handleSelectDraft(draft.id)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter" || event.key === " ") {
                        event.preventDefault();
                        handleSelectDraft(draft.id);
                      }
                    }}
                    className={clsx(
                      "min-w-[260px] cursor-pointer rounded-lg border px-3 py-2 text-left transition-colors",
                      isEdited && "bg-apple-orange/5",
                      isActive
                        ? "border-apple-blue shadow-[0_0_0_1px_rgba(0,113,227,0.18)]"
                        : isEdited
                          ? "border-apple-orange/55 bg-apple-orange/5 hover:border-apple-orange"
                          : "border-border bg-white hover:border-apple-blue/40"
                    )}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="truncate text-[13px] font-semibold text-foreground">{draft.filename}</div>
                        <div className="mt-0.5 text-[11px] text-apple-gray">{formatDraftTime(draft.createdAt)}</div>
                      </div>
                      {draft.submittedJobId && (
                        <span className="shrink-0 rounded-md bg-apple-blue/10 px-2 py-1 text-[10px] font-semibold uppercase text-apple-blue">
                          Submitted
                        </span>
                      )}
                      {isEdited && (
                        <span className="shrink-0 rounded-md bg-apple-orange/15 px-2 py-1 text-[10px] font-semibold uppercase text-apple-orange">
                          Edited {editedCount}
                        </span>
                      )}
                    </div>
                    <div className="mt-2 flex flex-wrap gap-1.5 text-[11px]">
                      <span className="rounded-md bg-black/[0.04] px-2 py-1 text-apple-gray">Rows {stats.total}</span>
                      <span className="rounded-md bg-apple-green/10 px-2 py-1 text-apple-green">Ready {stats.ready}</span>
                      {draft.standaloneRows.length > 0 && (
                        <span className="rounded-md bg-apple-green/10 px-2 py-1 text-apple-green">Standalone {draft.standaloneRows.length}</span>
                      )}
                      {stats.missingDatabase > 0 && (
                        <span className="rounded-md bg-apple-orange/10 px-2 py-1 text-apple-orange">Missing {stats.missingDatabase}</span>
                      )}
                      {stats.error > 0 && (
                        <span className="rounded-md bg-apple-red/10 px-2 py-1 text-apple-red">Error {stats.error}</span>
                      )}
                    </div>
                    <div className="mt-2 flex justify-end">
                      <button
                        type="button"
                        onClick={(event) => {
                          event.stopPropagation();
                          handleDeleteDraft(draft.id);
                        }}
                        className="rounded-md px-2 py-1 text-[11px] font-medium text-apple-gray hover:bg-black/[0.05]"
                      >
                        Delete
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {(hasPipelineData || uploadError) && (
          <div className="p-5 space-y-4">
            {uploadError && (
              <div className="rounded-lg border border-apple-red/20 bg-apple-red/5 p-3 text-[13px] text-apple-red flex items-start gap-2">
                <AlertCircle size={16} className="mt-0.5 shrink-0" />
                <span>{uploadError}</span>
              </div>
            )}

            {submittedJobId && (
              <div className="rounded-lg border border-apple-blue/20 bg-apple-blue/5 p-3 text-[13px] flex items-start gap-2">
                <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-apple-blue" />
                <div className="flex-1 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                  <span className="text-foreground">
                    Order submitted: <span className="font-mono font-semibold">{submittedJobId}</span>
                  </span>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => router.push("/orders")}
                      className="h-7 px-3 rounded-md bg-apple-blue text-white text-[12px] font-medium hover:bg-apple-blue/90 transition-colors"
                    >
                      View in Orders
                    </button>
                    <button
                      type="button"
                      onClick={() => setSubmittedJobId(null)}
                      className="h-7 px-3 rounded-md bg-black/[0.05] text-apple-gray text-[12px] font-medium hover:bg-black/[0.1] transition-colors"
                    >
                      Dismiss
                    </button>
                  </div>
                </div>
              </div>
            )}

            {hasPipelineData && (
              <>
                <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
                  <div className="text-[13px] text-apple-gray">
                    {uploadName || "Uploaded file"}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <StatPill label="Rows" value={uploadStats.total} />
                    <StatPill label="Ready" value={uploadStats.ready} tone="green" />
                    <StatPill label="Skip" value={uploadStats.skip} tone="gray" />
                    <StatPill label="Missing DB" value={uploadStats.missingDatabase} tone="orange" />
                    <StatPill label="Error" value={uploadStats.error} tone="red" />
                    <StatPill label="Standalone" value={standaloneRows.length} tone={standaloneRows.length > 0 ? "green" : "gray"} />
                    <StatPill label="Edited" value={editedRowCount} tone={editedRowCount > 0 ? "orange" : "gray"} />
                  </div>
                </div>

                {missingPromptOpen && missingRows.length > 0 && (
                  <div className="rounded-lg border border-apple-orange/25 bg-apple-orange/5 p-3 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
                    <div className="text-[13px] text-foreground">
                      Found <span className="font-semibold">{missingRows.length}</span> cabinet name{missingRows.length === 1 ? "" : "s"} not in database.
                    </div>
                    <div className="flex gap-2">
                      <button
                        type="button"
                        onClick={openMissingReview}
                        className="h-8 px-3 rounded-md bg-apple-orange text-white text-[12px] font-medium hover:bg-apple-orange/90 transition-colors"
                      >
                        Review
                      </button>
                      <button
                        type="button"
                        onClick={() => setMissingPromptOpen(false)}
                        className="h-8 px-3 rounded-md bg-black/[0.05] text-apple-gray text-[12px] font-medium hover:bg-black/[0.1] transition-colors"
                      >
                        Later
                      </button>
                    </div>
                  </div>
                )}

                {!missingPromptOpen && missingRows.length > 0 && (
                  <div className="flex justify-end gap-2">
                    {editedRowCount > 0 && (
                      <button
                        type="button"
                        onClick={resetAllPreviewEdits}
                        className="h-9 px-3 rounded-lg bg-black/[0.05] text-apple-gray text-[13px] font-semibold hover:bg-black/[0.1] transition-colors"
                      >
                        Reset Edits
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={openMissingReview}
                      className="h-9 px-3 rounded-lg bg-apple-orange/10 text-apple-orange text-[13px] font-semibold hover:bg-apple-orange/15 transition-colors"
                    >
                      Review Missing Items
                    </button>
                  </div>
                )}

                {(missingPromptOpen || missingRows.length === 0) && editedRowCount > 0 && (
                  <div className="flex justify-end">
                    <button
                      type="button"
                      onClick={resetAllPreviewEdits}
                      className="h-9 px-3 rounded-lg bg-black/[0.05] text-apple-gray text-[13px] font-semibold hover:bg-black/[0.1] transition-colors"
                    >
                      Reset Edits
                    </button>
                  </div>
                )}

                {editedRowCount > 0 && (
                  <div className="rounded-lg border border-apple-orange/20 bg-apple-orange/5 px-3 py-2 text-[12px] font-medium text-apple-orange">
                    Edited rows are pinned to the top. Orange fields are manually changed values.
                  </div>
                )}

                <div className="max-h-[65vh] overflow-auto border border-border rounded-lg">
                  <table className="w-full min-w-[1740px] text-left">
                    <thead className="bg-black/[0.02] border-b border-border">
                      <tr>
                        <TableHeader sticky align="right">No.</TableHeader>
                        <TableHeader sticky>ABC Item</TableHeader>
                        <TableHeader sticky>Unstandard Cabinets Name</TableHeader>
                        <TableHeader sticky align="right">W</TableHeader>
                        <TableHeader sticky align="right">H</TableHeader>
                        <TableHeader sticky align="right">D</TableHeader>
                        <TableHeader sticky align="right">Qty</TableHeader>
                        <TableHeader sticky align="right">Door</TableHeader>
                        <TableHeader sticky align="right">Hinge</TableHeader>
                        <TableHeader sticky align="right">Adj Shelf</TableHeader>
                        <TableHeader sticky align="right">Fixed Shelf</TableHeader>
                        <TableHeader sticky align="right">Drawer</TableHeader>
                        <TableHeader sticky>Box Color</TableHeader>
                        <TableHeader sticky>Grain</TableHeader>
                        <TableHeader sticky>Grain Overrides</TableHeader>
                        <TableHeader sticky>Type</TableHeader>
                        <TableHeader sticky>Status</TableHeader>
                        <TableHeader sticky align="right">Edit</TableHeader>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {reviewRows.slice(0, 80).map((row) => {
                        const original = originalRowByNumber.get(row.rowNumber);
                        const isEdited = hasPreviewRowEdits(row, original);
                        return (
                          <tr
                            key={`${row.rowNumber}-${row.abcItem}-${row.cabinetName}`}
                            className={clsx(
                              "hover:bg-black/[0.015]",
                              isEdited && "bg-apple-orange/5 shadow-[inset_3px_0_0_rgba(255,149,0,0.85)]"
                            )}
                          >
                            <td
                              className="py-3 px-4 text-right font-mono text-[12px] font-semibold text-apple-gray whitespace-nowrap"
                              title={`Original upload row ${row.rowNumber}`}
                            >
                              {row.rowNumber - 1}
                            </td>
                            <td className="py-3 px-4 font-mono text-[13px] font-semibold whitespace-nowrap">
                              {row.abcItem || `Row ${row.rowNumber}`}
                            </td>
                            <td className="py-3 px-4 font-mono text-[13px] whitespace-nowrap">
                              {row.unstandardCabinetName || "N/A"}
                            </td>
                            <td className="py-2 px-3 min-w-[88px]">
                              <PreviewDimensionInput
                                value={row.width}
                                edited={!!original && row.width !== original.width}
                                onChange={(value) => updatePreviewDimension(row.rowNumber, "width", value)}
                              />
                            </td>
                            <td className="py-2 px-3 min-w-[88px]">
                              <PreviewDimensionInput
                                value={row.height}
                                edited={!!original && row.height !== original.height}
                                onChange={(value) => updatePreviewDimension(row.rowNumber, "height", value)}
                              />
                            </td>
                            <td className="py-2 px-3 min-w-[88px]">
                              <PreviewDimensionInput
                                value={row.depth}
                                edited={!!original && row.depth !== original.depth}
                                onChange={(value) => updatePreviewDimension(row.rowNumber, "depth", value)}
                              />
                            </td>
                            <td className="py-3 px-4 text-[13px] text-right">{row.qty}</td>
                            <td className="py-2 px-3 min-w-[92px]">
                              <PreviewQuantityInput
                                value={row.doorQty}
                                edited={!!original && row.doorQty !== original.doorQty}
                                onChange={(value) => updatePreviewQuantity(row.rowNumber, "doorQty", value)}
                              />
                            </td>
                            <td className="py-2 px-3 min-w-[92px]">
                              <PreviewQuantityInput
                                value={row.hingeQty}
                                edited={!!original && row.hingeQty !== original.hingeQty}
                                onChange={(value) => updatePreviewQuantity(row.rowNumber, "hingeQty", value)}
                              />
                            </td>
                            <td className="py-2 px-3 min-w-[102px]">
                              <PreviewQuantityInput
                                value={row.adjustableShelfQty}
                                edited={!!original && row.adjustableShelfQty !== original.adjustableShelfQty}
                                onChange={(value) => updatePreviewQuantity(row.rowNumber, "adjustableShelfQty", value)}
                              />
                            </td>
                            <td className="py-2 px-3 min-w-[102px]">
                              <PreviewQuantityInput
                                value={row.fixedShelfQty}
                                edited={!!original && row.fixedShelfQty !== original.fixedShelfQty}
                                onChange={(value) => updatePreviewQuantity(row.rowNumber, "fixedShelfQty", value)}
                              />
                            </td>
                            <td className="py-2 px-3 min-w-[92px]">
                              <PreviewQuantityInput
                                value={row.drawerQty}
                                edited={!!original && row.drawerQty !== original.drawerQty}
                                onChange={(value) => updatePreviewQuantity(row.rowNumber, "drawerQty", value)}
                              />
                            </td>
                            <td className="py-3 px-4 text-[13px] whitespace-nowrap">{row.boxColor}</td>
                            <td className="py-3 px-4 text-[13px] font-semibold whitespace-nowrap">{row.grainDirection || "LG (default)"}</td>
                            <td className="py-3 px-4 text-[12px] font-mono whitespace-nowrap">{row.grainOverrides || "--"}</td>
                            <td className="py-3 px-4 text-[13px] whitespace-nowrap">{row.type || "N/A"}</td>
                            <td className="py-3 px-4 text-[13px]">
                              <StatusBadge status={row.status} source={row.source} message={row.message} />
                            </td>
                            <td className="py-3 px-4 text-right">
                              {isEdited ? (
                                <button
                                  type="button"
                                  onClick={() => resetPreviewRow(row.rowNumber)}
                                  className="h-7 px-2 rounded-md bg-black/[0.05] text-apple-gray text-[12px] font-medium hover:bg-black/[0.1] transition-colors"
                                >
                                  Reset
                                </button>
                              ) : (
                                <span className="text-[12px] text-apple-gray">--</span>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                {resolvedRows.length > 80 && (
                  <div className="text-[13px] text-apple-gray">
                    Showing first 80 of {resolvedRows.length.toLocaleString()} resolved rows.
                  </div>
                )}
              </>
            )}
          </div>
        )}
      </div>

      <div className="bg-card rounded-xl shadow-apple border border-border overflow-hidden">
        <div className="p-5 border-b border-border">
          <div className="relative w-full">
            <Search size={18} className="absolute left-4 top-1/2 -translate-y-1/2 text-apple-gray" />
            <input
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Search ABC Item / Category"
              className="w-full h-11 rounded-lg border border-border bg-white pl-11 pr-4 text-[14px] outline-none focus:border-apple-blue"
            />
          </div>
        </div>

        {resolution && (
          <div
            className={clsx(
              "mx-5 mt-5 rounded-xl border p-4",
              resolution.resolved
                ? "border-apple-green/20 bg-apple-green/5"
                : "border-apple-red/20 bg-apple-red/5"
            )}
          >
            {resolution.resolved ? (
              <div className="flex flex-col xl:flex-row xl:items-center xl:justify-between gap-4">
                <div className="flex items-start gap-3">
                  <div className="w-9 h-9 rounded-lg bg-apple-green/10 text-apple-green flex items-center justify-center shrink-0">
                    <CheckCircle2 size={18} />
                  </div>
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[15px] font-semibold">{resolution.abcItem}</span>
                      <span
                        className={clsx(
                          "px-2 py-1 rounded-md text-[11px] font-semibold uppercase",
                          resolution.source === "database"
                            ? "bg-apple-blue/10 text-apple-blue"
                            : "bg-apple-orange/10 text-apple-orange"
                        )}
                      >
                        {resolution.source === "database" ? "database" : "inferred"}
                      </span>
                    </div>
                    <div className="text-[13px] text-apple-gray mt-1 uppercase">{resolution.type}</div>
                  </div>
                </div>

                <div className="grid grid-cols-3 gap-3 min-w-full xl:min-w-[420px]">
                  <DimensionCell label="W" value={formatInches(resolution.width)} />
                  <DimensionCell label="H" value={formatInches(resolution.height)} />
                  <DimensionCell label="D" value={formatInches(resolution.depth)} />
                </div>
              </div>
            ) : (
              <div className="flex items-start gap-3 text-apple-red">
                <AlertCircle size={18} className="mt-0.5 shrink-0" />
                <div>
                  <div className="font-mono text-[14px] font-semibold">{resolution.normalizedItem || query}</div>
                  <div className="text-[13px] mt-1">{resolution.error}</div>
                </div>
              </div>
            )}
          </div>
        )}

      </div>

      {submitOpen && (
        <CutSettingsModal
          filename={uploadName || "resolved_order.xlsx"}
          submitting={submitting}
          error={submitError}
          onCancel={() => { if (!submitting) setSubmitOpen(false); }}
          onConfirm={handleSubmitToPipeline}
        />
      )}

      {missingReviewOpen && (
        <MissingCabinetModal
          drafts={missingDrafts}
          saving={savingMissing}
          error={missingSaveError}
          onChange={updateMissingDraft}
          onCancel={() => { if (!savingMissing) setMissingReviewOpen(false); }}
          onUseForUpload={handleUseMissingForUploadOnly}
          onAddToDatabase={() => void handleAddMissingToDatabase()}
        />
      )}
    </div>
  );
}

function DraftInput({
  value,
  onChange,
  className,
}: {
  value: string;
  onChange: (value: string) => void;
  className?: string;
}) {
  return (
    <input
      value={value}
      onChange={(event) => onChange(event.target.value)}
      className={clsx(
        "h-8 w-full rounded-md border border-border bg-white px-2 text-[12px] outline-none focus:border-apple-blue",
        className
      )}
    />
  );
}

function PreviewQuantityInput({
  value,
  edited,
  onChange,
}: {
  value: number;
  edited: boolean;
  onChange: (value: string) => void;
}) {
  return (
    <input
      type="number"
      min={0}
      step={1}
      value={value}
      title={edited ? "Manually edited value" : undefined}
      onChange={(event) => onChange(event.target.value)}
      className={clsx(
        "h-8 w-full rounded-md border bg-white px-2 text-right text-[13px] font-mono outline-none transition-colors focus:border-apple-blue",
        edited
          ? "border-apple-orange bg-apple-orange/15 font-semibold text-apple-orange shadow-[0_0_0_1px_rgba(255,149,0,0.28)]"
          : "border-border"
      )}
    />
  );
}

function PreviewDimensionInput({
  value,
  edited,
  onChange,
}: {
  value: number | "";
  edited: boolean;
  onChange: (value: string) => void;
}) {
  return (
    <input
      type="number"
      min={0}
      step="any"
      value={value === "" ? "" : value}
      title={edited ? "Manually edited value" : undefined}
      onChange={(event) => onChange(event.target.value)}
      className={clsx(
        "h-8 w-full rounded-md border bg-white px-2 text-right text-[13px] font-mono outline-none transition-colors focus:border-apple-blue",
        edited
          ? "border-apple-orange bg-apple-orange/15 font-semibold text-apple-orange shadow-[0_0_0_1px_rgba(255,149,0,0.28)]"
          : "border-border"
      )}
    />
  );
}

function MissingCabinetModal({
  drafts,
  saving,
  error,
  onChange,
  onCancel,
  onUseForUpload,
  onAddToDatabase,
}: {
  drafts: MissingCabinetDraft[];
  saving: boolean;
  error: string | null;
  onChange: (id: string, field: keyof MissingCabinetDraft, value: string | boolean) => void;
  onCancel: () => void;
  onUseForUpload: () => void;
  onAddToDatabase: () => void;
}) {
  const selectedCount = drafts.filter((draft) => draft.selected).length;
  return (
    <div className="fixed inset-0 z-50 bg-black/30 backdrop-blur-sm flex items-center justify-center p-4">
      <div className="w-full max-w-[1200px] max-h-[86vh] rounded-xl border border-border bg-white shadow-apple flex flex-col overflow-hidden">
        <div className="p-5 border-b border-border flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div>
            <h2 className="text-[18px] font-semibold tracking-tight">Add Missing Cabinets</h2>
            <div className="text-[13px] text-apple-gray mt-0.5">
              {selectedCount} selected of {drafts.length}
            </div>
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={onCancel}
              disabled={saving}
              className="h-9 px-4 rounded-lg bg-black/[0.05] text-[13px] font-medium hover:bg-black/[0.1] transition-colors disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={onUseForUpload}
              disabled={saving || selectedCount === 0}
              className="h-9 px-4 rounded-lg bg-black/[0.05] text-[13px] font-medium hover:bg-black/[0.1] transition-colors disabled:opacity-50"
            >
              Use For This Upload
            </button>
            <button
              type="button"
              onClick={onAddToDatabase}
              disabled={saving || selectedCount === 0}
              className="h-9 px-4 rounded-lg bg-apple-blue text-white text-[13px] font-medium hover:bg-apple-blue/90 transition-colors disabled:opacity-50"
            >
              {saving ? "Saving..." : "Add to Standard Database"}
            </button>
          </div>
        </div>

        {error && (
          <div className="mx-5 mt-4 rounded-lg border border-apple-red/20 bg-apple-red/5 p-3 text-[13px] text-apple-red">
            {error}
          </div>
        )}

        <div className="p-5 overflow-auto">
          <table className="w-full min-w-[2200px] text-left">
            <thead className="bg-black/[0.02] border-y border-border">
              <tr>
                <TableHeader>Add</TableHeader>
                <TableHeader>ABC Item</TableHeader>
                <TableHeader>Unstandard Cabinets Name</TableHeader>
                <TableHeader>Type</TableHeader>
                <TableHeader align="right">W in</TableHeader>
                <TableHeader align="right">H in</TableHeader>
                <TableHeader align="right">D in</TableHeader>
                <TableHeader align="right">Qty</TableHeader>
                <TableHeader align="right">Door Qty</TableHeader>
                <TableHeader align="right">Hinge Qty</TableHeader>
                <TableHeader align="right">Adj Shelf</TableHeader>
                <TableHeader align="right">Fixed Shelf</TableHeader>
                <TableHeader align="right">Drawer Qty</TableHeader>
                <TableHeader align="right">Door Panel Area</TableHeader>
                <TableHeader align="right">Box Area</TableHeader>
                <TableHeader align="right">Edge banding Length</TableHeader>
                <TableHeader>Edge finished</TableHeader>
                <TableHeader>Door Panel Color</TableHeader>
                <TableHeader>Box Color</TableHeader>
                <TableHeader>Special Hardware</TableHeader>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {drafts.map((draft) => (
                <tr key={draft.id}>
                  <td className="py-2 px-4">
                    <input
                      type="checkbox"
                      checked={draft.selected}
                      onChange={(event) => onChange(draft.id, "selected", event.target.checked)}
                      className="h-4 w-4"
                    />
                  </td>
                  <td className="py-2 px-4 min-w-[160px]">
                    <DraftInput value={draft.abcItem} onChange={(value) => onChange(draft.id, "abcItem", value)} />
                  </td>
                  <td className="py-2 px-4 min-w-[220px]">
                    <DraftInput value={draft.unstandardCabinetName} onChange={(value) => onChange(draft.id, "unstandardCabinetName", value)} />
                  </td>
                  <td className="py-2 px-4 min-w-[120px]">
                    <select
                      value={draft.type}
                      onChange={(event) => onChange(draft.id, "type", event.target.value)}
                      className="h-8 w-full rounded-md border border-border bg-white px-2 text-[12px] outline-none focus:border-apple-blue"
                    >
                      <option value="" disabled>-- select --</option>
                      <option value="base">base</option>
                      <option value="wall">wall</option>
                      <option value="tall">tall</option>
                      <option value="skip">skip</option>
                    </select>
                  </td>
                  <td className="py-2 px-4 min-w-[100px]"><DraftInput className="text-right" value={draft.width} onChange={(value) => onChange(draft.id, "width", value)} /></td>
                  <td className="py-2 px-4 min-w-[100px]"><DraftInput className="text-right" value={draft.height} onChange={(value) => onChange(draft.id, "height", value)} /></td>
                  <td className="py-2 px-4 min-w-[100px]"><DraftInput className="text-right" value={draft.depth} onChange={(value) => onChange(draft.id, "depth", value)} /></td>
                  <td className="py-2 px-4 min-w-[100px]"><DraftInput className="text-right" value={draft.qty} onChange={(value) => onChange(draft.id, "qty", value)} /></td>
                  <td className="py-2 px-4 min-w-[100px]"><DraftInput className="text-right" value={draft.doorQty} onChange={(value) => onChange(draft.id, "doorQty", value)} /></td>
                  <td className="py-2 px-4 min-w-[100px]"><DraftInput className="text-right" value={draft.hingeQty} onChange={(value) => onChange(draft.id, "hingeQty", value)} /></td>
                  <td className="py-2 px-4 min-w-[100px]"><DraftInput className="text-right" value={draft.adjustableShelfQty} onChange={(value) => onChange(draft.id, "adjustableShelfQty", value)} /></td>
                  <td className="py-2 px-4 min-w-[100px]"><DraftInput className="text-right" value={draft.fixedShelfQty} onChange={(value) => onChange(draft.id, "fixedShelfQty", value)} /></td>
                  <td className="py-2 px-4 min-w-[100px]"><DraftInput className="text-right" value={draft.drawerQty} onChange={(value) => onChange(draft.id, "drawerQty", value)} /></td>
                  <td className="py-2 px-4 min-w-[140px]"><DraftInput className="text-right" value={draft.doorPanelArea} onChange={(value) => onChange(draft.id, "doorPanelArea", value)} /></td>
                  <td className="py-2 px-4 min-w-[140px]"><DraftInput className="text-right" value={draft.boxArea} onChange={(value) => onChange(draft.id, "boxArea", value)} /></td>
                  <td className="py-2 px-4 min-w-[160px]"><DraftInput className="text-right" value={draft.edgeBandingLength} onChange={(value) => onChange(draft.id, "edgeBandingLength", value)} /></td>
                  <td className="py-2 px-4 min-w-[160px]"><DraftInput value={draft.edgeFinished} onChange={(value) => onChange(draft.id, "edgeFinished", value)} /></td>
                  <td className="py-2 px-4 min-w-[160px]"><DraftInput value={draft.doorPanelColor} onChange={(value) => onChange(draft.id, "doorPanelColor", value)} /></td>
                  <td className="py-2 px-4 min-w-[160px]"><DraftInput value={draft.boxColor} onChange={(value) => onChange(draft.id, "boxColor", value)} /></td>
                  <td className="py-2 px-4 min-w-[180px]"><DraftInput value={draft.specialHardware} onChange={(value) => onChange(draft.id, "specialHardware", value)} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function DimensionCell({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-white border border-border px-4 py-3">
      <div className="text-[11px] uppercase text-apple-gray font-semibold">{label}</div>
      <div className="text-[18px] font-semibold mt-1">{value}</div>
    </div>
  );
}

function TableHeader({
  children,
  align = "left",
  sticky = false,
}: {
  children: ReactNode;
  align?: "left" | "right";
  sticky?: boolean;
}) {
  return (
    <th
      className={clsx(
        "py-3 px-4 text-[11px] uppercase tracking-wide text-apple-gray font-semibold whitespace-nowrap",
        sticky && "sticky top-0 z-20 bg-[#f9f9f9] shadow-[inset_0_-1px_0_rgba(0,0,0,0.08)]",
        align === "right" && "text-right"
      )}
    >
      {children}
    </th>
  );
}

function StatPill({
  label,
  value,
  tone = "gray",
}: {
  label: string;
  value: number;
  tone?: "gray" | "green" | "red" | "orange";
}) {
  return (
    <div
      className={clsx(
        "h-8 px-3 rounded-lg text-[12px] font-semibold flex items-center gap-2",
        tone === "green" && "bg-apple-green/10 text-apple-green",
        tone === "red" && "bg-apple-red/10 text-apple-red",
        tone === "orange" && "bg-apple-orange/10 text-apple-orange",
        tone === "gray" && "bg-black/[0.04] text-apple-gray"
      )}
    >
      <span>{label}</span>
      <span>{value.toLocaleString()}</span>
    </div>
  );
}

function StatusBadge({
  status,
  source,
  message,
}: {
  status: ResolvedOrderStatus;
  source: string;
  message: string;
}) {
  const label = status === "ready" ? source || "ready" : status;
  const isMissingDatabase = status === "ready" && source === "inferred";
  return (
    <span
      title={message || label}
      className={clsx(
        "inline-flex max-w-[180px] items-center rounded-md px-2 py-1 text-[11px] font-semibold uppercase",
        status === "ready" && !isMissingDatabase && "bg-apple-green/10 text-apple-green",
        isMissingDatabase && "bg-apple-orange/10 text-apple-orange",
        status === "skip" && "bg-black/[0.05] text-apple-gray",
        status === "error" && "bg-apple-red/10 text-apple-red"
      )}
    >
      <span className="truncate">{message || label}</span>
    </span>
  );
}
