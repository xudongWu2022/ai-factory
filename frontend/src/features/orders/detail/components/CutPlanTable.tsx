"use client";

import React, { useMemo, useRef } from "react";
import { Printer } from "lucide-react";
import { isStackAlgorithm, isVerticalRipAlgorithm } from "@/lib/order_actions";
import type { Board, CutResult, RecoveryCuttingBoard, T0RipStackStage, WasteBlock } from "./types";
import { boardFingerprint, getRipWidth, nominalStockWidthForBoard, parseBoardDims } from "./utils";
import { T0SheetCard } from "./T0SheetCard";
import { colorLabel, DEFAULT_BOX_COLOR, useBoxColors } from "@/lib/box_colors";
import { useLanguage } from "@/lib/i18n";
import { compareT0RipOrder, compareT1StackOrder, strongestStackQty } from "./cutPlanSequence";
import { sharedRipGroupPrintStyle } from "./cutPlanPrintPagination";
import {
  countBladeActionsInGroups,
  countBladeActionsInRows,
  countBladeActionsInSteps,
  countSharedRipBladeActions,
} from "./cutPlanBladeActions";
import {
  flattenCutPlanT1BoardOrder,
  type CuttingLayoutOrder,
} from "./cuttingLayoutOrder";
import { buildChainedEndTrimTakes } from "./cutPlanEndTrim";

const PRINT_FONT_STACK = [
  '"PingFang SC"',
  '"Hiragino Sans GB"',
  '"Microsoft YaHei"',
  '"Noto Sans CJK SC"',
  '"Noto Sans SC"',
  '"Source Han Sans SC"',
  '"Heiti SC"',
  '"SimHei"',
  '"WenQuanYi Micro Hei"',
  "-apple-system",
  "BlinkMacSystemFont",
  '"SF Pro Text"',
  '"Segoe UI"',
  '"Helvetica Neue"',
  "Arial",
  "sans-serif",
].join(", ");

async function waitForPrintWindowReady(printWindow: Window): Promise<void> {
  const styleLinks = Array.from(
    printWindow.document.querySelectorAll<HTMLLinkElement>('link[rel="stylesheet"]'),
  );
  await Promise.all(styleLinks.map((link) => new Promise<void>((resolve) => {
    if (link.sheet) {
      resolve();
      return;
    }
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      printWindow.clearTimeout(timeoutId);
      resolve();
    };
    const timeoutId = printWindow.setTimeout(finish, 3000);
    link.addEventListener("load", finish, { once: true });
    link.addEventListener("error", finish, { once: true });
  })));

  if (printWindow.document.fonts) {
    await Promise.race([
      printWindow.document.fonts.ready,
      new Promise<void>((resolve) => printWindow.setTimeout(resolve, 1500)),
    ]);
  }

  await new Promise<void>((resolve) => {
    printWindow.requestAnimationFrame(() => printWindow.requestAnimationFrame(() => resolve()));
  });
}

const T0_RAW_LENGTH_MM = 2438.4;
const T0_RAW_WIDTH_MM = 1219.2;
const SAW_KERF_MM = 3.2;

const WASTE_CATEGORY_DEFS = [
  { key: "under8", min: 90, max: 8 * 25.4 },
  { key: "8to12", min: 8 * 25.4, max: 12 * 25.4 },
  { key: "12to18", min: 12 * 25.4, max: 18 * 25.4 },
  { key: "18to24", min: 18 * 25.4, max: 24 * 25.4 },
];

type LocaleKey = "en" | "zh" | "es";

interface CutPlanT0Recovered {
  width?: number;
  board_type?: string;
  label?: string;
}

interface CutPlanT0Sheet {
  sheet_id: string;
  strips?: Array<{ strip_width?: number; width?: number; target_width?: number }>;
  recovered_strips?: CutPlanT0Recovered[];
  layout_orientation?: "portrait_width_axis" | "landscape_long_axis";
  trim_loss?: number;
  remaining_width?: number;
  waste_width?: number;
  /** Number of physical T0 raw sheets stacked together (叠切). Defaults to 1. */
  t0_sheet_stack?: number;
  /** Common raw-sheet rip stack (共同叠切); sheets separate after these widths. */
  rip_stack_group_id?: string;
  rip_stack_size?: number;
  rip_stack_layer?: number;
  rip_stack_sheet_ids?: string[];
  shared_rip_widths?: number[];
  individual_rip_widths?: number[];
  rip_stack_stages?: T0RipStackStage[];
  fill_status?: string;
  /** Dedicated stretcher (拉条) board — shown as the final cut-plan steps. */
  stretcher_board?: boolean;
}

interface SharedT0RipGroup {
  group_id: string;
  stage_index?: number;
  parent_group_ids?: string[];
  sheet_ids: string[];
  stack_size: number;
  shared_rip_widths: number[];
  layout_orientation?: "portrait_width_axis" | "landscape_long_axis";
}

interface CutPlanPattern {
  sampleBoard: Board;
  boards: Board[];
  boardCount: number;
  cutRows: { cutLength: number; pieces: number; stackOf?: number }[];
}

interface CutPlanSection {
  sourcePriority: number;
  boardType: string;
  boardWidth: number;
  totalLength: number;
  trimSetting: number;
  patterns: CutPlanPattern[];
}

interface CutPlanInputRow {
  key: string;
  rowNo: number | string;
  value: number;
  /** Width of the short strip that becomes the input for a final end trim. */
  sourceWidth?: number;
  sizeLabel?: string;
  pieces: number;
  note?: string;
  isLeftover?: boolean;
  components?: string[];
}

interface CutPlanStep {
  key: string;
  inputLabel: string;
  stepNo: number;
  take: string;
  stackQty: number;
  stackUnit: string;
  cutLabel: string;
  rows: CutPlanInputRow[];
  sourceBoardIds?: string[];
  operationKind?: "end_trim";
  parentStepKey?: string;
}

interface CutPlanBlock {
  key: string;
  sheetId?: string;
  take: string;
  stackQty: number;
  stackUnit: string;
  trim: number;
  steps: CutPlanStep[];
  ripStackGroupId?: string;
  ripStackSize?: number;
  ripStackLayer?: number;
  sharedRipWidths?: number[];
  /** Dedicated stretcher T0 — keep after all other cutting steps. */
  stretcherBoard?: boolean;
}

interface WidthGroup {
  rowNo: number;
  width: number;
  pieces: number;
  boards: Board[];
  note?: string;
}

interface SummaryRow {
  key: string;
  label: string;
  size?: string;
  count: number;
  source?: string;
}

interface T1CutPlanGroup {
  width: number;
  entries: Array<{
    key: string;
    stackQty: number;
    passIndex: number;
    passCount: number;
    rows: CutPlanInputRow[];
    boardIds: string[];
    chainedTakes: Array<{
      key: string;
      width: number;
      stackQty: number;
      passIndex: number;
      passCount: number;
      rows: CutPlanInputRow[];
    }>;
  }>;
}

const copy: Record<LocaleKey, Record<string, string>> = {
  en: {
    title: "Cut Plan",
    print: "Print",
    orderNo: "Order No.",
    color: "Color",
    t0FullPanels: "T0 Full Panels",
    totalSawCuts: "Total Saw Cuts",
    cabinets: "Cabinets",
    setups: "Machine Setups",
    boards: "Boards",
    utilization: "Utilization",
    setup: "Setup",
    step: "Step",
    inputType: "Input Type",
    material: "Material",
    source: "Source",
    totalLength: "Total Length",
    width: "Width",
    trim: "Trim",
	    stack: "Stack",
	    row: "Row",
	    cut: "Cut",
	    size: "Size",
	    pieces: "Pieces",
	    recover: "RCV",
	    t0SectionTitle: "2. T0 Cutting Area",
	    t1SectionTitle: "1. T1 Cutting Area",
	    recoverySectionTitle: "3. Waste Reuse Zone",
	    wasteSectionTitle: "4. Waste Area",
	    unplacedStretchers: "Uncut Stretchers",
	    recoveredSectionTitle: "5. Recovered Board Area",
	    noteWaste: "Waste",
	    notePutToArea: "{area}",
	    wasteAreaSuffix: "Waste Area",
	    noteHeader: "Note",
	    leftover: "Leftover",
	    summaryArea: "Area",
	    summaryType: "Type",
	    summaryQty: "Qty",
	    ripWidth: "Cut Width",
	    cutWidth: "Cut Width",
	    cutSize: "Cut Size",
	    widthCut: "W",
	    cutLength: "Cut Length",
	    lengthCut: "L",
	    take: "Take",
	    rawSheets: '48" x 96"',
    t1Strips: "T1 strips",
    sheets: "sheets",
    strips: "strips",
    machineSetup: "① Machine Setup",
	    boardInput: "② Board Input",
	    useWidthRow: "Use Width Row",
	    finishedParts: "Finished Parts",
	    recoveredParts: "Recovered Parts",
	    trimLabel: "Trim",
	    stackHint: "Stack (max 4)",
	    piecesHint: "Cuts per board/strip",
	    stackPass: "Pass {n}/{total}",
	    verticalRip: "Vertical rip",
	    widthRipTitle: "Width rip",
	    edge4ftIn: "4ft edge in",
	    edge8ftIn: "8ft edge in",
	    empty: "No cut plan data available.",
	  },
  zh: {
    title: "Cut Plan",
    print: "打印",
    orderNo: "订单号",
    color: "颜色",
    t0FullPanels: "T0 整板消耗",
    totalSawCuts: "总动刀数",
    cabinets: "Cabinets",
    setups: "机器设置",
    boards: "板数",
    utilization: "利用率",
    setup: "设置",
    step: "步骤",
    inputType: "输入类型",
    material: "板材型号",
    source: "来源",
    totalLength: "总长度",
    width: "宽度",
    trim: "修边",
	    stack: "叠切",
	    row: "序号",
	    cut: "裁切",
	    size: "尺寸",
	    pieces: "片数",
	    recover: "RCV",
	    t0SectionTitle: "2. T0 裁切区域",
	    t1SectionTitle: "1. T1 裁切区域",
	    recoverySectionTitle: "3. 废料再利用区",
	    wasteSectionTitle: "4. 废料区域",
	    unplacedStretchers: "未裁切拉条",
	    recoveredSectionTitle: "5. 回收板材区域",
	    noteWaste: "废料",
	    notePutToArea: "{area}",
	    wasteAreaSuffix: "废料",
	    noteHeader: "备注",
	    leftover: "余料",
	    summaryArea: "区域",
	    summaryType: "类型",
	    summaryQty: "数量",
	    ripWidth: "裁切宽度",
	    cutWidth: "裁切宽度",
	    cutSize: "裁切尺寸",
	    widthCut: "W",
	    cutLength: "裁切长度",
	    lengthCut: "L",
	    take: "拿料",
	    rawSheets: '48" x 96"',
    t1Strips: "T1 条料",
    sheets: "张",
    strips: "条",
	    machineSetup: "① 机器设置",
	    boardInput: "② 板材输入",
	    useWidthRow: "使用宽度行",
	    finishedParts: "成品零件",
	    recoveredParts: "回收零件",
	    trimLabel: "Trim",
	    stackHint: "叠切（最多 4）",
	    piecesHint: "每张/每条片数",
	    stackPass: "第 {n}/{total} 趟",
	    verticalRip: "纵切开料",
	    widthRipTitle: "开宽度",
	    edge4ftIn: "4ft边入机",
	    edge8ftIn: "8ft边入机",
	    empty: "暂无裁切流程数据。",
	  },
  es: {
    title: "Cut Plan",
    print: "Imprimir",
    orderNo: "No. de Pedido",
    color: "Color",
    t0FullPanels: "Paneles T0 completos",
    totalSawCuts: "Cortes totales",
    cabinets: "Cabinets",
    setups: "Configuraciones",
    boards: "Tableros",
    utilization: "Utilización",
    setup: "Config.",
    step: "Paso",
    inputType: "Tipo",
    material: "Material",
    source: "Origen",
    totalLength: "Longitud Total",
    width: "Ancho",
    trim: "Recorte",
	    stack: "Apilado",
	    row: "Fila",
	    cut: "Corte",
	    size: "Tamano",
	    pieces: "Piezas",
	    recover: "RCV",
	    t0SectionTitle: "2. Area de Corte T0",
	    t1SectionTitle: "1. Area de Corte T1",
	    recoverySectionTitle: "3. Zona de Reutilización de Desperdicio",
	    wasteSectionTitle: "4. Area de Desperdicio",
	    unplacedStretchers: "Tirantes sin cortar",
	    recoveredSectionTitle: "5. Area de Tableros Recuperados",
	    noteWaste: "Desperdicio",
	    notePutToArea: "{area}",
	    wasteAreaSuffix: "Desperdicio",
	    noteHeader: "Nota",
	    leftover: "Sobrante",
	    summaryArea: "Area",
	    summaryType: "Tipo",
	    summaryQty: "Cant.",
	    ripWidth: "Cortar Ancho",
	    cutWidth: "Cortar Ancho",
	    cutSize: "Tamaño de Corte",
	    widthCut: "W",
	    cutLength: "Longitud Corte",
	    lengthCut: "L",
	    take: "Tomar",
	    rawSheets: '48" x 96"',
    t1Strips: "tiras T1",
    sheets: "hojas",
    strips: "tiras",
	    machineSetup: "① Configuración",
	    boardInput: "② Entrada",
	    useWidthRow: "Usar fila de ancho",
	    finishedParts: "Piezas Finales",
	    recoveredParts: "Piezas Recuperadas",
	    trimLabel: "Trim",
	    stackHint: "Apilado (máx. 4)",
	    piecesHint: "Cortes por tablero/tira",
	    stackPass: "Pasada {n}/{total}",
	    verticalRip: "Corte vertical",
	    widthRipTitle: "Corte de ancho",
	    edge4ftIn: "Borde de 4ft hacia la máquina",
	    edge8ftIn: "Borde de 8ft hacia la máquina",
	    empty: "No hay datos de plan de corte.",
	  },
};

function fmt(n: number): string {
  if (!Number.isFinite(n)) return "-";
  return Number.isInteger(n) ? String(n) : n.toFixed(1);
}

function parseTotalLength(boardSize: string): number {
  const match = boardSize.match(/([\d.]+)\s*[×x*]\s*([\d.]+)/i);
  if (!match) return T0_RAW_LENGTH_MM;
  const len = parseFloat(match[2]);
  return len === 2438 ? 2438.4 : len;
}

function numericKey(n: number): string {
  return Number.isFinite(n) ? n.toFixed(3) : "0.000";
}

function t0SheetWidthWaste(sheet: CutPlanT0Sheet, widthGroups: WidthGroup[], trim: number): number {
  if (typeof sheet.remaining_width === "number") return sheet.remaining_width;
  if (typeof sheet.waste_width === "number") return sheet.waste_width;
  const usedWidth = widthGroups.reduce((sum, group) => sum + group.width * group.pieces, 0);
  const kerf = Math.max(0, widthGroups.reduce((sum, group) => sum + group.pieces, 0) - 1) * SAW_KERF_MM;
  return T0_RAW_WIDTH_MM - 2 * trim - usedWidth - kerf;
}

function wasteCategoryLabel(key: string, locale: LocaleKey): string {
  const labels: Record<LocaleKey, Record<string, string>> = {
    en: {
      under8: "90-203.2 mm",
      "8to12": "203.2-304.8 mm",
      "12to18": "304.8-457.2 mm",
      "18to24": "457.2-609.6 mm",
    },
    zh: {
      under8: "90-203.2 mm",
      "8to12": "203.2-304.8 mm",
      "12to18": "304.8-457.2 mm",
      "18to24": "457.2-609.6 mm",
    },
    es: {
      under8: "90-203.2 mm",
      "8to12": "203.2-304.8 mm",
      "12to18": "304.8-457.2 mm",
      "18to24": "457.2-609.6 mm",
    },
  };
  return labels[locale]?.[key] || labels.en[key] || key;
}

function wasteCategories(locale: LocaleKey) {
  return WASTE_CATEGORY_DEFS.map((category) => ({
    ...category,
    label: wasteCategoryLabel(category.key, locale),
  }));
}

function wasteCategoryForWidth(width: number, locale: LocaleKey) {
  const categories = wasteCategories(locale);
  return categories.find((category, index) => {
    const isLast = index === categories.length - 1;
    return width >= category.min && (isLast ? width <= category.max : width < category.max);
  });
}

function wasteText(locale: LocaleKey): string {
  return copy[locale]?.noteWaste || copy.en.noteWaste;
}

function residualNote(width: number, locale: LocaleKey, recovered = false): string | undefined {
  if (width <= 0.5) return undefined;
  if (recovered) return "RCV";
  const category = wasteCategoryForWidth(width, locale);
  if (!category) return undefined;
  return (copy[locale]?.notePutToArea || copy.en.notePutToArea).replace("{area}", category.label);
}

function widthResidualNote(width: number, locale: LocaleKey, recovered = false): string | undefined {
  if (width <= 0.5) return undefined;
  return residualNote(width, locale, recovered) || wasteText(locale);
}

function directWasteNote(width: number, locale: LocaleKey): string | undefined {
  if (width <= 0.5) return undefined;
  return wasteText(locale);
}

function leftoverRow(
  key: string,
  value: number,
  pieces: number,
  note: string | undefined,
  locale: LocaleKey,
  sizeLabel?: string
): CutPlanInputRow[] {
  if (!note || value <= 0.5) return [];
  return [{
    key,
    rowNo: copy[locale]?.leftover || copy.en.leftover,
    value,
    sizeLabel,
    pieces,
    note,
    isLeftover: true,
  }];
}

function aggregateLeftoverRows(
  leftovers: Array<{ key: string; value: number; pieces?: number; note?: string }>,
  locale: LocaleKey
): CutPlanInputRow[] {
  const grouped = new Map<string, { value: number; pieces: number; note: string }>();
  for (const leftover of leftovers) {
    if (!leftover.note || leftover.value <= 0.5) continue;
    const rounded = Math.round(leftover.value * 10) / 10;
    const key = `${numericKey(rounded)}|||${leftover.note}`;
    const existing = grouped.get(key);
    if (existing) {
      existing.pieces += leftover.pieces || 1;
    } else {
      grouped.set(key, { value: rounded, pieces: leftover.pieces || 1, note: leftover.note });
    }
  }
  return Array.from(grouped.values()).map((leftover, index) => ({
    key: `leftover-${index}-${numericKey(leftover.value)}-${leftover.note}`,
    rowNo: copy[locale]?.leftover || copy.en.leftover,
    value: leftover.value,
    pieces: leftover.pieces,
    note: leftover.note,
    isLeftover: true,
  }));
}

function lengthWasteNote(width: number, wasteLength: number, locale: LocaleKey): string | undefined {
  if (wasteLength <= 0.5) return undefined;
  return residualNote(width, locale);
}

function stripLengthWasteForPattern(pattern: CutPlanPattern): number {
  const board = pattern.sampleBoard;
  const usedLength = (board.parts || []).reduce((sum, part) => sum + (part.cut_length || part.Height || 0), 0);
  const kerf = Math.max(0, (board.parts?.length || 0) - 1) * (board.saw_kerf || SAW_KERF_MM);
  return (board.usable_length || parseTotalLength(board.board_size)) - usedLength - kerf;
}

function sourceWidthWasteNote(board: Board, targetWidth: number, locale: LocaleKey): string | undefined {
  const sourceWidth = sourceWidthForBoard(board, targetWidth);
  const wasteWidth = sourceWidth - targetWidth - (board.saw_kerf || SAW_KERF_MM);
  return widthResidualNote(wasteWidth, locale, !!board.rip_leftover_recovered);
}

function sourceWidthWasteSize(board: Board, targetWidth: number): number {
  const sourceWidth = sourceWidthForBoard(board, targetWidth);
  return sourceWidth - targetWidth - (board.saw_kerf || SAW_KERF_MM);
}

function sourceTakeLabelWithWidth(board: Board, targetWidth: number): string {
  const sourceWidth = sourceWidthForBoard(board, targetWidth);
  const stockLabels = [
    { width: 1219.2, label: "1219.2 × 2438.4 mm" },
    { width: 1016, label: "1016 mm" },
    { width: 914.4, label: "914.4 mm" },
    { width: 762, label: "762 mm" },
    { width: 608.6, label: "608.6 mm" },
    { width: 303.8, label: "303.8 mm" },
  ];
  const matched = stockLabels.find((stock) => Math.abs(sourceWidth - stock.width) < 1);
  return matched?.label || `${fmt(sourceWidth)} mm`;
}

function recoveryTakeLabel(board: RecoveryCuttingBoard, locale: LocaleKey): string {
  if (board.source === "waste") {
    const category = wasteCategoryForWidth(board.width, locale);
    const suffix = copy[locale]?.wasteAreaSuffix || copy.en.wasteAreaSuffix;
    return category ? category.label : suffix;
  }
  if (Math.abs(board.width - 608.6) < 0.5) return "608.6 mm RCV";
  if (Math.abs(board.width - 303.8) < 0.5) return "303.8 mm RCV";
  return "RCV";
}

function t0WidthGroupsForSheet(sheet: CutPlanT0Sheet, boards: Board[]): WidthGroup[] {
  const sheetBoards = boards
    .filter((board) => board.t0_sheet_id === sheet.sheet_id)
    .sort((a, b) => (a.t0_strip_position || 0) - (b.t0_strip_position || 0));
  const primaryBoards = sheetBoards.filter((board) => !board.t0_source_strip_secondary);
  const groupMap = new Map<string, WidthGroup & { order: number }>();

  const plannedWidths = (sheet.strips || [])
    .map((strip) => strip.width || strip.strip_width || strip.target_width || 0)
    .filter((width) => width > 0);

  if (plannedWidths.length > 0) {
    plannedWidths.forEach((width, index) => {
      const key = numericKey(width);
      const existing = groupMap.get(key);
      const matchingBoards = sheetBoards.filter((board) => {
        const sourceWidth = board.t0_source_strip_width || getRipWidth(board) || board.actual_strip_width || board.strip_width || 0;
        return Math.abs(sourceWidth - width) < 0.5;
      });
      if (existing) {
        existing.pieces += 1;
        existing.boards.push(...matchingBoards);
      } else {
        groupMap.set(key, {
          rowNo: 0,
          width,
          pieces: 1,
          order: index,
          boards: matchingBoards,
        });
      }
    });
  } else {
    primaryBoards.forEach((board, index) => {
      const width = board.t0_source_strip_width || getRipWidth(board) || board.actual_strip_width || board.strip_width || 0;
      const key = numericKey(width);
      const existing = groupMap.get(key);
      if (existing) {
        existing.pieces += 1;
        existing.boards.push(...sheetBoards.filter((candidate) => {
          if (candidate.board_id === board.board_id) return true;
          return !!board.source_stock_group_id && candidate.source_stock_group_id === board.source_stock_group_id;
        }));
      } else {
        groupMap.set(key, {
          rowNo: 0,
          width,
          pieces: 1,
          order: index,
          boards: sheetBoards.filter((candidate) => {
            if (candidate.board_id === board.board_id) return true;
            return !!board.source_stock_group_id && candidate.source_stock_group_id === board.source_stock_group_id;
          }),
        });
      }
    });
  }

  (sheet.recovered_strips || [])
    .filter((recovered) => typeof recovered.width === "number")
    .forEach((recovered, index) => {
      const width = recovered.width as number;
      const key = `recovered-${index}-${numericKey(width)}`;
      groupMap.set(key, {
        rowNo: 0,
        width,
        pieces: 1,
        order: groupMap.size + index,
        boards: [],
        note: "RCV",
      });
    });

  return Array.from(groupMap.values())
    .sort((a, b) => a.order - b.order)
    .map((group, index) => ({ rowNo: index + 1, width: group.width, pieces: group.pieces, boards: uniqueBoards(group.boards), note: group.note }));
}

function widthGroupsForRequestedWidths(widthGroups: WidthGroup[], requestedWidths?: number[]): WidthGroup[] {
  if (!requestedWidths) return widthGroups;
  const requested = new Map<string, number>();
  requestedWidths.forEach((width) => {
    const key = numericKey(width);
    requested.set(key, (requested.get(key) || 0) + 1);
  });
  return widthGroups
    .map((group) => ({
      ...group,
      pieces: Math.min(group.pieces, requested.get(numericKey(group.width)) || 0),
    }))
    .filter((group) => group.pieces > 0)
    .map((group, index) => ({ ...group, rowNo: index + 1 }));
}

function isStackEfficiencyResult(cutResult?: CutResult | null) {
  const algorithm = cutResult?.cut_algorithm || cutResult?.summary?.cut_algorithm;
  return isStackAlgorithm(algorithm);
}

function isVerticalRipResult(cutResult?: CutResult | null) {
  return isVerticalRipAlgorithm(
    cutResult?.cut_algorithm || cutResult?.summary?.cut_algorithm,
  );
}

function productionLengthBoardType(board: Board, mergeStandardPool: boolean) {
  if (!mergeStandardPool) return board.board;
  const width = Math.round((getRipWidth(board) || board.strip_width || 0) * 10) / 10;
  if (width === 608.6) return "T1-608.6x2438.4";
  if (width === 303.8) return "T1-303.8x2438.4";
  return board.board;
}

function boardCutSource(board: Board): "T0" | "T1" {
  const source = String(board.source || "").toUpperCase();
  const boardType = String(board.board || board.board_type || "").toUpperCase();
  if (board.t0_sheet_id || source === "T0" || boardType.startsWith("T0")) return "T0";
  return "T1";
}

function sourcePriority(source: "T0" | "T1") {
  return source === "T1" ? 0 : 1;
}

function boardNeedsWidthRip(board: Board, targetWidth: number) {
  const sourceWidth =
    board.source_stock_width ||
    board.rip_from ||
    nominalStockWidthForBoard(board) ||
    parseBoardDims(board).width ||
    0;
  return sourceWidth > 0 && sourceWidth - targetWidth > 0.5;
}

function uniqueBoards(boards: Board[]): Board[] {
  return Array.from(new Map(boards.map((board) => [board.board_id, board])).values());
}

function targetWidthForBoard(board: Board): number {
  return getRipWidth(board) || board.strip_width || 0;
}

function sourceWidthForBoard(board: Board, fallbackWidth: number): number {
  return board.source_stock_width ||
    board.rip_from ||
    nominalStockWidthForBoard(board) ||
    parseBoardDims(board).width ||
    fallbackWidth;
}

function cutPlanWidthFromTake(take: string): number | null {
  const stripMatch = take.match(/^W-([\d.]+)/i);
  if (stripMatch) return parseFloat(stripMatch[1]);

  const metricMatch = take.match(/^([\d.]+)/);
  if (metricMatch) return parseFloat(metricMatch[1]);

  const inchWidth: Record<string, number> = {
    '12"': 303.8,
    '24"': 608.6,
    '30"': 762,
  };
  return inchWidth[take] ?? null;
}

function widthPiecesForBoards(boards: Board[]): number {
  const yieldCounts = boards
    .map((board) => board.source_stock_yield_count || (board.stretcher_phase ? 1 : 0))
    .filter((count) => count > 0);
  if (yieldCounts.length > 0) return Math.max(...yieldCounts);
  return 1;
}

function groupBoardsByTargetWidth(boards: Board[]): WidthGroup[] {
  const groupMap = new Map<string, WidthGroup & { order: number }>();
  boards.forEach((board, index) => {
    const width = targetWidthForBoard(board);
    const key = numericKey(width);
    const existing = groupMap.get(key);
    if (existing) {
      existing.boards.push(board);
      existing.pieces = Math.max(existing.pieces, widthPiecesForBoards(existing.boards));
    } else {
      groupMap.set(key, {
        rowNo: 0,
        width,
        pieces: widthPiecesForBoards([board]),
        order: index,
        boards: [board],
      });
    }
  });
  return Array.from(groupMap.values())
    .sort((a, b) => a.order - b.order)
    .map((group, index) => ({ rowNo: index + 1, width: group.width, pieces: group.pieces, boards: uniqueBoards(group.boards) }));
}

function rowsForCutLengths(pattern: CutPlanPattern, keyPrefix: string, stripWidth: number, locale: LocaleKey): CutPlanInputRow[] {
  const componentMap = new Map<number, Set<string>>();
  for (const part of pattern.sampleBoard.parts) {
    const cutLength = part.cut_length || part.Height;
    if (!componentMap.has(cutLength)) componentMap.set(cutLength, new Set());
    if (part.component) componentMap.get(cutLength)!.add(part.component);
  }
  const finalNote = lengthWasteNote(stripWidth, stripLengthWasteForPattern(pattern), locale);
  const rows = pattern.cutRows.map((cutRow, index) => ({
    key: `${keyPrefix}-${index}`,
    rowNo: index + 1,
    value: cutRow.cutLength,
    pieces: cutRow.pieces,
    components: Array.from(componentMap.get(cutRow.cutLength) || []),
  }));
  return [
    ...rows,
    ...leftoverRow(
      `${keyPrefix}-leftover`,
      stripLengthWasteForPattern(pattern),
      1,
      finalNote,
      locale,
      `${fmt(stripWidth)} x ${fmt(stripLengthWasteForPattern(pattern))}`
    ),
  ];
}

function rowsForCutWidths(pattern: CutPlanPattern, keyPrefix: string, laneWidth: number, locale: LocaleKey): CutPlanInputRow[] {
  // Keep saw order. Sorting by size made Vertical Rip tables disagree with the layout.
  const rows: Array<{ key: string; rowNo: number; value: number; pieces: number; components: string[] }> = [];
  for (const part of pattern.sampleBoard.parts) {
    const cutWidth = part.cut_width || part.Width;
    const last = rows[rows.length - 1];
    if (last && last.value === cutWidth) {
      last.pieces += 1;
      if (part.component) last.components = Array.from(new Set([...last.components, part.component]));
      continue;
    }
    rows.push({
      key: `${keyPrefix}-${rows.length}`,
      rowNo: rows.length + 1,
      value: cutWidth,
      pieces: 1,
      components: part.component ? [part.component] : [],
    });
  }
  const usedLength = rows.reduce((sum, row) => sum + row.value * row.pieces, 0)
    + Math.max(0, rows.reduce((sum, row) => sum + row.pieces, 0) - 1) * SAW_KERF_MM;
  const leftover = T0_RAW_WIDTH_MM - 2 * (pattern.sampleBoard.trim_loss || 0) - usedLength;
  return [
    ...rows.map((row, index) => ({ ...row, rowNo: index + 1, key: `${keyPrefix}-${index}` })),
    ...leftoverRow(
      `${keyPrefix}-leftover`,
      leftover,
      1,
      lengthWasteNote(laneWidth, Math.max(0, leftover), locale),
      locale,
      `${fmt(laneWidth)} x ${fmt(leftover)}`
    ),
  ];
}

/**
 * A material-optimized Vertical Rip lane may contain neighbouring strips with
 * a shorter final length. They share the raw-sheet lane and cross-width cuts,
 * then receive this final end trim after the narrow strips are separated.
 */
function rowsForVerticalLongEdgeTrims(
  pattern: CutPlanPattern,
  keyPrefix: string,
  laneLength: number,
): CutPlanInputRow[] {
  const rows = new Map<string, CutPlanInputRow>();
  for (const part of pattern.sampleBoard.parts || []) {
    const cutLength = part.cut_length || part.Height || 0;
    if (cutLength >= laneLength - 0.5) continue;
    const cutWidth = part.cut_width || part.Width || 0;
    const key = `${cutLength.toFixed(1)}|${cutWidth.toFixed(1)}|${part.component || ""}`;
    const existing = rows.get(key);
    if (existing) {
      existing.pieces += 1;
      continue;
    }
    rows.set(key, {
      key: `${keyPrefix}-${rows.size}`,
      rowNo: rows.size + 1,
      value: cutLength,
      sourceWidth: cutWidth,
      sizeLabel: `${fmt(cutWidth)} mm strip`,
      pieces: 1,
      components: part.component ? [part.component] : [],
    });
  }
  return Array.from(rows.values());
}

function stockBlockPriority(block: CutPlanBlock): number {
  const isStacked = block.stackQty > 1;
  const is24 = block.take === '24"' || block.take.startsWith("608.6");
  const is12 = block.take === '12"' || block.take.startsWith("303.8");
  if (isStacked && is24) return 0;
  if (isStacked && is12) return 1;
  if (!isStacked && is24) return 2;
  if (!isStacked && is12) return 3;
  return isStacked ? 4 : 5;
}

function maxStepStack(block: CutPlanBlock): number {
  return Math.max(block.stackQty, ...block.steps.map((step) => step.stackQty));
}

function widthCutStackQty(groups: WidthGroup[]): number {
  const counts = groups.map((group) => {
    const sourceGroups = new Set(group.boards.map((board) => board.source_stock_group_id).filter(Boolean));
    return sourceGroups.size > 0 ? sourceGroups.size : group.boards.length;
  });
  return Math.max(1, ...counts);
}

const MACHINE_MAX_STACK_QTY = 4;

function capStackQty(qty: number): number {
  return Math.max(1, Math.min(MACHINE_MAX_STACK_QTY, qty || 1));
}

function physicalT0SheetCount(sheets: CutPlanT0Sheet[]): number {
  return sheets.reduce((total, sheet) => {
    const stackQty = Number(sheet.t0_sheet_stack);
    return total + (Number.isFinite(stackQty) && stackQty > 0 ? Math.trunc(stackQty) : 1);
  }, 0);
}

/** Pile height for 叠切 badges — prefer stack_layers; never exceed max stack.
 *  Do NOT use raw stack_size alone: it is layers×gang and can exceed MAX_STACK.
 */
function pileStackQty(source: {
  stack_layers?: number;
  stack_size?: number;
  stack_gang?: number;
  t0_sheet_stack?: number;
} | null | undefined, fallback = 1): number {
  if (!source) return capStackQty(fallback);
  if (source.stack_layers != null && source.stack_layers > 0) {
    return capStackQty(source.stack_layers);
  }
  if (source.t0_sheet_stack != null && source.t0_sheet_stack > 0) {
    return capStackQty(source.t0_sheet_stack);
  }
  // Legacy fallback: derive layers from size/gang when possible.
  if (source.stack_size != null && source.stack_size > 0) {
    const gang = Math.max(1, source.stack_gang || 1);
    return capStackQty(Math.round(source.stack_size / gang));
  }
  return capStackQty(fallback);
}

function rowsForLaneLengths(
  lane: RecoveryCuttingBoard["lanes"][number],
  board: RecoveryCuttingBoard,
  keyPrefix: string,
  locale: LocaleKey
): CutPlanInputRow[] {
  const cutMap = new Map<number, number>();
  for (const part of lane.parts || []) {
    const cutLength = part.cut_length || part.Height;
    cutMap.set(cutLength, (cutMap.get(cutLength) || 0) + 1);
  }
  const rows = Array.from(cutMap.entries())
    .map(([value, pieces], index) => ({
      key: `${keyPrefix}-${index}`,
      rowNo: index + 1,
      value,
      pieces,
    }))
    .sort((a, b) => a.value - b.value);
  const usedLength = lane.used_length || rows.reduce((sum, row) => sum + row.value * row.pieces, 0);
  const finalNote = board.length - usedLength > 0.5 ? directWasteNote(lane.width || board.width, locale) : undefined;
  return [
    ...rows.map((row, index) => ({ ...row, rowNo: index + 1 })),
    ...leftoverRow(
      `${keyPrefix}-leftover`,
      board.length - usedLength,
      1,
      finalNote,
      locale,
      `${fmt(lane.width || board.width)} x ${fmt(board.length - usedLength)}`
    ),
  ];
}

function buildRecoveryBlocks(recoveryBoards: RecoveryCuttingBoard[], locale: LocaleKey): CutPlanBlock[] {
  const grouped = new Map<string, RecoveryCuttingBoard[]>();
  recoveryBoards
    .filter((board) => board.status === "used" && board.lanes.length > 0)
    .forEach((board) => {
      const key = board.stack_group_id || board.id;
      const list = grouped.get(key) || [];
      list.push(board);
      grouped.set(key, list);
    });

  const blocks: CutPlanBlock[] = [];
  Array.from(grouped.entries()).forEach(([key, group], groupIdx) => {
    const sample = group[0];
    const totalStack = Math.max(
      1,
      sample.stack_layers
        || (sample.stack_size && sample.stack_gang
          ? Math.round(sample.stack_size / Math.max(1, sample.stack_gang))
          : 0)
        || group.length
        || sample.stack_size
        || 1,
    );
    const laneGroups = Array.from(sample.lanes.reduce((map, lane) => {
      const laneKey = numericKey(lane.width);
      const existing = map.get(laneKey);
      if (existing) {
        existing.pieces += 1;
      } else {
        map.set(laneKey, { width: lane.width, pieces: 1 });
      }
      return map;
    }, new Map<string, { width: number; pieces: number }>()).values());

    const passCount = Math.max(1, Math.ceil(totalStack / MACHINE_MAX_STACK_QTY));
    let remaining = totalStack;
    let passIdx = 0;
    while (remaining > 0) {
      const stackQty = Math.min(MACHINE_MAX_STACK_QTY, remaining);
      const passKey = `${key}-pass-${passIdx}`;
      const steps: CutPlanStep[] = [{
        key: `${passKey}-width`,
        stepNo: 1,
        take: recoveryTakeLabel(sample, locale),
        stackQty,
        stackUnit: "条",
        cutLabel: "W",
        inputLabel: "W",
        rows: laneGroups.flatMap((laneGroup, index) => [
          {
            key: `${passKey}-width-${index}`,
            rowNo: index + 1,
            value: laneGroup.width,
            pieces: laneGroup.pieces,
          },
          ...leftoverRow(
            `${passKey}-width-${index}-leftover`,
            index === laneGroups.length - 1 ? sample.inline_waste_width || 0 : 0,
            1,
            index === laneGroups.length - 1 ? directWasteNote(sample.inline_waste_width || 0, locale) : undefined,
            locale
          ),
        ]),
      }];

      sample.lanes.forEach((lane, laneIdx) => {
        const rows = rowsForLaneLengths(lane, sample, `${passKey}-lane-${laneIdx}`, locale);
        if (rows.length === 0) return;
        steps.push({
          key: `${passKey}-length-${laneIdx}`,
          stepNo: steps.length + 1,
          take: fmt(lane.width),
          stackQty,
          stackUnit: "条",
          cutLabel: "L",
          inputLabel: "L",
          rows,
        });
      });

      blocks.push({
        key: `recovery-block-${groupIdx}-${passKey}`,
        take: passCount > 1
          ? `${recoveryTakeLabel(sample, locale)} · ${passIdx + 1}/${passCount}`
          : recoveryTakeLabel(sample, locale),
        stackQty,
        stackUnit: "条",
        trim: 0,
        steps,
      });
      remaining -= stackQty;
      passIdx += 1;
    }
  });

  return blocks;
}

function directWasteBlocksFromBoards(boards: Board[]): WasteBlock[] {
  return boards
    .filter((board) => String(board.source || "").toLowerCase() !== "recovery")
    .flatMap((board) => {
      const rows: WasteBlock[] = [];
      const partsLen = (board.parts || []).reduce((sum, part) => sum + (part.cut_length || part.Height || 0), 0);
      const kerfLen = Math.max(0, (board.parts?.length || 0) - 1) * (board.saw_kerf || SAW_KERF_MM);
      const lengthWaste = (board.usable_length || parseTotalLength(board.board_size)) - partsLen - kerfLen;
      if (lengthWaste > 0.5) {
        rows.push({
          id: `${board.board_id}-length`,
          source_board_id: board.board_id,
          kind: "length",
          color: board.color,
          width: targetWidthForBoard(board),
          length: lengthWaste,
        });
      }
      const stockWidth = board.t0_sheet_id ? 0 : sourceWidthForBoard(board, targetWidthForBoard(board));
      const widthWaste = stockWidth > 0 ? stockWidth - targetWidthForBoard(board) - (board.saw_kerf || SAW_KERF_MM) : 0;
      if (widthWaste > 0.5 && !board.rip_leftover_recovered) {
        rows.push({
          id: `${board.board_id}-width`,
          source_board_id: board.board_id,
          kind: "width",
          color: board.color,
          width: widthWaste,
          length: T0_RAW_LENGTH_MM,
        });
      }
      return rows;
    });
}

function buildWasteSummaryRows(cutResult: CutResult | null | undefined, boards: Board[], locale: LocaleKey): SummaryRow[] {
  const sourceBlocks = cutResult?.waste_blocks?.length ? cutResult.waste_blocks : directWasteBlocksFromBoards(boards);
  const categories = wasteCategories(locale);
  const counts = new Map(categories.map((category) => [category.key, 0]));
  for (const waste of sourceBlocks) {
    const category = wasteCategoryForWidth(waste.width, locale);
    if (!category) continue;
    counts.set(category.key, (counts.get(category.key) || 0) + 1);
  }
  return categories.map((category) => ({
    key: category.key,
    label: category.label,
    count: counts.get(category.key) || 0,
  }));
}

function buildRecoveredSummaryRows(cutResult: CutResult | null | undefined): SummaryRow[] {
  const rows = new Map<string, SummaryRow>();
  for (const item of cutResult?.recovered_inventory || []) {
    const width = Math.round((item.width || 0) * 10) / 10;
    if (Math.abs(width - 303.8) >= 0.5 && Math.abs(width - 608.6) >= 0.5) continue;
    const length = Math.round((item.length || T0_RAW_LENGTH_MM) * 10) / 10;
    const label = Math.abs(width - 303.8) < 0.5 ? "303.8 mm RCV" : "608.6 mm RCV";
    const size = `${fmt(width)} x ${fmt(length)}`;
    const key = `${label}-${size}`;
    const existing = rows.get(key);
    if (existing) {
      existing.count += 1;
    } else {
      rows.set(key, { key, label, size, count: 1 });
    }
  }
  return Array.from(rows.values()).sort((a, b) => a.label.localeCompare(b.label) || (a.size || "").localeCompare(b.size || ""));
}

function buildCutSections(sectionBoards: Board[], mergeStandardPool = false): CutPlanSection[] {
  const sectionMap: Record<string, Board[]> = {};
  for (const board of sectionBoards) {
    if (String(board.source || "").toLowerCase() === "recovery") continue;
    const width = board.strip_width || 0;
    const color = board.color || DEFAULT_BOX_COLOR;
    const thickness = board.thickness ?? 18;
    const boardType = productionLengthBoardType(board, mergeStandardPool);
    const cutSource = boardCutSource(board);
    // Thickness is part of the section identity: without it an 18mm and a 15mm
    // board of the same colour and width merge into one printed cut section,
    // and the operator gets told to cut them as one batch. Appended last on
    // purpose — the sort/map below reads this key by positional index.
    const key = `${cutSource}|||${color}|||${width}|||${boardType}|||${board.board_size}|||${board.trim_loss ?? 5}|||${thickness}`;
    if (!sectionMap[key]) sectionMap[key] = [];
    sectionMap[key].push(board);
  }

  return Object.entries(sectionMap)
    .sort(([keyA, boardsA], [keyB, boardsB]) => {
      const partsA = keyA.split("|||");
      const partsB = keyB.split("|||");
      const sourceA = sourcePriority((partsA[0] as "T0" | "T1") || boardCutSource(boardsA[0]));
      const sourceB = sourcePriority((partsB[0] as "T0" | "T1") || boardCutSource(boardsB[0]));
      if (sourceA !== sourceB) return sourceA - sourceB;

      const typeA = partsA[3] || boardsA[0]?.board || "";
      const typeB = partsB[3] || boardsB[0]?.board || "";
      const isT1A = typeA.toUpperCase().includes("T1");
      const isT1B = typeB.toUpperCase().includes("T1");
      if (isT1A !== isT1B) return isT1A ? -1 : 1;
      const widthA = parseFloat(partsA[2]);
      const widthB = parseFloat(partsB[2]);
      if (Math.abs(widthB - widthA) > 0.01) return widthB - widthA;
      return keyA.localeCompare(keyB);
    })
    .map(([key, groupedBoards]) => {
      const keyParts = key.split("|||");
      const width = parseFloat(keyParts[2]);
      const sample = groupedBoards[0];
      const fingerprintMap: Record<string, Board[]> = {};

      for (const board of groupedBoards) {
        const fingerprint = boardFingerprint(board);
        if (!fingerprintMap[fingerprint]) fingerprintMap[fingerprint] = [];
        fingerprintMap[fingerprint].push(board);
      }

      const patterns = Object.values(fingerprintMap).flatMap((boardsOfPattern) => {
        const sampleBoard = boardsOfPattern[0];
        const cutMap: Record<number, number> = {};
        for (const part of sampleBoard.parts) {
          const cutLength = part.cut_length || part.Height;
          cutMap[cutLength] = (cutMap[cutLength] || 0) + 1;
        }
        const cutRows = Object.entries(cutMap)
          .map(([len, qty]) => ({ cutLength: parseFloat(len), pieces: qty }))
          .sort((a, b) => a.cutLength - b.cutLength);

        const chunks: CutPlanPattern[] = [];
        for (let i = 0; i < boardsOfPattern.length; i += MACHINE_MAX_STACK_QTY) {
          const boards = boardsOfPattern.slice(i, i + MACHINE_MAX_STACK_QTY);
          chunks.push({
            sampleBoard,
            boards,
            boardCount: boards.length,
            cutRows,
          });
        }
        return chunks;
      });

      return {
        sourcePriority: sourcePriority(boardCutSource(sample)),
        boardType: productionLengthBoardType(sample, mergeStandardPool),
        boardWidth: getRipWidth(sample) || width,
        totalLength: parseTotalLength(sample.board_size),
        trimSetting: Math.max(...groupedBoards.map((board) => board.trim_loss ?? 5)),
        patterns,
      };
    });
}

function isWidthCutStep(step: CutPlanStep, lc: Record<string, string>) {
  return step.cutLabel === lc.widthCut || step.inputLabel === lc.cutWidth || step.cutLabel === "W";
}

function isPrimaryRipStep(step: CutPlanStep, lc: Record<string, string>, isVerticalRip: boolean) {
  return isVerticalRip
    ? step.cutLabel === lc.lengthCut || step.inputLabel === lc.cutLength
    : isWidthCutStep(step, lc);
}

/** After the first T0 primary rip, later width-cut steps (e.g. 608.6 → 303.8). */
function secondaryWidthRipSteps(block: CutPlanBlock, lc: Record<string, string>, isVerticalRip: boolean): CutPlanStep[] {
  if (isVerticalRip) return [];
  let seenPrimary = false;
  const steps: CutPlanStep[] = [];
  for (const step of block.steps) {
    if (!isWidthCutStep(step, lc)) continue;
    if (!seenPrimary) {
      seenPrimary = true;
      continue;
    }
    steps.push(step);
  }
  return steps;
}

/** Inventory T1 width-rip steps (skipped by buildT1CutPlanGroups on horizontal rip). */
function stockWidthRipSteps(blocks: CutPlanBlock[], lc: Record<string, string>, isVerticalRip: boolean): CutPlanStep[] {
  if (isVerticalRip) return [];
  return blocks.flatMap((block) => block.steps.filter((step) => isWidthCutStep(step, lc)));
}

function primaryRipSizeHeader(lc: Record<string, string>, isVerticalRip: boolean): string {
  return `${isVerticalRip ? lc.cutLength : lc.cutWidth} (mm)`;
}

function crossCutSizeHeader(lc: Record<string, string>, isVerticalRip: boolean): string {
  return `${isVerticalRip ? lc.cutWidth : lc.cutLength} (mm)`;
}

function formatStackPass(lc: Record<string, string>, passIndex: number, passCount: number): string {
  return (lc.stackPass || "Pass {n}/{total}")
    .replace("{n}", String(passIndex + 1))
    .replace("{total}", String(passCount));
}

function cutLayoutSignature(rows: CutPlanInputRow[]): string {
  // Identity of a single strip's cut list: the multiset of (length × pieces).
  return rows
    .map((row) => `${Math.round(row.value * 10) / 10}x${row.pieces}`)
    .sort()
    .join("|");
}

function buildT1CutPlanGroups(blocks: CutPlanBlock[], lc: Record<string, string>, isVerticalRip = false): T1CutPlanGroup[] {
  // A "take" is ONE real strip layout: grab up to 4 strips that are cut identically,
  // stack them, and cut once. Length-cut operations are grouped by (width, exact
  // per-strip cut layout) — NOT by (width, stack count). This keeps every "Pieces"
  // value per single strip and never merges strips with different layouts. Merging
  // different layouts (the old behaviour) summed their pieces, so a take could look
  // like it packed far more than a 2438.4 mm strip can hold. Strips that share one
  // layout are stacked in machine passes of at most 4.
  const endTrimStepsByParent = new Map<string, CutPlanStep[]>();
  for (const block of blocks) {
    for (const step of block.steps) {
      if (step.operationKind !== "end_trim" || !step.parentStepKey) continue;
      const matching = endTrimStepsByParent.get(step.parentStepKey) || [];
      matching.push(step);
      endTrimStepsByParent.set(step.parentStepKey, matching);
    }
  }

  const layoutMap = new Map<string, {
    width: number;
    order: number;
    rows: CutPlanInputRow[];
    layers: Array<{
      boardId?: string;
      endTrimRows: CutPlanInputRow[];
    }>;
  }>();
  for (const block of blocks) {
    for (const step of block.steps) {
      if (step.operationKind === "end_trim") continue;
      if (isPrimaryRipStep(step, lc, isVerticalRip)) continue;
      const width = cutPlanWidthFromTake(step.take);
      if (width === null) continue;
      const rows = step.rows.filter((row) => !row.isLeftover);
      if (rows.length === 0) continue;
      const key = `${numericKey(width)}|||${cutLayoutSignature(rows)}`;
      let layout = layoutMap.get(key);
      if (!layout) {
        // Longest cut first within each strip.
        const strippedRows = rows.map((row) => ({ ...row })).sort((x, y) => y.value - x.value);
        layout = { width, order: layoutMap.size, rows: strippedRows, layers: [] };
        layoutMap.set(key, layout);
      }
      // Keep one layer record per physical strip so the short strips produced
      // by this pass can immediately become the next stacked take.
      const layerCount = Math.max(1, step.stackQty);
      const endTrimRows = (endTrimStepsByParent.get(step.key) || [])
        .flatMap((endTrimStep) => endTrimStep.rows)
        .filter((row) => !row.isLeftover);
      for (let layerIndex = 0; layerIndex < layerCount; layerIndex += 1) {
        layout.layers.push({
          boardId: step.sourceBoardIds?.[layerIndex],
          endTrimRows: endTrimRows.map((row) => ({ ...row })),
        });
      }
    }
  }
  const groups = Array.from(layoutMap.values())
    .sort((a, b) => a.width - b.width || (b.rows[0]?.value || 0) - (a.rows[0]?.value || 0) || a.order - b.order)
    .map((layout) => {
      // Split the strips sharing this layout into stacking passes of at most 4.
      const passCount = Math.max(1, Math.ceil(layout.layers.length / MACHINE_MAX_STACK_QTY));
      const entries: T1CutPlanGroup["entries"] = [];
      for (let passIdx = 0; passIdx < passCount; passIdx += 1) {
        const passLayers = layout.layers.slice(
          passIdx * MACHINE_MAX_STACK_QTY,
          (passIdx + 1) * MACHINE_MAX_STACK_QTY,
        );
        const chainedTakes = buildChainedEndTrimTakes(passLayers.flatMap((layer) => (
          layer.endTrimRows.map((row) => ({
            sourceWidth: row.sourceWidth || parseFloat(row.sizeLabel || ""),
            targetLength: row.value,
            pieces: row.pieces,
            components: row.components,
          }))
        ))).map((take, takeIndex) => ({
          key: `take-${numericKey(layout.width)}-${layout.order}-${passIdx}-end-${takeIndex}-${take.key}`,
          width: take.sourceWidth,
          stackQty: take.stackQty,
          passIndex: take.passIndex,
          passCount: take.passCount,
          rows: [{
            key: `take-${numericKey(layout.width)}-${layout.order}-${passIdx}-end-row-${takeIndex}`,
            rowNo: 1,
            value: take.targetLength,
            pieces: 1,
            components: take.components,
          }],
        }));
        entries.push({
          key: `take-${numericKey(layout.width)}-${layout.order}-${passIdx}`,
          stackQty: passLayers.length,
          passIndex: passIdx,
          passCount,
          rows: layout.rows.map((row, ri) => ({ ...row, key: `${row.key}-p${passIdx}-${ri}` })),
          boardIds: passLayers
            .map((layer) => layer.boardId)
            .filter((boardId): boardId is string => !!boardId),
          chainedTakes,
        });
      }
      return { width: layout.width, entries };
    });

  return groups
    .map((group, originalOrder) => ({
      group,
      order: {
        width: group.width,
        stackQty: strongestStackQty(group.entries),
        originalOrder,
      },
    }))
    .sort((a, b) => compareT1StackOrder(a.order, b.order))
    .map(({ group }) => group);
}

function resolveCutPlanT0Sheets(boards: Board[], cutResult: CutResult | null | undefined): CutPlanT0Sheet[] {
  const fromPlan = (cutResult?.t0_plan?.t0_sheets || [])
    .map((sheet) => sheet as CutPlanT0Sheet)
    .filter((sheet) => !!sheet.sheet_id);
  if (fromPlan.length > 0) return fromPlan;

  return Array.from(new Set(boards.map((board) => board.t0_sheet_id).filter(Boolean) as string[]))
    .map((sheet_id) => ({ sheet_id }));
}

function buildPlanBlocks({
  boards,
  cutResult,
  localeKey,
  lc,
  isVerticalRip,
  mergeStandardPool,
  t0Sheets,
}: {
  boards: Board[];
  cutResult: CutResult | null | undefined;
  localeKey: LocaleKey;
  lc: Record<string, string>;
  isVerticalRip: boolean;
  mergeStandardPool: boolean;
  t0Sheets: CutPlanT0Sheet[];
}): { rawBlocks: CutPlanBlock[]; stockBlocks: CutPlanBlock[] } {

  const rawBlocks: CutPlanBlock[] = [];
  const stockBlocks: CutPlanBlock[] = [];
  const globalTrim = cutResult?.summary?.config_trim_loss_mm ?? 5;

  t0Sheets.forEach((sheet, sheetIdx) => {
    const widthGroups = t0WidthGroupsForSheet(sheet, boards)
      .map((group, originalOrder) => {
        const stackEntries = buildCutSections(group.boards, mergeStandardPool)
          .flatMap((section) => section.patterns)
          .map((pattern) => ({ stackQty: capStackQty(pattern.boardCount) }));
        return {
          group,
          order: {
            width: group.width,
            stackQty: strongestStackQty(stackEntries),
            originalOrder,
            hasWork: group.boards.length > 0,
          },
        };
      })
      .sort((a, b) => compareT0RipOrder(a.order, b.order))
      .map(({ group }, index) => ({ ...group, rowNo: index + 1 }));
    if (widthGroups.length === 0) return;
    const individualWidthGroups = widthGroupsForRequestedWidths(
      widthGroups,
      sheet.rip_stack_group_id ? (sheet.individual_rip_widths || []) : undefined,
    );
    // Direction-aware Efficient sheets and Vertical Rip sheets share the same
    // explicit physical-axis metadata. Dedicated portrait sheets retain the
    // original width-first process.
    const sheetIsVerticalRip = sheet.layout_orientation === "landscape_long_axis";
    const sheetTrim = typeof sheet.trim_loss === "number" ? sheet.trim_loss : globalTrim;
    const sheetWidthWaste = t0SheetWidthWaste(sheet, widthGroups, sheetTrim);

    const steps: CutPlanStep[] = [{
      key: `raw-${sheetIdx}-width`,
      stepNo: 1,
      take: sheet.rip_stack_group_id ? sheet.sheet_id : lc.rawSheets,
      stackQty: sheet.rip_stack_group_id ? 1 : capStackQty(sheet.t0_sheet_stack || 1),
      stackUnit: lc.sheets,
      cutLabel: sheetIsVerticalRip ? lc.lengthCut : lc.widthCut,
      inputLabel: sheetIsVerticalRip ? lc.cutLength : lc.cutWidth,
      rows: [
        ...individualWidthGroups.map((group) => ({
          key: `raw-${sheetIdx}-width-${group.rowNo}`,
          rowNo: group.rowNo,
          value: group.width,
          pieces: group.pieces,
          note: group.note,
        })),
        ...leftoverRow(
          `raw-${sheetIdx}-width-leftover`,
          sheetWidthWaste,
          1,
          widthResidualNote(sheetWidthWaste, localeKey),
          localeKey
        ),
      ],
    }];

    let stepNo = 2;
    widthGroups.forEach((widthGroup) => {
      if (widthGroup.boards.length === 0) return;

      const targetGroups = groupBoardsByTargetWidth(widthGroup.boards);
      const needsSecondWidthCut = targetGroups.some((targetGroup) =>
        Math.abs(targetGroup.width - widthGroup.width) > 0.5
      );

      const lengthSourceGroups = needsSecondWidthCut ? targetGroups : [{
        rowNo: widthGroup.rowNo,
        width: widthGroup.width,
        pieces: widthGroup.pieces,
        boards: widthGroup.boards,
      }];

      if (needsSecondWidthCut) {
        steps.push({
          key: `raw-${sheetIdx}-width-${widthGroup.rowNo}-second-width`,
          stepNo: stepNo++,
          take: `W-${fmt(widthGroup.width)}`,
          stackQty: capStackQty(widthCutStackQty(targetGroups)),
          stackUnit: lc.strips,
          cutLabel: lc.widthCut,
          inputLabel: lc.cutWidth,
          rows: [
            ...targetGroups.map((targetGroup) => ({
              key: `raw-${sheetIdx}-width-${widthGroup.rowNo}-target-${targetGroup.rowNo}`,
              rowNo: targetGroup.rowNo,
              value: targetGroup.width,
              pieces: targetGroup.pieces,
            })),
            ...aggregateLeftoverRows(targetGroups.map((targetGroup) => {
              const wasteWidth = widthGroup.width - targetGroup.width - SAW_KERF_MM;
              return {
                key: `raw-${sheetIdx}-width-${widthGroup.rowNo}-target-${targetGroup.rowNo}-leftover`,
                value: wasteWidth,
                pieces: 1,
                note: widthResidualNote(wasteWidth, localeKey),
              };
            }), localeKey),
          ],
        });
      }

      lengthSourceGroups.forEach((targetGroup) => {
        buildCutSections(targetGroup.boards, mergeStandardPool).forEach((section, sectionIdx) => {
          section.patterns.forEach((pattern, patternIdx) => {
            const crossCutStepKey = `raw-${sheetIdx}-length-${widthGroup.rowNo}-${targetGroup.rowNo}-${sectionIdx}-${patternIdx}`;
            steps.push({
              key: crossCutStepKey,
              stepNo: stepNo++,
              take: `W-${fmt(targetGroup.width)}`,
              stackQty: capStackQty(pattern.boardCount),
              stackUnit: lc.strips,
              cutLabel: sheetIsVerticalRip ? lc.widthCut : lc.lengthCut,
              inputLabel: sheetIsVerticalRip ? lc.cutWidth : lc.cutLength,
              sourceBoardIds: pattern.boards.map((board) => board.board_id),
              rows: sheetIsVerticalRip
                ? rowsForCutWidths(pattern, crossCutStepKey, targetGroup.width, localeKey)
                : rowsForCutLengths(pattern, crossCutStepKey, targetGroup.width, localeKey),
            });
            if (sheetIsVerticalRip) {
              const endTrimRows = rowsForVerticalLongEdgeTrims(
                pattern,
                `raw-${sheetIdx}-end-trim-${widthGroup.rowNo}-${targetGroup.rowNo}-${sectionIdx}-${patternIdx}`,
                targetGroup.width,
              );
              if (endTrimRows.length > 0) {
                steps.push({
                  key: `raw-${sheetIdx}-end-trim-${widthGroup.rowNo}-${targetGroup.rowNo}-${sectionIdx}-${patternIdx}`,
                  stepNo: stepNo++,
                  take: `W-${fmt(targetGroup.width)}`,
                  stackQty: capStackQty(pattern.boardCount),
                  stackUnit: lc.strips,
                  cutLabel: lc.lengthCut,
                  inputLabel: lc.cutLength,
                  sourceBoardIds: pattern.boards.map((board) => board.board_id),
                  rows: endTrimRows,
                  operationKind: "end_trim",
                  parentStepKey: crossCutStepKey,
                });
              }
            }
          });
        });
      });
    });

    rawBlocks.push({
      key: `raw-${sheet.sheet_id}-${sheetIdx}`,
      sheetId: sheet.sheet_id,
      take: lc.rawSheets,
      stackQty: capStackQty(sheet.t0_sheet_stack || 1),
      stackUnit: lc.sheets,
      trim: sheetTrim,
      steps,
      ripStackGroupId: sheet.rip_stack_group_id,
      ripStackSize: sheet.rip_stack_size,
      ripStackLayer: sheet.rip_stack_layer,
      sharedRipWidths: sheet.shared_rip_widths,
      stretcherBoard: !!sheet.stretcher_board,
    });
  });

  const stockItems: Array<{
    key: string;
    take: string;
    stackQty: number;
    trim: number;
    targetWidth: number;
    needsWidthRip: boolean;
    pattern: CutPlanPattern;
    sectionIdx: number;
    patternIdx: number;
  }> = [];

  const stockBoards = boards.filter((board) => String(board.source || "").toLowerCase() !== "recovery" && boardCutSource(board) === "T1");
  buildCutSections(stockBoards, mergeStandardPool).forEach((section, sectionIdx) => {
    section.patterns.forEach((pattern, patternIdx) => {
      const targetWidth = section.boardWidth;
      const take = sourceTakeLabelWithWidth(pattern.sampleBoard, targetWidth);
      stockItems.push({
        key: `stock-${sectionIdx}-${patternIdx}`,
        take,
        stackQty: capStackQty(pattern.boardCount),
        trim: section.trimSetting,
        targetWidth,
        needsWidthRip: boardNeedsWidthRip(pattern.sampleBoard, targetWidth) || !!pattern.sampleBoard.stretcher_phase,
        pattern,
        sectionIdx,
        patternIdx,
      });
    });
  });

  stockItems.forEach((item, blockIdx) => {
    const steps: CutPlanStep[] = [];
    let stepNo = 1;

    if (item.needsWidthRip) {
      const widthWasteSize = sourceWidthWasteSize(item.pattern.sampleBoard, item.targetWidth);
      const widthWasteNote = sourceWidthWasteNote(item.pattern.sampleBoard, item.targetWidth, localeKey);
      steps.push({
        key: `${item.key}-width`,
        stepNo: stepNo++,
        take: item.take,
        stackQty: capStackQty(item.stackQty),
        stackUnit: lc.sheets,
        cutLabel: isVerticalRip ? lc.lengthCut : lc.widthCut,
        inputLabel: isVerticalRip ? lc.cutLength : lc.cutWidth,
        rows: [
          {
            key: `${item.key}-width`,
            rowNo: 1,
            value: item.targetWidth,
            pieces: widthPiecesForBoards([item.pattern.sampleBoard]),
          },
          ...aggregateLeftoverRows([{
            key: `${item.key}-width-leftover`,
            value: widthWasteSize,
            pieces: 1,
            note: widthWasteNote,
          }], localeKey),
        ],
      });
    }

    steps.push({
      key: `${item.key}-length`,
      stepNo: stepNo++,
      take: item.needsWidthRip ? `W-${fmt(item.targetWidth)}` : item.take,
      stackQty: capStackQty(item.stackQty),
      stackUnit: item.needsWidthRip ? lc.strips : lc.sheets,
      cutLabel: isVerticalRip ? lc.widthCut : lc.lengthCut,
      inputLabel: isVerticalRip ? lc.cutWidth : lc.cutLength,
      sourceBoardIds: item.pattern.boards.map((board) => board.board_id),
      rows: isVerticalRip
        ? rowsForCutWidths(item.pattern, `${item.key}-${item.sectionIdx}-${item.patternIdx}`, item.targetWidth, localeKey)
        : rowsForCutLengths(item.pattern, `${item.key}-${item.sectionIdx}-${item.patternIdx}`, item.targetWidth, localeKey),
    });

    stockBlocks.push({
      key: `stock-block-${blockIdx}-${item.key}`,
      take: item.take,
      stackQty: capStackQty(item.stackQty),
      stackUnit: lc.sheets,
      trim: item.trim,
      steps,
    });
  });

  rawBlocks.sort((a, b) => {
    // Stretcher dedicated boards always come last in the cut plan.
    if (!!a.stretcherBoard !== !!b.stretcherBoard) return a.stretcherBoard ? 1 : -1;
    if (!!a.ripStackGroupId !== !!b.ripStackGroupId) return a.ripStackGroupId ? -1 : 1;
    if (a.ripStackGroupId && b.ripStackGroupId) {
      const groupDelta = a.ripStackGroupId.localeCompare(b.ripStackGroupId);
      if (groupDelta !== 0) return groupDelta;
      const layerDelta = (a.ripStackLayer || 0) - (b.ripStackLayer || 0);
      if (layerDelta !== 0) return layerDelta;
    }
    const maxStackDelta = maxStepStack(b) - maxStepStack(a);
    if (maxStackDelta !== 0) return maxStackDelta;
    if (a.stackQty !== b.stackQty) return b.stackQty - a.stackQty;
    return a.key.localeCompare(b.key);
  });

  stockBlocks.sort((a, b) => {
    const priorityDelta = stockBlockPriority(a) - stockBlockPriority(b);
    if (priorityDelta !== 0) return priorityDelta;
    const maxStackDelta = maxStepStack(b) - maxStepStack(a);
    if (maxStackDelta !== 0) return maxStackDelta;
    if (a.stackQty !== b.stackQty) return b.stackQty - a.stackQty;
    if (a.trim !== b.trim) return a.trim - b.trim;
    return a.key.localeCompare(b.key);
  });

  return { rawBlocks, stockBlocks };

}

/** Canonical T0 sheet and T1 take membership emitted by the Cut Plan. */
export function getCutPlanLayoutOrder(
  boards: Board[],
  cutResult?: CutResult | null,
): CuttingLayoutOrder {
  const t0Sheets = resolveCutPlanT0Sheets(boards, cutResult);
  const isVerticalRip = isVerticalRipResult(cutResult);
  const { rawBlocks, stockBlocks } = buildPlanBlocks({
    boards,
    cutResult,
    localeKey: "en",
    lc: copy.en,
    isVerticalRip,
    mergeStandardPool: isStackEfficiencyResult(cutResult),
    t0Sheets,
  });
  const t1Groups = buildT1CutPlanGroups(stockBlocks, copy.en, isVerticalRip);

  const seenT0Boards = new Set<string>();
  const t0BoardIds = rawBlocks.flatMap((block) =>
    block.steps.flatMap((step) => (step.sourceBoardIds || []).filter((boardId) => {
      if (seenT0Boards.has(boardId)) return false;
      seenT0Boards.add(boardId);
      return true;
    })),
  );

  return {
    t0SheetIds: rawBlocks
      .map((block) => block.sheetId)
      .filter((sheetId): sheetId is string => !!sheetId),
    t0BoardIds,
    t1BoardIds: flattenCutPlanT1BoardOrder(t1Groups),
  };
}

/** Canonical T0 sequence used by numbered Cut sections and output views. */
export function getCutPlanT0SheetOrder(
  boards: Board[],
  cutResult?: CutResult | null,
): string[] {
  return getCutPlanLayoutOrder(boards, cutResult).t0SheetIds;
}

export function CutPlanTable({
  boards,
  orderLabel,
  cutResult,
}: {
  boards: Board[];
  orderLabel: string;
  cutResult?: CutResult | null;
}) {
  const printRef = useRef<HTMLDivElement | null>(null);
  const { locale } = useLanguage();
  const { getColor } = useBoxColors();
  const localeKey: LocaleKey = locale === "zh" || locale === "es" ? locale : "en";
  const lc = copy[localeKey] || copy.en;
  const isVerticalRip = isVerticalRipResult(cutResult);
  const mergeStandardPool = isStackEfficiencyResult(cutResult);
  const t0Sheets = useMemo<CutPlanT0Sheet[]>(() => resolveCutPlanT0Sheets(boards, cutResult), [boards, cutResult]);
  const totalT0FullPanels = useMemo(() => physicalT0SheetCount(t0Sheets), [t0Sheets]);
  const planBlocks = useMemo(() => buildPlanBlocks({
    boards,
    cutResult,
    localeKey,
    lc,
    isVerticalRip,
    mergeStandardPool,
    t0Sheets,
  }), [boards, cutResult, localeKey, lc, isVerticalRip, mergeStandardPool, t0Sheets]);

  const recoveryBlocks = useMemo(
    () => buildRecoveryBlocks(cutResult?.recovery_cutting_boards || [], localeKey),
    [cutResult?.recovery_cutting_boards, localeKey]
  );
  const wasteSummaryRows = useMemo(
    () => buildWasteSummaryRows(cutResult, boards, localeKey).filter((row) => row.count > 0),
    [boards, cutResult, localeKey]
  );
  const recoveredSummaryRows = useMemo(
    () => buildRecoveredSummaryRows(cutResult).filter((row) => row.count > 0),
    [cutResult]
  );

  type T0Batch = {
    block: CutPlanBlock;
    blockIsVerticalRip: boolean;
    widthStep?: CutPlanStep;
    secondaryWidthSteps: CutPlanStep[];
    cutGroups: T1CutPlanGroup[];
    planOrder: number;
  };

  const t0SheetLayoutById = useMemo(() => {
    const map = new Map<string, CutPlanT0Sheet>();
    for (const sheet of (cutResult?.t0_plan?.t0_sheets || [])) {
      if (sheet.sheet_id) map.set(sheet.sheet_id, sheet as CutPlanT0Sheet);
    }
    return map;
  }, [cutResult?.t0_plan?.t0_sheets]);

  const t0Batches = useMemo<T0Batch[]>(() => planBlocks.rawBlocks.map((block, planOrder) => {
    const sheet = block.sheetId ? t0SheetLayoutById.get(block.sheetId) : undefined;
    const blockIsVerticalRip = (
      sheet?.layout_orientation ?? (isVerticalRip ? "landscape_long_axis" : "portrait_width_axis")
    ) === "landscape_long_axis";
    return {
      block,
      blockIsVerticalRip,
      widthStep: block.steps.find((step) => isPrimaryRipStep(step, lc, blockIsVerticalRip)),
      secondaryWidthSteps: secondaryWidthRipSteps(block, lc, blockIsVerticalRip),
      cutGroups: buildT1CutPlanGroups([block], lc, blockIsVerticalRip),
      planOrder,
    };
  }), [isVerticalRip, lc, planBlocks.rawBlocks, t0SheetLayoutById]);

  const sharedT0RipGroups = useMemo(() => {
    const fromPlan = (cutResult?.t0_plan as { rip_stack_groups?: SharedT0RipGroup[] } | undefined)
      ?.rip_stack_groups;
    if (Array.isArray(fromPlan) && fromPlan.length > 0) return fromPlan;

    const byGroup = new Map<string, SharedT0RipGroup>();
    t0Sheets.forEach((sheet) => {
      if (sheet.rip_stack_stages?.length) {
        sheet.rip_stack_stages.forEach((stage) => {
          if (!byGroup.has(stage.group_id)) {
            byGroup.set(stage.group_id, {
              ...stage,
              layout_orientation: sheet.layout_orientation,
            });
          }
        });
        return;
      }
      if (!sheet.rip_stack_group_id) return;
      if (!byGroup.has(sheet.rip_stack_group_id)) {
        byGroup.set(sheet.rip_stack_group_id, {
          group_id: sheet.rip_stack_group_id,
          sheet_ids: sheet.rip_stack_sheet_ids || [sheet.sheet_id],
          stack_size: sheet.rip_stack_size || 1,
          shared_rip_widths: sheet.shared_rip_widths || [],
          layout_orientation: sheet.layout_orientation,
        });
      }
    });
    return Array.from(byGroup.values());
  }, [cutResult?.t0_plan, t0Sheets]);

  // Dedicated stretcher boards are the final cutting steps (after T1 / recovery).
  const normalT0Batches = useMemo(
    () => t0Batches.filter((batch) => !batch.block.stretcherBoard),
    [t0Batches],
  );

  const normalT0Workflow = useMemo(() => {
    const batchBySheetId = new Map(
      normalT0Batches
        .filter((batch) => !!batch.block.sheetId)
        .map((batch) => [batch.block.sheetId as string, batch]),
    );
    const lastStackGroupBySheetId = new Map<string, string>();
    t0Sheets.forEach((sheet) => {
      const stages = sheet.rip_stack_stages || [];
      const lastGroupId = stages.length > 0
        ? stages[stages.length - 1].group_id
        : sheet.rip_stack_group_id;
      if (lastGroupId) lastStackGroupBySheetId.set(sheet.sheet_id, lastGroupId);
    });

    const emitted = new Set<string>();
    const grouped = sharedT0RipGroups.map((group) => {
      const sourceBatches = group.sheet_ids.flatMap((sheetId) => {
        if (emitted.has(sheetId) || lastStackGroupBySheetId.get(sheetId) !== group.group_id) {
          return [];
        }
        const batch = batchBySheetId.get(sheetId);
        if (!batch) return [];
        emitted.add(sheetId);
        return [batch];
      });

      return { group, batches: sourceBatches };
    });
    const standalone = normalT0Batches.filter((batch) => (
      !batch.block.sheetId || !emitted.has(batch.block.sheetId)
    ));
    return { grouped, standalone };
  }, [normalT0Batches, sharedT0RipGroups, t0Sheets]);

  const stretcherT0Batches = useMemo(
    () => t0Batches.filter((batch) => !!batch.block.stretcherBoard),
    [t0Batches],
  );

  const stockWidthSteps = useMemo(
    () => stockWidthRipSteps(planBlocks.stockBlocks, lc, isVerticalRip),
    [isVerticalRip, lc, planBlocks.stockBlocks]
  );

  const stockT1CutGroups = useMemo(
    () => buildT1CutPlanGroups(planBlocks.stockBlocks, lc, isVerticalRip),
    [isVerticalRip, lc, planBlocks.stockBlocks]
  );

  const totalSawCuts = useMemo(() => {
    const sharedRipCuts = countSharedRipBladeActions(
      normalT0Workflow.grouped.map(({ group }) => group),
    );
    const t0Cuts = t0Batches.reduce((total, batch) => (
      total
      + countBladeActionsInRows(batch.widthStep?.rows || [])
      + countBladeActionsInSteps(batch.secondaryWidthSteps)
      + countBladeActionsInGroups(batch.cutGroups)
    ), 0);
    const stockCuts = countBladeActionsInSteps(stockWidthSteps)
      + countBladeActionsInGroups(stockT1CutGroups);
    const recoveryCuts = recoveryBlocks.reduce(
      (total, block) => total + countBladeActionsInSteps(block.steps),
      0,
    );
    return sharedRipCuts + t0Cuts + stockCuts + recoveryCuts;
  }, [normalT0Workflow.grouped, recoveryBlocks, stockT1CutGroups, stockWidthSteps, t0Batches]);

  const layoutPatternNumbering = useMemo(() => ({
    byIndex: Object.fromEntries(boards.map((_, index) => [index, index + 1])),
    byFingerprint: {},
    total: boards.length,
  }), [boards]);

  const selectedColor = boards[0]?.color || DEFAULT_BOX_COLOR;

  const handlePrint = () => {
    if (!printRef.current) return;
    const pw = window.open("", "_blank", "width=1100,height=800");
    if (!pw) {
      alert("Popup blocked — please allow popups for printing.");
      return;
    }

    const clone = printRef.current.cloneNode(true) as HTMLElement;
    clone.querySelectorAll(".cut-plan-no-print").forEach((el) => el.remove());

    const styleSheets = Array.from(document.querySelectorAll('link[rel="stylesheet"], style'))
      .map((el) => {
        const clonedStyle = el.cloneNode(true) as HTMLElement;
        if (el instanceof HTMLLinkElement && clonedStyle instanceof HTMLLinkElement) {
          clonedStyle.href = el.href;
        }
        return clonedStyle;
      });

    pw.document.open();
    pw.document.write(`<!DOCTYPE html><html lang="${locale === "zh" ? "zh-CN" : locale}"><head><meta charset="utf-8"><title>${lc.title} — ${orderLabel}</title></head><body></body></html>`);
    pw.document.close();

    for (const sheet of styleSheets) pw.document.head.appendChild(sheet);

    const pageNumberContent =
      locale === "zh"
        ? '"第 " counter(page) " 页"'
        : locale === "es"
          ? '"Página " counter(page)'
          : '"Page " counter(page)';

    const printStyle = pw.document.createElement("style");
    printStyle.textContent = `
      :root {
        --color-background: #f5f5f7;
        --color-foreground: #1d1d1f;
        --color-card: #ffffff;
        --color-border: #e5e5ea;
        --color-apple-blue: #0071e3;
        --color-apple-gray: #86868b;
        --font-sans: ${PRINT_FONT_STACK};
        --font-mono: ui-monospace, SFMono-Regular, Menlo, monospace;
      }
      html, body {
        margin: 0;
        padding: 0;
        background: white;
        color: var(--color-foreground);
        font-family: var(--font-sans);
        text-rendering: geometricPrecision;
      }
      body, div, span, p, table, thead, tbody, tr, th, td, h1, h2, h3, strong {
        font-family: var(--font-sans);
      }
      .print-container {
        padding: 8mm 10mm;
        box-sizing: border-box;
      }
	      .cut-plan-print-root {
	        box-shadow: none !important;
	        border: 0 !important;
	        font-size: 14px !important;
	      }
	      .cut-plan-print-info {
	        display: flex !important;
	        align-items: center !important;
	        gap: 8mm !important;
	      }
	      .cut-plan-print-info h2 {
	        font-size: 16px !important;
	        white-space: nowrap !important;
	      }
	      .cut-plan-print-info > div {
	        margin-top: 0 !important;
	      }
	      .cut-plan-print-root table {
	        width: 100% !important;
	        max-width: 100% !important;
	        border-collapse: collapse !important;
	        font-size: 13px !important;
	        table-layout: auto !important;
	      }
	      .cut-plan-print-root th,
	      .cut-plan-print-root td {
	        border: 1px solid #d1d5db !important;
	        padding: 4px 4px !important;
	        vertical-align: middle !important;
	      }
	      .cut-plan-print-root th {
	        font-size: 12px !important;
	      }
	      .cut-plan-print-root td {
	        font-size: 14px !important;
	      }
      .cut-plan-print-root thead tr {
        background: #f3f4f6 !important;
      }
      .cut-plan-print-root tr {
        break-inside: avoid;
        page-break-inside: avoid;
      }
      .cut-plan-section h3 {
        break-after: avoid;
        page-break-after: avoid;
      }
      .cut-plan-section-t1 {
        break-before: page;
        page-break-before: always;
      }
      .cut-plan-section-waste {
        break-before: page;
        page-break-before: always;
      }
	      .cut-plan-batch {
	        break-inside: avoid;
	        page-break-inside: avoid;
	      }
	      .cut-plan-batch-top {
	        display: flex;
	        align-items: flex-start;
	        gap: 4mm;
	      }
	      .cut-plan-batch + .cut-plan-batch {
	        break-before: page;
	        page-break-before: always;
	      }
	      .cut-plan-batch-heading {
	        flex: 0 0 24%;
	        padding-top: 4mm !important;
	        padding-bottom: 2mm !important;
	      }
	      .cut-plan-batch-heading h3 {
	        font-size: 15px !important;
	        white-space: nowrap !important;
	      }
	      .cut-plan-layout {
	        flex: 1 1 auto;
	        min-width: 0;
	        padding-bottom: 5mm !important;
	      }
	      .cut-plan-layout-frame {
	        height: 240px !important;
	      }
	      .cut-plan-layout-board {
	        width: 100% !important;
	        max-width: 400px !important;
	        rotate: -90deg !important;
	        transform-origin: center !important;
	      }
	      .cut-plan-sheet-center {
	        display: flex !important;
	        justify-content: center !important;
	        padding-top: 4px !important;
	      }
	      .cut-plan-sheet-inner {
	        width: 100% !important;
	        max-width: 240px !important;
	      }
	      .cut-plan-sheet-axis-header {
	        display: flex !important;
	        align-items: center !important;
	        justify-content: center !important;
	        gap: 8px !important;
	        margin-bottom: 8px !important;
	      }
	      .cut-plan-sheet-body {
	        display: flex !important;
	        align-items: center !important;
	        gap: 8px !important;
	      }
	      .cut-plan-sheet-canvas {
	        position: relative !important;
	        width: 100% !important;
	        min-height: 240px !important;
	        max-height: 360px !important;
	        overflow: visible !important;
	        box-sizing: border-box !important;
	        border: 2px solid #6b7280 !important;
	      }
	      .cut-plan-sheet-strip,
	      .cut-plan-sheet-part,
	      .cut-plan-sheet-part-waste,
	      .cut-plan-sheet-residual,
	      .cut-plan-sheet-recovered {
	        position: absolute !important;
	        box-sizing: border-box !important;
	      }
	      .cut-plan-sheet-strip {
	        overflow: hidden !important;
	        padding: 0 !important;
	        margin: 0 !important;
	        text-align: left !important;
	        appearance: none !important;
	      }
	      .cut-plan-sheet-part,
	      .cut-plan-sheet-recovered {
	        display: flex !important;
	        align-items: center !important;
	        justify-content: center !important;
	        overflow: hidden !important;
	      }
	      .cut-plan-sheet-part span {
	        overflow: hidden !important;
	        padding: 0 4px !important;
	        font-size: 9px !important;
	        font-weight: 700 !important;
	        text-overflow: ellipsis !important;
	        white-space: nowrap !important;
	      }
	      .cut-plan-sheet-axis-side {
	        display: flex !important;
	        width: 24px !important;
	        align-items: center !important;
	        gap: 4px !important;
	        white-space: nowrap !important;
	        font: 10px var(--font-mono) !important;
	        rotate: 90deg !important;
	      }
	      .cut-plan-gap-row td {
	        height: 5px !important;
	        padding: 0 !important;
	        background: #e5e7eb !important;
	        border-top: 0 !important;
	        border-bottom: 0 !important;
	        border-left: 0 !important;
	        border-right: 0 !important;
	      }
      * {
        transition: none !important;
        animation: none !important;
        box-shadow: none !important;
        -webkit-print-color-adjust: exact !important;
        print-color-adjust: exact !important;
      }
      @media print {
        @page {
          size: A4 portrait;
          margin: 10mm 12mm 16mm;
	          @bottom-right {
	            content: ${pageNumberContent};
	            color: #6b7280;
	            font: 700 10px ${PRINT_FONT_STACK};
	          }
        }
        html, body {
          overflow: visible !important;
        }
        .print-container { padding: 0; }
	      .cut-plan-page-number {
	        position: fixed;
	        right: 0;
	        bottom: -10mm;
	        color: #6b7280;
	        font: 700 10px ${PRINT_FONT_STACK};
	      }
	      .cut-plan-page-number::after {
	        content: ${pageNumberContent};
	      }
      }
    `;
    pw.document.head.appendChild(printStyle);

    const pageContainer = pw.document.createElement("div");
    pageContainer.className = "print-container";
    pageContainer.appendChild(clone);
    pw.document.body.appendChild(pageContainer);

    const pageNumber = pw.document.createElement("div");
    pageNumber.className = "cut-plan-page-number";
    pageNumber.setAttribute("aria-hidden", "true");
    pw.document.body.appendChild(pageNumber);

    void waitForPrintWindowReady(pw).then(() => {
      if (pw.closed) return;
      try { pw.print(); } catch {}
    });
  };

  if (boards.length === 0) {
    return (
      <div className="bg-card rounded-xl shadow-apple border border-border/30 p-12 text-center text-apple-gray text-[15px]">
        {lc.empty}
      </div>
    );
  }

  const renderBlocks = (blocks: CutPlanBlock[]) => (
    <div className="overflow-x-auto">
      <table className="w-full table-auto text-[12px]">
        <colgroup>
          <col style={{ width: "20%" }} />
          <col style={{ width: "12%" }} />
          <col style={{ width: "8%" }} />
          <col style={{ width: "8%" }} />
          <col style={{ width: "10%" }} />
          <col style={{ width: "16%" }} />
          <col style={{ width: "8%" }} />
          <col style={{ width: "18%" }} />
        </colgroup>
        <thead>
          <tr className="bg-black/[0.03] border-b border-border/40">
            <th className="text-left py-2 px-1.5 font-semibold text-apple-gray whitespace-nowrap">{lc.take}</th>
            <th className="text-center py-2 px-1.5 font-semibold text-apple-gray whitespace-nowrap">{lc.stack}</th>
            <th className="text-center py-2 px-1.5 font-semibold text-apple-gray whitespace-nowrap">{lc.step}</th>
            <th className="text-center py-2 px-1.5 font-semibold text-apple-gray whitespace-nowrap">{lc.row}</th>
            <th className="text-center py-2 px-1.5 font-semibold text-apple-gray whitespace-nowrap">{lc.cut}</th>
	            <th className="text-right py-2 px-1.5 font-semibold text-apple-gray whitespace-nowrap">{lc.size} (mm)</th>
	            <th className="text-center py-2 px-1.5 font-semibold text-apple-gray whitespace-nowrap">{lc.pieces}</th>
	            <th className="text-left py-2 px-1.5 font-semibold text-apple-gray whitespace-nowrap">{lc.noteHeader}</th>
          </tr>
	        </thead>
	        <tbody>
	          {blocks.map((block, blockIdx) => (
	            <React.Fragment key={block.key}>
	              {blockIdx > 0 && (
	                <tr className="cut-plan-gap-row"><td colSpan={8} /></tr>
	              )}
	              {block.steps.flatMap((step) =>
	                step.rows.map((row, rowIdx) => (
	                  <tr key={`${block.key}-${step.key}-${row.key}`} className="border-b border-border/20 hover:bg-black/[0.01]">
	                    {rowIdx === 0 && (
	                      <>
	                        <td rowSpan={step.rows.length} className="py-2 px-1.5 align-top whitespace-nowrap border-r border-border/20">{step.take}</td>
	                        <td rowSpan={step.rows.length} className="py-2 px-1.5 align-top text-center whitespace-nowrap border-r border-border/20">
	                          {step.stackQty > 1 ? (
	                            <span className="font-bold text-apple-red">x{step.stackQty}</span>
	                          ) : (
	                            <span className="text-slate-900">1</span>
	                          )}
	                        </td>
	                        <td rowSpan={step.rows.length} className="py-2 px-1.5 align-top text-center text-apple-gray border-r border-border/20">{step.stepNo}</td>
	                      </>
	                    )}
	                    <td className="py-2 px-1.5 text-center text-apple-gray">{row.rowNo}</td>
	                    <td className={`py-2 px-1.5 align-top text-center border-r border-border/20 ${rowIdx === 0 && step.cutLabel === lc.widthCut ? "font-bold" : "font-normal"}`}>
	                      {rowIdx === 0 && !row.isLeftover ? step.cutLabel : ""}
	                    </td>
		                    <td className={`py-2 px-1.5 text-right font-mono ${row.isLeftover ? "text-slate-500" : ""}`}>{row.isLeftover ? "" : (row.sizeLabel || fmt(row.value))}</td>
		                    <td className="py-2 px-1.5 text-center">{row.isLeftover ? "" : row.pieces}</td>
	                    <td className="py-2 px-1.5 text-left">
	                      {row.note && (
		                        <span className={`font-semibold ${row.note === wasteText(localeKey) ? "text-slate-700" : "text-apple-green"}`}>
	                          {row.note === "RCV" ? lc.recover : row.note}
	                        </span>
	                      )}
	                    </td>
	                  </tr>
	                ))
	              )}
	            </React.Fragment>
	          ))}
	        </tbody>
      </table>
    </div>
  );

  const renderSummaryRows = (rows: SummaryRow[], columns: "waste" | "recovered") => (
    <div className="overflow-x-auto">
      <table className="w-full table-auto text-[12px]">
        <thead>
          <tr className="bg-black/[0.03] border-b border-border/40">
            <th className="text-left py-2 px-3 font-semibold text-apple-gray whitespace-nowrap">
              {columns === "waste" ? lc.summaryArea : lc.summaryType}
            </th>
            {columns === "recovered" && (
              <th className="text-left py-2 px-3 font-semibold text-apple-gray whitespace-nowrap">{lc.size} (mm)</th>
            )}
            <th className="text-right py-2 px-3 font-semibold text-apple-gray whitespace-nowrap">{lc.summaryQty}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key} className="border-b border-border/20 last:border-0">
              <td className="py-2 px-3 font-medium text-slate-800">{row.label}</td>
              {columns === "recovered" && (
                <td className="py-2 px-3 font-mono text-slate-700">{row.size || "-"}</td>
              )}
              <td className="py-2 px-3 text-right font-mono font-semibold text-slate-900">{row.count}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  const renderCutRowsTable = ({
    sizeHeader,
    stackQty,
    rows,
  }: {
    sizeHeader: string;
    stackQty: number;
    rows: CutPlanInputRow[];
  }) => (
    <div className="overflow-x-auto">
      <table className="w-full table-fixed text-left text-[13px]">
        <colgroup>
          <col className="w-[15%]" />
          <col className="w-[45%]" />
          <col className="w-[20%]" />
          <col className="w-[20%]" />
        </colgroup>
        <thead>
          <tr className="border-b border-border/40 bg-black/[0.02]">
            <th className="px-4 py-2.5 text-center font-semibold text-apple-gray">{lc.step}</th>
            <th className="px-4 py-2.5 text-center font-semibold text-apple-gray">{sizeHeader}</th>
            <th className="px-4 py-2.5 text-center font-semibold text-apple-gray" title={lc.stackHint}>{lc.stack}</th>
            <th className="px-4 py-2.5 text-center font-semibold text-apple-gray" title={lc.piecesHint}>{lc.pieces}</th>
          </tr>
        </thead>
        <tbody>
          {rows.filter((row) => !row.isLeftover).map((row, index) => (
            <tr key={row.key} className="border-b border-border/20 last:border-0">
              <td className="px-4 py-2.5 text-center font-mono text-apple-gray">{index + 1}</td>
              <td className="px-4 py-2.5 text-center font-mono font-semibold text-foreground">{fmt(row.value)}</td>
              <td className="px-4 py-2.5 text-center font-mono font-semibold text-apple-red">{stackQty}</td>
              <td className="px-4 py-2.5 text-center font-mono font-semibold text-foreground">{row.pieces}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );

  // Which edge the operator feeds into the saw for the rip. Vertical Rip runs
  // its lanes along the 2438.4mm long axis, so the 1219.2mm (4ft) edge goes in
  // first; the normal width-axis plan rips the full length and feeds the
  // 2438.4mm (8ft) edge.
  const formatCutHeading = (label: string, isVertical: boolean) => (
    `${label}（${isVertical ? lc.edge4ftIn : lc.edge8ftIn}）`
  );

  const renderSharedT0RipGroup = (group: SharedT0RipGroup, groupIndex: number) => {
    const counts = new Map<string, { width: number; pieces: number }>();
    group.shared_rip_widths.forEach((width) => {
      const key = numericKey(width);
      const current = counts.get(key);
      counts.set(key, { width, pieces: (current?.pieces || 0) + 1 });
    });
    const rows: CutPlanInputRow[] = Array.from(counts.values()).map((entry, index) => ({
      key: `${group.group_id}-${index}`,
      rowNo: index + 1,
      value: entry.width,
      pieces: entry.pieces,
    }));
    const groupIsVerticalRip = group.layout_orientation === "landscape_long_axis";
    return (
      <section
        key={group.group_id}
        className={`cut-plan-section border-amber-200 bg-amber-50/30 ${groupIndex > 0 ? "border-t-2" : ""}`}
        style={sharedRipGroupPrintStyle(groupIndex)}
      >
        <div className="px-4 pt-5 pb-3">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-[18px] font-bold text-foreground">
              {formatCutHeading(`Cut ${groupIndex + 1}`, groupIsVerticalRip)}
            </h3>
            <span className="rounded-full border border-amber-300 bg-amber-100 px-2.5 py-1 text-[12px] font-bold text-amber-800">
              {lc.stack} ×{capStackQty(group.stack_size)}
            </span>
          </div>
        </div>
        {renderCutRowsTable({
          sizeHeader: primaryRipSizeHeader(lc, groupIsVerticalRip),
          stackQty: capStackQty(group.stack_size),
          rows,
        })}
      </section>
    );
  };

  const renderT0Batch = ({
    block,
    blockIsVerticalRip,
    widthStep,
    secondaryWidthSteps,
    cutGroups,
  }: T0Batch, batchIndex: number, cutLabel?: string) => {
    const layoutOrientation = block.sheetId
      ? t0SheetLayoutById.get(block.sheetId)?.layout_orientation ?? (isVerticalRip ? "landscape_long_axis" : "portrait_width_axis")
      : "portrait_width_axis";
    const layoutClass = "-rotate-90 origin-center";
    const cappedSheetStack = pileStackQty(
      t0SheetLayoutById.get(block.sheetId || "") || { t0_sheet_stack: block.stackQty },
      block.stackQty,
    );
    return (
    <section
      key={block.key}
      className={`cut-plan-batch cut-plan-section cut-plan-section-t0 ${batchIndex > 0 ? "mt-8 border-t-2 border-border/60" : ""}`}
    >
      <div className="cut-plan-batch-top">
        <div className="cut-plan-batch-heading px-4 pt-6 pb-3">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-[18px] font-bold text-foreground">
              {formatCutHeading(cutLabel || `${lc.cut} ${batchIndex + 1}`, blockIsVerticalRip)}
            </h3>
            {cappedSheetStack > 1 && (
              <span className="rounded-full border border-red-200 bg-red-50 px-2.5 py-1 text-[12px] font-bold text-red-700">
                {lc.stack} ×{cappedSheetStack}
              </span>
            )}
          </div>
        </div>
        {block.sheetId && boards.some((board) => board.t0_sheet_id === block.sheetId) && (
          <div className="cut-plan-layout px-4 pb-2">
            <div className="p-0">
              <div className="cut-plan-layout-frame flex h-[380px] w-full items-center justify-center overflow-visible">
                <div className={`cut-plan-layout-board w-full max-w-[560px] ${layoutClass}`}>
                <T0SheetCard
                  sheetId={block.sheetId}
                  strips={boards
                    .filter((board) => board.t0_sheet_id === block.sheetId)
                    .sort((a, b) => (a.t0_strip_position || 0) - (b.t0_strip_position || 0))
                    .map((board, index) => ({ board, index }))}
                  onBoardClick={() => {}}
                  recoveredStrips={(t0SheetLayoutById.get(block.sheetId)?.recovered_strips || [])
                    .filter((strip) => typeof strip.width === "number")
                    .map((strip) => ({ width: strip.width as number, board_type: strip.board_type || "", label: strip.label }))}
                  patternNumbering={layoutPatternNumbering}
                  hideLegend={true}
                  hideDirectionArrow={true}
                  hidePatternLabels={true}
                  rotatePartLabels={true}
                  textCutPlan={true}
                  prioritizeStacked={true}
                  bare={true}
                  layoutOrientation={layoutOrientation}
                  t0SheetStack={cappedSheetStack}
                  ripStackSize={t0SheetLayoutById.get(block.sheetId)?.rip_stack_size || 1}
                  ripStackStages={t0SheetLayoutById.get(block.sheetId)?.rip_stack_stages || []}
                  fillStatus={t0SheetLayoutById.get(block.sheetId)?.fill_status}
                  />
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
      {widthStep && widthStep.rows.some((row) => !row.isLeftover) && renderCutRowsTable({
        sizeHeader: primaryRipSizeHeader(lc, blockIsVerticalRip),
        stackQty: block.ripStackGroupId ? 1 : cappedSheetStack,
        rows: widthStep.rows,
      })}
      {secondaryWidthSteps.map((step) => (
        <div key={step.key} className="border-t border-border/40">
          <div className="px-4 py-2 text-center text-[12px] font-semibold text-apple-gray">
            {lc.widthRipTitle} · {step.take}
          </div>
          {renderCutRowsTable({
            sizeHeader: `${lc.cutWidth} (mm)`,
            stackQty: capStackQty(step.stackQty),
            rows: step.rows,
          })}
        </div>
      ))}
      {cutGroups.length > 0 && renderT1ToT2(cutGroups, blockIsVerticalRip)}
    </section>
    );
  };

  const renderT1ToT2 = (groups: T1CutPlanGroup[], groupIsVerticalRip = isVerticalRip) => {
    const hasChainedTakes = groups.some((group) => (
      group.entries.some((entry) => entry.chainedTakes.length > 0)
    ));
    return (
    <div className="border-t border-border/40">
      <div className="overflow-x-auto">
        <table className="w-full table-fixed text-left text-[13px]">
          <colgroup>
            <col className="w-[15%]" />
            <col className="w-[45%]" />
            <col className="w-[20%]" />
            <col className="w-[20%]" />
          </colgroup>
          <thead>
            <tr className="border-b border-border/40 bg-black/[0.02]">
              <th className="px-4 py-2.5 text-center font-semibold text-apple-gray">{lc.step}</th>
              <th className="px-4 py-2.5 text-center font-semibold text-apple-gray">
                {hasChainedTakes ? `${lc.cutSize} (mm)` : crossCutSizeHeader(lc, groupIsVerticalRip)}
              </th>
              <th className="px-4 py-2.5 text-center font-semibold text-apple-gray" title={lc.stackHint}>{lc.stack}</th>
              <th className="px-4 py-2.5 text-center font-semibold text-apple-gray" title={lc.piecesHint}>{lc.pieces}</th>
            </tr>
          </thead>
          <tbody>
            {groups.flatMap((group, groupIndex) => {
              let operationNo = 0;
              return [
                groupIndex > 0 ? <tr key={`gap-${groupIndex}-${group.width}`} className="cut-plan-gap-row"><td colSpan={4} /></tr> : null,
                ...group.entries.flatMap((entry) => {
                  const takeRow = (
                    <tr key={`${entry.key}-take`} className="border-b border-border/20 bg-black/[0.015]">
                      <td />
                      <td className="px-4 py-2.5 text-center font-mono font-semibold text-foreground">
                        take {fmt(group.width)}
                        {entry.chainedTakes.length > 0 && (
                          <span className="ml-2 text-[12px] font-sans font-semibold text-apple-gray">
                            {lc.cutWidth}
                          </span>
                        )}
                        {entry.passCount > 1 && (
                          <span className="ml-2 text-[12px] text-apple-gray">
                            · {formatStackPass(lc, entry.passIndex, entry.passCount)}
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-2.5 text-center font-mono font-semibold text-apple-red">
                        {entry.stackQty}
                      </td>
                      <td />
                    </tr>
                  );
                  const rows = entry.rows.map((row) => {
                    operationNo += 1;
                    return (
                      <tr key={`${entry.key}-${row.key}`} className="border-b border-border/20 last:border-0">
                        <td className="px-4 py-2.5 text-center font-mono text-apple-gray">{operationNo}</td>
                        <td className="px-4 py-2.5 text-center font-mono font-semibold text-foreground">{fmt(row.value)}</td>
                        <td />
                        <td className="px-4 py-2.5 text-center font-mono font-semibold text-foreground">{row.pieces}</td>
                      </tr>
                    );
                  });
                  const chainedRows = entry.chainedTakes.flatMap((chainedTake) => {
                    const chainedTakeRow = (
                      <tr key={`${chainedTake.key}-take`} className="border-b border-border/20 bg-amber-50/50">
                        <td />
                        <td className="px-4 py-2.5 text-center font-mono font-semibold text-foreground">
                          <span className="mr-1 text-amber-700">↳</span>
                          take {fmt(chainedTake.width)}
                          <span className="ml-2 text-[12px] font-sans font-semibold text-amber-700">
                            {lc.cutLength}
                          </span>
                          {chainedTake.passCount > 1 && (
                            <span className="ml-2 text-[12px] font-sans text-apple-gray">
                              · {formatStackPass(lc, chainedTake.passIndex, chainedTake.passCount)}
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-2.5 text-center font-mono font-semibold text-apple-red">
                          {chainedTake.stackQty}
                        </td>
                        <td />
                      </tr>
                    );
                    const followUpRows = chainedTake.rows.map((row) => {
                      operationNo += 1;
                      return (
                        <tr key={`${chainedTake.key}-${row.key}`} className="border-b border-border/20 last:border-0">
                          <td className="px-4 py-2.5 text-center font-mono text-apple-gray">{operationNo}</td>
                          <td className="px-4 py-2.5 text-center font-mono font-semibold text-foreground">{fmt(row.value)}</td>
                          <td />
                          <td className="px-4 py-2.5 text-center font-mono font-semibold text-foreground">{row.pieces}</td>
                        </tr>
                      );
                    });
                    return [chainedTakeRow, ...followUpRows];
                  });
                  return [takeRow, ...rows, ...chainedRows];
                }),
              ];
            })}
          </tbody>
        </table>
      </div>
    </div>
    );
  };

  const unplacedStretchers = (cutResult?.issues?.unmatched_parts || [])
    .map((part) => part as Record<string, unknown>)
    .filter((part) => String(part.component || "").toLowerCase().includes("stretcher"));

  return (
    <div ref={printRef} className="cut-plan-print-root bg-card rounded-xl shadow-apple border border-border/30 overflow-hidden">
      <div className="p-4 border-b border-border/50 flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="cut-plan-print-info">
          <h2 className="text-[22px] font-bold text-foreground leading-tight">{lc.orderNo}: {orderLabel}</h2>
          <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-apple-gray">
            <span className="inline-flex items-center gap-1.5">
              {lc.color}:
              <span className="w-2.5 h-2.5 rounded-full border border-black/10" style={{ backgroundColor: getColor(selectedColor).hex_color }} />
              <strong className="text-foreground font-semibold">{colorLabel(getColor(selectedColor), locale)}</strong>
            </span>
            <span>
              {lc.t0FullPanels}: <strong className="text-foreground font-semibold">{totalT0FullPanels}</strong>
            </span>
            <span>
              {lc.totalSawCuts}: <strong className="text-foreground font-semibold">{totalSawCuts}</strong>
            </span>
          </div>
        </div>

        <button
          onClick={handlePrint}
          className="cut-plan-no-print inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-foreground text-white text-[13px] font-semibold hover:bg-foreground/90 transition-colors shadow-sm self-start lg:self-auto"
        >
          <Printer size={14} /> {lc.print}
        </button>
      </div>

      <div className="divide-y divide-border/40">
        {normalT0Workflow.grouped.map(({ group, batches }, groupIndex) => (
          <React.Fragment key={group.group_id}>
            {renderSharedT0RipGroup(group, groupIndex)}
            {batches.map((batch, batchIndex) => renderT0Batch(
              batch,
              batch.planOrder,
              `Cut ${groupIndex + 1}-${batchIndex + 1}`,
            ))}
          </React.Fragment>
        ))}

        {normalT0Workflow.standalone.map((batch) => (
          renderT0Batch(batch, batch.planOrder)
        ))}

        {(stockWidthSteps.length > 0 || stockT1CutGroups.length > 0) && (
          <section className="cut-plan-section cut-plan-section-t1">
            <div className="px-4 pt-4 pb-2">
              <h3 className="text-[16px] font-bold text-foreground">{lc.t1SectionTitle}</h3>
            </div>
            {stockWidthSteps.map((step) => (
              <div key={step.key} className="border-t border-border/40">
                <div className="px-4 py-2 text-center text-[12px] font-semibold text-apple-gray">
                  {lc.widthRipTitle} · {step.take}
                </div>
                {renderCutRowsTable({
                  sizeHeader: `${lc.cutWidth} (mm)`,
                  stackQty: capStackQty(step.stackQty),
                  rows: step.rows,
                })}
              </div>
            ))}
            {stockT1CutGroups.length > 0 && renderT1ToT2(stockT1CutGroups, isVerticalRip)}
          </section>
        )}

        {recoveryBlocks.length > 0 && (
          <section className="cut-plan-section">
            <div className="px-4 py-3 bg-blue-50/50 border-b border-blue-100">
              <h3 className="text-[16px] font-bold text-slate-900">{lc.recoverySectionTitle}</h3>
            </div>
            {renderBlocks(recoveryBlocks)}
          </section>
        )}

        {stretcherT0Batches.map((batch, index) =>
          renderT0Batch(batch, normalT0Batches.length + index)
        )}

        <section className="cut-plan-section cut-plan-section-waste">
          <div className="px-4 py-3 bg-blue-50/50 border-b border-blue-100">
            <h3 className="text-[16px] font-bold text-slate-900">{lc.wasteSectionTitle}</h3>
          </div>
          {renderSummaryRows(wasteSummaryRows, "waste")}
        </section>

        {unplacedStretchers.length > 0 && (
          <section className="cut-plan-section">
            <div className="px-4 py-3 bg-amber-50 border-b border-amber-100">
              <h3 className="text-[16px] font-bold text-amber-900">{lc.unplacedStretchers}</h3>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full table-auto text-[12px]">
                <thead><tr className="bg-black/[0.03] border-b border-border/40"><th className="text-left py-2 px-3">ID</th><th className="text-left py-2 px-3">{lc.size}</th><th className="text-left py-2 px-3">{lc.noteHeader}</th></tr></thead>
                <tbody>{unplacedStretchers.map((part, index) => <tr key={`${String(part.part_id || "stretcher")}-${index}`} className="border-b border-border/20 last:border-0"><td className="py-2 px-3 font-mono">{String(part.part_id || "-")}</td><td className="py-2 px-3 font-mono">{fmt(Number(part.Height || 0))} × {fmt(Number(part.Width || 0))}</td><td className="py-2 px-3 text-amber-800">{String(part.reason || "-")}</td></tr>)}</tbody>
              </table>
            </div>
          </section>
        )}

        {recoveredSummaryRows.length > 0 && (
          <section className="cut-plan-section">
            <div className="px-4 py-3 bg-blue-50/50 border-b border-blue-100">
              <h3 className="text-[16px] font-bold text-slate-900">{lc.recoveredSectionTitle}</h3>
            </div>
            {renderSummaryRows(recoveredSummaryRows, "recovered")}
          </section>
        )}
      </div>
    </div>
  );
}
