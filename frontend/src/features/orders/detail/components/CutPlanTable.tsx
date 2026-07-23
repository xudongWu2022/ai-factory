"use client";

import React, { useMemo, useRef } from "react";
import { Printer } from "lucide-react";
import { isStackAlgorithm } from "@/lib/order_actions";
import type { Board, CutResult, RecoveryCuttingBoard, WasteBlock } from "./types";
import { boardFingerprint, getRipWidth, nominalStockWidthForBoard, parseBoardDims } from "./utils";
import { T0SheetCard } from "./T0SheetCard";
import { SIZE_COLORS } from "./constants";
import { colorLabel, DEFAULT_BOX_COLOR, useBoxColors } from "@/lib/box_colors";
import { useLanguage } from "@/lib/i18n";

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
}

interface CutPlanPattern {
  sampleBoard: Board;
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
}

interface CutPlanBlock {
  key: string;
  sheetId?: string;
  take: string;
  stackQty: number;
  stackUnit: string;
  trim: number;
  steps: CutPlanStep[];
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
    rows: CutPlanInputRow[];
  }>;
}

interface WorkerManualInput {
  size: string;
  pieces: number;
  components?: string[];
}

interface WorkerManualOperation {
  key: string;
  label?: string;
  sourceLine?: string;
  feedLine: string;
  inputs: WorkerManualInput[];
  leftoverLines: string[];
  stackQty?: number;
  stackUnit?: string;
}

interface WorkerManualStep {
  key: string;
  sourceLine: string;
  stackQty: number;
  stackUnit: string;
  operations: WorkerManualOperation[];
  repeatCount: number;
  widthCutStep?: CutPlanStep;
  lengthCutSteps?: CutPlanStep[];
}

interface WorkerManualSection {
  key: string;
  title: string;
  steps?: WorkerManualStep[];
  summaryRows?: SummaryRow[];
  summaryType?: "waste" | "recovered";
}

interface WorkerManualCopy {
  title: string;
  print: string;
  orderNo: string;
  cabinets: string;
  material: string;
  trim: string;
  materialTakeList: string;
  sheets: string;
  step: string;
  stack: (qty: number) => string;
  takeBoards: (take: string) => string;
  takeRawSheets: string;
  useStripsFromPrevious: (width: string) => string;
  useStrips: (width: string) => string;
  currentWidth: string;
  putLongSide: string;
  putSide: (side: string) => string;
  machineInputOne: (size: string, pieces: number) => string;
  machineInputTitle: string;
  keepRecoveredLeftover: string;
  wasteLeftover: string;
  keepLeftover: (note: string) => string;
  repeatTimes: (count: number) => string;
  noData: string;
  summaryArea: string;
  summaryType: string;
  summarySize: string;
  summaryQty: string;
}

const copy: Record<LocaleKey, Record<string, string>> = {
  en: {
    title: "Text Cut Plan",
    print: "Print",
    orderNo: "Order No.",
    color: "Color",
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
	    empty: "No cut plan data available.",
	  },
  zh: {
    title: "Text Cut Plan",
    print: "打印",
    orderNo: "订单号",
    color: "颜色",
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
	    empty: "暂无裁切流程数据。",
	  },
  es: {
    title: "Text Cut Plan",
    print: "Imprimir",
    orderNo: "No. de Pedido",
    color: "Color",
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
	    empty: "No hay datos de plan de corte.",
	  },
};

const workerManualCopy: Record<LocaleKey, WorkerManualCopy> = {
  en: {
    title: "Worker Manual",
    print: "Print",
    orderNo: "Order No.",
    cabinets: "Cabinets",
    material: "Material",
    trim: "Trim",
    materialTakeList: "Material Take List",
    sheets: "sheets",
    step: "Step",
    stack: (qty) => `Stack ${qty} sheets.`,
    takeBoards: (take) => `Take ${take} boards.`,
    takeRawSheets: "Take 1219.2 × 2438.4 mm sheets.",
    useStripsFromPrevious: (width) => `Use ${width} mm strips from previous step.`,
    useStrips: (width) => `Use ${width} mm strips.`,
    currentWidth: "current width",
    putLongSide: "Put 2438.4 mm long side into machine.",
    putSide: (side) => `Put ${side} side into machine.`,
    machineInputOne: (size, pieces) => `Machine input: ${size} mm, Pieces ${pieces}.`,
    machineInputTitle: "Machine input:",
    keepRecoveredLeftover: "Keep recovered leftover.",
    wasteLeftover: "Waste leftover.",
    keepLeftover: (note) => `Keep leftover: ${note}.`,
    repeatTimes: (count) => `Repeat ${count} times:`,
    noData: "No worker manual data available.",
    summaryArea: "Area",
    summaryType: "Type",
    summarySize: "Size (mm)",
    summaryQty: "Qty",
  },
  zh: {
    title: "工人手册",
    print: "打印",
    orderNo: "订单号",
    cabinets: "橱柜数量",
    material: "材料",
    trim: "修边",
    materialTakeList: "拿料清单",
    sheets: "张",
    step: "步骤",
    stack: (qty) => `叠切 ${qty} 张。`,
    takeBoards: (take) => `拿 ${take} 板。`,
    takeRawSheets: "拿 1219.2 × 2438.4 mm 大板。",
    useStripsFromPrevious: (width) => `使用上一步的 ${width} mm 条料。`,
    useStrips: (width) => `使用 ${width} mm 条料。`,
    currentWidth: "当前宽度",
    putLongSide: "把 2438.4 mm 长边放进机器。",
    putSide: (side) => `把 ${side} 这边放进机器。`,
    machineInputOne: (size, pieces) => `机器输入：${size} mm，Pieces ${pieces}。`,
    machineInputTitle: "机器输入：",
    keepRecoveredLeftover: "保留回收余料。",
    wasteLeftover: "余料报废。",
    keepLeftover: (note) => `余料放到：${note}。`,
    repeatTimes: (count) => `重复 ${count} 次：`,
    noData: "暂无工人手册数据。",
    summaryArea: "区域",
    summaryType: "类型",
    summarySize: "尺寸 (mm)",
    summaryQty: "数量",
  },
  es: {
    title: "Manual del Operario",
    print: "Imprimir",
    orderNo: "No. de Pedido",
    cabinets: "Gabinetes",
    material: "Material",
    trim: "Recorte",
    materialTakeList: "Lista de Material",
    sheets: "hojas",
    step: "Paso",
    stack: (qty) => `Apilar ${qty} hojas.`,
    takeBoards: (take) => `Tomar tableros ${take}.`,
    takeRawSheets: "Tomar hojas 1219.2 × 2438.4 mm.",
    useStripsFromPrevious: (width) => `Usar tiras de ${width} mm del paso anterior.`,
    useStrips: (width) => `Usar tiras de ${width} mm.`,
    currentWidth: "ancho actual",
    putLongSide: "Poner el lado largo 2438.4 mm en la máquina.",
    putSide: (side) => `Poner el lado ${side} en la máquina.`,
    machineInputOne: (size, pieces) => `Entrada máquina: ${size} mm, Pieces ${pieces}.`,
    machineInputTitle: "Entrada máquina:",
    keepRecoveredLeftover: "Guardar sobrante recuperado.",
    wasteLeftover: "Sobrante a desperdicio.",
    keepLeftover: (note) => `Guardar sobrante: ${note}.`,
    repeatTimes: (count) => `Repetir ${count} veces:`,
    noData: "No hay datos del manual del operario.",
    summaryArea: "Área",
    summaryType: "Tipo",
    summarySize: "Tamaño (mm)",
    summaryQty: "Cant.",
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

function isStackEfficiencyResult(cutResult?: CutResult | null) {
  return isStackAlgorithm(cutResult?.cut_algorithm || cutResult?.summary?.cut_algorithm);
}

function isVerticalRipResult(cutResult?: CutResult | null) {
  return (cutResult?.cut_algorithm || cutResult?.summary?.cut_algorithm) === "vertical_rip_stack";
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
  const componentMap = new Map<number, Set<string>>();
  const cutMap = new Map<number, number>();
  for (const part of pattern.sampleBoard.parts) {
    const cutWidth = part.cut_width || part.Width;
    cutMap.set(cutWidth, (cutMap.get(cutWidth) || 0) + 1);
    if (!componentMap.has(cutWidth)) componentMap.set(cutWidth, new Set());
    if (part.component) componentMap.get(cutWidth)!.add(part.component);
  }
  const rows = Array.from(cutMap.entries())
    .sort(([a], [b]) => a - b)
    .map(([value, pieces], index) => ({
      key: `${keyPrefix}-${index}`,
      rowNo: index + 1,
      value,
      pieces,
      components: Array.from(componentMap.get(value) || []),
    }));
  const usedLength = rows.reduce((sum, row) => sum + row.value * row.pieces, 0)
    + Math.max(0, rows.reduce((sum, row) => sum + row.pieces, 0) - 1) * SAW_KERF_MM;
  const leftover = T0_RAW_WIDTH_MM - 2 * (pattern.sampleBoard.trim_loss || 0) - usedLength;
  return [
    ...rows,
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

function capStackQty(qty: number): number {
  return Math.max(1, Math.min(4, qty || 1));
}

const WORKER_MANUAL_MAX_STACK_QTY = 4;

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

  return Array.from(grouped.entries()).map(([key, group], blockIdx) => {
    const sample = group[0];
    const stackQty = capStackQty(sample.stack_size || group.length || 1);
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

    const steps: CutPlanStep[] = [{
      key: `${key}-width`,
      stepNo: 1,
      take: recoveryTakeLabel(sample, locale),
      stackQty,
      stackUnit: "条",
      cutLabel: "W",
      inputLabel: "W",
      rows: laneGroups.flatMap((laneGroup, index) => [
        {
          key: `${key}-width-${index}`,
          rowNo: index + 1,
          value: laneGroup.width,
          pieces: laneGroup.pieces,
        },
        ...leftoverRow(
          `${key}-width-${index}-leftover`,
          index === laneGroups.length - 1 ? sample.inline_waste_width || 0 : 0,
          1,
          index === laneGroups.length - 1 ? directWasteNote(sample.inline_waste_width || 0, locale) : undefined,
          locale
        ),
      ]),
    }];

    sample.lanes.forEach((lane, laneIdx) => {
      const rows = rowsForLaneLengths(lane, sample, `${key}-lane-${laneIdx}`, locale);
      if (rows.length === 0) return;
      steps.push({
        key: `${key}-length-${laneIdx}`,
        stepNo: steps.length + 1,
        take: fmt(lane.width),
        stackQty,
        stackUnit: "条",
        cutLabel: "L",
        inputLabel: "L",
        rows,
      });
    });

    return {
      key: `recovery-block-${blockIdx}-${key}`,
      take: recoveryTakeLabel(sample, locale),
      stackQty,
      stackUnit: "条",
      trim: 0,
      steps,
    };
  });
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
    const boardType = productionLengthBoardType(board, mergeStandardPool);
    const cutSource = boardCutSource(board);
    const key = `${cutSource}|||${color}|||${width}|||${boardType}|||${board.board_size}|||${board.trim_loss ?? 5}`;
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
        for (let i = 0; i < boardsOfPattern.length; i += 4) {
          chunks.push({
            sampleBoard,
            boardCount: boardsOfPattern.slice(i, i + 4).length,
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

type MaterialTakeLabel = '48" × 96"' | '30"' | '24"' | '12"';

function materialTakeLabelForWidth(width: number): MaterialTakeLabel | null {
  if (Math.abs(width - 1219.2) < 1) return '48" × 96"';
  if (Math.abs(width - 762) < 1) return '30"';
  if (Math.abs(width - 608.6) < 1) return '24"';
  if (Math.abs(width - 303.8) < 1) return '12"';
  return null;
}

function materialTakeDisplayLabel(label: MaterialTakeLabel): string {
  const labels: Record<MaterialTakeLabel, string> = {
    '48" × 96"': "1219.2 × 2438.4 mm",
    '30"': "762 mm",
    '24"': "608.6 mm",
    '12"': "303.8 mm",
  };
  return labels[label];
}

function countMaterialTakes(boards: Board[], t0Sheets: CutPlanT0Sheet[]) {
  const counts: Record<MaterialTakeLabel, number> = {
    '48" × 96"': t0Sheets.reduce((n, sheet) => n + (sheet.t0_sheet_stack || 1), 0),
    '30"': 0,
    '24"': 0,
    '12"': 0,
  };
  const seen = new Set<string>();

  for (const board of boards) {
    if (String(board.source || "").toLowerCase() === "recovery") continue;
    if (boardCutSource(board) !== "T1") continue;
    const targetWidth = targetWidthForBoard(board);
    const sourceWidth = sourceWidthForBoard(board, targetWidth);
    const label = materialTakeLabelForWidth(sourceWidth);
    if (!label) continue;
    const key = `${label}|||${board.source_stock_group_id || board.board_id}`;
    if (seen.has(key)) continue;
    seen.add(key);
    counts[label] += 1;
  }

  return counts;
}

function manualSideFromTake(take: string, wm: WorkerManualCopy): string {
  const widthMatch = take.match(/^W-([\d.]+)/i);
  if (widthMatch) return `${fmt(parseFloat(widthMatch[1]))} mm`;
  const mmMatch = take.match(/^([\d.]+(?:\.\d+)?)\s*mm$/i);
  if (mmMatch) return `${fmt(parseFloat(mmMatch[1]))} mm`;
  const numericMatch = take.match(/^([\d.]+)$/);
  if (numericMatch) return `${fmt(parseFloat(numericMatch[1]))} mm`;
  const inchMatch = take.match(/(48|30|24|12)"/);
  if (inchMatch) {
    const mmByInch: Record<string, string> = {
      "48": "1219.2 mm",
      "30": "762 mm",
      "24": "608.6 mm",
      "12": "303.8 mm",
    };
    return mmByInch[inchMatch[1]] || wm.currentWidth;
  }
  return wm.currentWidth;
}

function manualSourceLine(take: string, wm: WorkerManualCopy): string {
  const widthMatch = take.match(/^W-([\d.]+)/i);
  if (widthMatch) return wm.useStripsFromPrevious(fmt(parseFloat(widthMatch[1])));
  const numericMatch = take.match(/^([\d.]+)$/);
  if (numericMatch) return wm.useStripsFromPrevious(fmt(parseFloat(numericMatch[1])));
  if (take.includes("48") && take.includes("96")) return wm.takeRawSheets;
  return wm.takeBoards(take);
}

function manualLeftoverLine(note: string, wm: WorkerManualCopy, lc: Record<string, string>): string {
  if (note === "RCV") return wm.keepRecoveredLeftover;
  if (note === lc.noteWaste || note === copy.en.noteWaste || note === copy.zh.noteWaste || note === copy.es.noteWaste) {
    return wm.wasteLeftover;
  }
  return wm.keepLeftover(note);
}

function isWidthCutStep(step: CutPlanStep, lc: Record<string, string>) {
  return step.cutLabel === lc.widthCut || step.inputLabel === lc.cutWidth || step.cutLabel === "W";
}

function isPrimaryRipStep(step: CutPlanStep, lc: Record<string, string>, isVerticalRip: boolean) {
  return isVerticalRip
    ? step.cutLabel === lc.lengthCut || step.inputLabel === lc.cutLength
    : isWidthCutStep(step, lc);
}

const MACHINE_MAX_STACK_QTY = 4;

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
  const layoutMap = new Map<string, { width: number; order: number; rows: CutPlanInputRow[]; boards: number }>();
  for (const block of blocks) {
    for (const step of block.steps) {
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
        layout = { width, order: layoutMap.size, rows: strippedRows, boards: 0 };
        layoutMap.set(key, layout);
      }
      // step.stackQty strips in this block share this exact layout.
      layout.boards += Math.max(1, step.stackQty);
    }
  }
  return Array.from(layoutMap.values())
    .sort((a, b) => a.width - b.width || (b.rows[0]?.value || 0) - (a.rows[0]?.value || 0) || a.order - b.order)
    .map((layout) => {
      // Split the strips sharing this layout into stacking passes of at most 4.
      const entries: T1CutPlanGroup["entries"] = [];
      let remaining = layout.boards;
      let passIdx = 0;
      while (remaining > 0) {
        const stackQty = Math.min(MACHINE_MAX_STACK_QTY, remaining);
        entries.push({
          key: `take-${numericKey(layout.width)}-${layout.order}-${passIdx}`,
          stackQty,
          rows: layout.rows.map((row, ri) => ({ ...row, key: `${row.key}-p${passIdx}-${ri}` })),
        });
        remaining -= stackQty;
        passIdx += 1;
      }
      return { width: layout.width, entries };
    });
}

function stripWidthFromTake(take: string): number | null {
  const match = take.match(/^W-([\d.]+)/i);
  if (!match) return null;
  const width = parseFloat(match[1]);
  return Number.isFinite(width) ? width : null;
}

function manualOperationSourceLine(take: string, wm: WorkerManualCopy): string | undefined {
  const width = stripWidthFromTake(take);
  if (width == null) return undefined;
  return wm.useStrips(fmt(width));
}

function workerManualInputs(step: CutPlanStep): WorkerManualInput[] {
  return step.rows
    .filter((row) => !row.isLeftover)
    .map((row) => ({
      size: row.sizeLabel || fmt(row.value),
      pieces: row.pieces,
      components: row.components,
    }));
}

function workerManualLeftovers(step: CutPlanStep, wm: WorkerManualCopy, lc: Record<string, string>): string[] {
  return step.rows
    .filter((row) => row.isLeftover && row.note)
    .map((row) => manualLeftoverLine(row.note as string, wm, lc));
}

function workerManualOperation(step: CutPlanStep, lc: Record<string, string>, wm: WorkerManualCopy, label?: string): WorkerManualOperation {
  const widthCut = isWidthCutStep(step, lc);
  return {
    key: step.key,
    label,
    sourceLine: label ? manualOperationSourceLine(step.take, wm) : undefined,
    feedLine: widthCut
      ? wm.putLongSide
      : wm.putSide(manualSideFromTake(step.take, wm)),
    inputs: workerManualInputs(step),
    leftoverLines: workerManualLeftovers(step, wm, lc),
  };
}

function shouldMergeWithNextStep(step: CutPlanStep, nextStep: CutPlanStep | undefined, lc: Record<string, string>) {
  if (!nextStep || !isWidthCutStep(step, lc) || isWidthCutStep(nextStep, lc)) return false;
  const inputs = workerManualInputs(step);
  if (inputs.length !== 1) return false;
  const nextWidth = stripWidthFromTake(nextStep.take);
  if (nextWidth == null) return false;
  const currentWidth = parseFloat(inputs[0].size);
  return Number.isFinite(currentWidth) && Math.abs(currentWidth - nextWidth) < 0.5;
}

function workerManualStepSignature(step: WorkerManualStep): string {
  return JSON.stringify({
    sourceLine: step.sourceLine,
    stackQty: step.stackQty,
    stackUnit: step.stackUnit,
    operations: step.operations.map((operation) => ({
      label: operation.label,
      sourceLine: operation.sourceLine,
      feedLine: operation.feedLine,
      inputs: operation.inputs,
      leftoverLines: operation.leftoverLines,
      stackQty: operation.stackQty,
      stackUnit: operation.stackUnit,
    })),
  });
}

function workerManualOperationLabel(index: number): string {
  if (index >= 0 && index < 26) return String.fromCharCode(65 + index);
  return `${index + 1}`;
}

function cutPlanRowsSignature(rows: CutPlanInputRow[]) {
  return rows.map((row) => ({
    value: Math.round(row.value * 10) / 10,
    sizeLabel: row.sizeLabel || "",
    pieces: row.pieces,
    note: row.note || "",
    isLeftover: !!row.isLeftover,
  }));
}

function workerManualWidthStackSignature(step: WorkerManualStep, lc: Record<string, string>): string | null {
  const widthStep = step.widthCutStep;
  const lengthSteps = step.lengthCutSteps || [];
  const firstLengthStep = lengthSteps[0];
  if (!widthStep || !firstLengthStep || step.repeatCount !== 1) return null;
  if (!isWidthCutStep(widthStep, lc) || isWidthCutStep(firstLengthStep, lc)) return null;

  const widthInputs = workerManualInputs(widthStep);
  if (widthInputs.length !== 1) return null;
  const widthInput = parseFloat(widthInputs[0].size);
  const stripWidth = stripWidthFromTake(firstLengthStep.take);
  if (!Number.isFinite(widthInput) || stripWidth == null || Math.abs(widthInput - stripWidth) >= 0.5) {
    return null;
  }

  const hasSameLengthSource = lengthSteps.every((lengthStep) => {
    const nextWidth = stripWidthFromTake(lengthStep.take);
    return nextWidth != null &&
      Math.abs(nextWidth - stripWidth) < 0.5 &&
      lengthStep.stackUnit === firstLengthStep.stackUnit;
  });
  if (!hasSameLengthSource) return null;

  const widthOperation = step.operations[0];
  const firstLengthOperation = step.operations[1];
  if (!widthOperation || !firstLengthOperation) return null;

  return JSON.stringify({
    sourceLine: step.sourceLine,
    stackUnit: step.stackUnit,
    widthStep: {
      take: widthStep.take,
      inputLabel: widthStep.inputLabel,
      cutLabel: widthStep.cutLabel,
      stackUnit: widthStep.stackUnit,
      rows: cutPlanRowsSignature(widthStep.rows),
    },
    widthOperation: {
      feedLine: widthOperation.feedLine,
      inputs: widthOperation.inputs,
      leftoverLines: widthOperation.leftoverLines,
    },
    lengthSource: {
      take: firstLengthStep.take,
      stackUnit: firstLengthStep.stackUnit,
      sourceLine: firstLengthOperation.sourceLine || "",
    },
  });
}

function normalizeStackedWidthManualOperations(step: WorkerManualStep): WorkerManualOperation[] {
  const widthOperation = step.operations[0];
  const lengthOperations = step.operations.slice(1);
  const lengthSteps = step.lengthCutSteps || [];

  return [
    { ...widthOperation, label: workerManualOperationLabel(0), stackQty: undefined, stackUnit: undefined },
    ...lengthOperations.map((operation, index) => {
      const lengthStep = lengthSteps[index];
      return {
        ...operation,
        label: workerManualOperationLabel(index + 1),
        stackQty: lengthStep?.stackQty || operation.stackQty,
        stackUnit: lengthStep?.stackUnit || operation.stackUnit,
      };
    }),
  ];
}

function mergeWorkerManualWidthStacks(steps: WorkerManualStep[], lc: Record<string, string>): WorkerManualStep[] {
  const merged: WorkerManualStep[] = [];

  for (const step of steps) {
    const stepSignature = workerManualWidthStackSignature(step, lc);
    const previous = merged[merged.length - 1];
    const previousSignature = previous ? workerManualWidthStackSignature(previous, lc) : null;

    if (
      previous &&
      previousSignature &&
      stepSignature &&
      previousSignature === stepSignature &&
      previous.stackQty + step.stackQty <= WORKER_MANUAL_MAX_STACK_QTY &&
      (step.lengthCutSteps || []).length === 1
    ) {
      previous.key = `${previous.key}-${step.key}`;
      previous.stackQty += step.stackQty;
      previous.lengthCutSteps = [...(previous.lengthCutSteps || []), ...(step.lengthCutSteps || [])];
      previous.operations = normalizeStackedWidthManualOperations({
        ...previous,
        operations: [...previous.operations, ...step.operations.slice(1)],
      });
      continue;
    }

    merged.push(step);
  }

  return merged;
}

function buildWorkerManualSteps(blocks: CutPlanBlock[], lc: Record<string, string>, wm: WorkerManualCopy): WorkerManualStep[] {
  const steps: WorkerManualStep[] = [];

  for (const block of blocks) {
    for (let index = 0; index < block.steps.length; index += 1) {
      const step = block.steps[index];
      if (workerManualInputs(step).length === 0) continue;
      const nextStep = block.steps[index + 1];
      const mergeNext = shouldMergeWithNextStep(step, nextStep, lc);
      const operations = mergeNext && nextStep
        ? [
            workerManualOperation(step, lc, wm, `${wm.step} 1`),
            workerManualOperation(nextStep, lc, wm, `${wm.step} 2`),
          ]
        : [workerManualOperation(step, lc, wm)];

      const manualStep: WorkerManualStep = {
        key: mergeNext && nextStep ? `${block.key}-${step.key}-${nextStep.key}` : `${block.key}-${step.key}`,
        sourceLine: manualSourceLine(step.take, wm),
        stackQty: step.stackQty,
        stackUnit: step.stackUnit,
        operations,
        repeatCount: 1,
        widthCutStep: mergeNext && nextStep ? step : undefined,
        lengthCutSteps: mergeNext && nextStep ? [nextStep] : undefined,
      };

      const previous = steps[steps.length - 1];
      const previousSignature = previous ? workerManualStepSignature(previous) : "";
      const currentSignature = workerManualStepSignature(manualStep);

      if (previous && previousSignature === currentSignature) {
        previous.repeatCount += 1;
      } else {
        steps.push(manualStep);
      }
      if (mergeNext) index += 1;
    }
  }

  return mergeWorkerManualWidthStacks(steps, lc);
}

function useCutPlanManualData(boards: Board[], cutResult: CutResult | null | undefined, localeKey: LocaleKey, wm: WorkerManualCopy) {
  const lc = copy[localeKey] || copy.en;
  const isVerticalRip = isVerticalRipResult(cutResult);
  const mergeStandardPool = isStackEfficiencyResult(cutResult);

  const t0Sheets = useMemo<CutPlanT0Sheet[]>(() => {
    const fromPlan = (cutResult?.t0_plan?.t0_sheets || [])
      .map((sheet) => sheet as CutPlanT0Sheet)
      .filter((sheet) => !!sheet.sheet_id);
    if (fromPlan.length > 0) return fromPlan;

    return Array.from(new Set(boards.map((board) => board.t0_sheet_id).filter(Boolean) as string[]))
      .map((sheet_id) => ({ sheet_id }));
  }, [boards, cutResult]);

  const materialTakeCounts = useMemo(
    () => countMaterialTakes(boards, t0Sheets),
    [boards, t0Sheets]
  );

  const planBlocks = useMemo(() => {
    const rawBlocks: CutPlanBlock[] = [];
    const stockBlocks: CutPlanBlock[] = [];
    const globalTrim = cutResult?.summary?.config_trim_loss_mm ?? 5;

    t0Sheets.forEach((sheet, sheetIdx) => {
      const widthGroups = t0WidthGroupsForSheet(sheet, boards);
      if (widthGroups.length === 0) return;
      // Vertical-rip orders may also contain the full stretcher sheets. Those
      // sheets intentionally retain the original horizontal-rip process.
      const sheetIsVerticalRip = isVerticalRip && sheet.layout_orientation === "landscape_long_axis";
      const sheetTrim = typeof sheet.trim_loss === "number" ? sheet.trim_loss : globalTrim;
      const sheetWidthWaste = t0SheetWidthWaste(sheet, widthGroups, sheetTrim);

      const steps: CutPlanStep[] = [{
        key: `raw-${sheetIdx}-width`,
        stepNo: 1,
        take: lc.rawSheets,
        stackQty: capStackQty(sheet.t0_sheet_stack || 1),
        stackUnit: lc.sheets,
        cutLabel: sheetIsVerticalRip ? lc.lengthCut : lc.widthCut,
        inputLabel: sheetIsVerticalRip ? lc.cutLength : lc.cutWidth,
        rows: [
          ...widthGroups.map((group) => ({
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
              steps.push({
                key: `raw-${sheetIdx}-length-${widthGroup.rowNo}-${targetGroup.rowNo}-${sectionIdx}-${patternIdx}`,
                stepNo: stepNo++,
                take: `W-${fmt(targetGroup.width)}`,
                stackQty: capStackQty(pattern.boardCount),
                stackUnit: lc.strips,
                cutLabel: sheetIsVerticalRip ? lc.widthCut : lc.lengthCut,
                inputLabel: sheetIsVerticalRip ? lc.cutWidth : lc.cutLength,
                rows: sheetIsVerticalRip
                  ? rowsForCutWidths(pattern, `raw-${sheetIdx}-length-${widthGroup.rowNo}-${targetGroup.rowNo}-${sectionIdx}-${patternIdx}`, targetGroup.width, localeKey)
                  : rowsForCutLengths(pattern, `raw-${sheetIdx}-length-${widthGroup.rowNo}-${targetGroup.rowNo}-${sectionIdx}-${patternIdx}`, targetGroup.width, localeKey),
              });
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
  }, [boards, cutResult?.summary?.config_trim_loss_mm, isVerticalRip, lc.cutLength, lc.cutWidth, lc.lengthCut, lc.rawSheets, lc.sheets, lc.strips, lc.widthCut, localeKey, mergeStandardPool, t0Sheets]);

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

  const sections: WorkerManualSection[] = [
    {
      key: "t1",
      title: lc.t1SectionTitle,
      steps: buildWorkerManualSteps(planBlocks.stockBlocks, lc, wm),
    },
    {
      key: "t0",
      title: lc.t0SectionTitle,
      steps: buildWorkerManualSteps(planBlocks.rawBlocks, lc, wm),
    },
    {
      key: "recovery",
      title: lc.recoverySectionTitle,
      steps: buildWorkerManualSteps(recoveryBlocks, lc, wm),
    },
    {
      key: "waste",
      title: lc.wasteSectionTitle,
      summaryRows: wasteSummaryRows,
      summaryType: "waste" as const,
    },
    {
      key: "recovered",
      title: lc.recoveredSectionTitle,
      summaryRows: recoveredSummaryRows,
      summaryType: "recovered" as const,
    },
  ].filter((section) => {
    if (section.steps) return section.steps.length > 0;
    return (section.summaryRows?.length || 0) > 0;
  });

  return {
    materialTakeCounts,
    sections,
  };
}

function BoldNumbers({ text }: { text: string }) {
  const parts = text.split(/(\d[\d.,]*)/g);
  return (
    <>
      {parts.map((part, i) =>
        /^\d[\d.,]*$/.test(part) ? <strong key={i}>{part}</strong> : part
      )}
    </>
  );
}

function WorkerManualMachineInput({ inputs, wm }: { inputs: WorkerManualInput[]; wm: WorkerManualCopy }) {
  if (inputs.length === 1) {
    const input = inputs[0];
    const comps = input.components?.length ? ` (${input.components.join(", ")})` : "";
    return <p><BoldNumbers text={wm.machineInputOne(input.size, input.pieces)} /><span className="text-slate-500">{comps}</span></p>;
  }

  return (
    <div>
      <p>{wm.machineInputTitle}</p>
      <ol className="worker-manual-input-list">
        {inputs.map((input, index) => {
          const comps = input.components?.length ? ` (${input.components.join(", ")})` : "";
          return (
            <li key={`${input.size}-${input.pieces}-${index}`}>
              <BoldNumbers text={`${input.size} mm, Pieces ${input.pieces}`} /><span className="text-slate-500">{comps}</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function WorkerManualCheckBox() {
  return <span className="worker-manual-check absolute top-4 right-4 block w-8 h-8 border-2 border-slate-950 rounded" aria-hidden="true" />;
}

function WorkerManualRepeatChecks({ count, wm }: { count: number; wm: WorkerManualCopy }) {
  if (count <= 1) return null;
  return (
    <div className="worker-manual-repeat border-t border-slate-200 pt-2 mt-2">
      <p className="font-semibold text-[16px]">{wm.repeatTimes(count)}</p>
      <div className="worker-manual-repeat-grid flex flex-wrap gap-x-4 gap-y-2">
        {Array.from({ length: count }, (_, index) => (
          <span key={index} className="worker-manual-repeat-item inline-flex items-center gap-1.5 font-semibold text-[16px]">
            <span className="worker-manual-repeat-check inline-block w-5 h-5 border-2 border-slate-950 rounded-sm" aria-hidden="true" />
            <span>{index + 1}</span>
          </span>
        ))}
      </div>
    </div>
  );
}

function WorkerManualOperationBlock({
  operation,
  showLabel,
  wm,
}: {
  operation: WorkerManualOperation;
  showLabel: boolean;
  wm: WorkerManualCopy;
}) {
  return (
    <div className={showLabel ? "worker-manual-operation border-t border-slate-200 pt-2 mt-2" : undefined}>
      {showLabel && operation.label && (
        <p className="worker-manual-operation-label font-bold text-[17px]">{operation.label}</p>
      )}
      {operation.sourceLine && (
        <p><BoldNumbers text={operation.sourceLine + (operation.stackQty ? `   ${wm.stack(operation.stackQty)}` : "")} /></p>
      )}
      {!operation.sourceLine && operation.stackQty && <p><BoldNumbers text={wm.stack(operation.stackQty)} /></p>}
      <p><BoldNumbers text={operation.feedLine} /></p>
      <WorkerManualMachineInput inputs={operation.inputs} wm={wm} />
      {operation.leftoverLines.map((line, index) => (
        <p key={`${line}-${index}`}><BoldNumbers text={line} /></p>
      ))}
    </div>
  );
}

export function WorkerManual({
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
  const localeKey: LocaleKey = locale === "zh" || locale === "es" ? locale : "en";
  const wm = workerManualCopy[localeKey] || workerManualCopy.en;
  
  const cabinetCount = useMemo(() => {
    const breakdownCount = Object.keys(cutResult?.cabinet_breakdown || {}).length;
    if (breakdownCount > 0) return breakdownCount;

    return new Set(
      boards
        .flatMap((board) => board.parts || [])
        .map((part) => part.cab_id)
        .filter((cabId) => cabId && cabId !== "?" && cabId !== "Unknown")
    ).size;
  }, [boards, cutResult?.cabinet_breakdown]);

  const { getColor } = useBoxColors();
  const selectedColor = boards[0]?.color || DEFAULT_BOX_COLOR;
  const materialLabel = colorLabel(getColor(selectedColor), localeKey);
  const material = /18\s*mm/i.test(materialLabel) ? materialLabel : `${materialLabel} 18mm`;
  const trimSetting = cutResult?.summary?.config_trim_loss_mm ?? 5;
  const { materialTakeCounts, sections } = useCutPlanManualData(boards, cutResult, localeKey, wm);
  const materialTakeRows = [
    { label: materialTakeDisplayLabel('48" × 96"'), count: materialTakeCounts['48" × 96"'] },
    { label: materialTakeDisplayLabel('30"'), count: materialTakeCounts['30"'] },
    { label: materialTakeDisplayLabel('24"'), count: materialTakeCounts['24"'] },
    { label: materialTakeDisplayLabel('12"'), count: materialTakeCounts['12"'] },
  ].filter((row) => row.count > 0);

  const handlePrint = () => {
    if (!printRef.current) return;
    const pw = window.open("", "_blank", "width=1000,height=800");
    if (!pw) {
      alert("Popup blocked — please allow popups for printing.");
      return;
    }

    const clone = printRef.current.cloneNode(true) as HTMLElement;
    clone.querySelectorAll(".worker-manual-no-print").forEach((el) => el.remove());

    pw.document.open();
    pw.document.write(`<!DOCTYPE html><html lang="${localeKey === "zh" ? "zh-CN" : localeKey}"><head><meta charset="utf-8"><title>${wm.title} — ${orderLabel}</title></head><body></body></html>`);
    pw.document.close();

    const printStyle = pw.document.createElement("style");
    printStyle.textContent = `
      :root { --font-sans: ${PRINT_FONT_STACK}; }
      * {
        box-sizing: border-box;
        -webkit-print-color-adjust: exact !important;
        print-color-adjust: exact !important;
      }
      html, body {
        margin: 0;
        padding: 0;
        background: #fff;
        color: #111827;
        font-family: var(--font-sans);
      }
      .worker-manual-root {
        background: #fff !important;
        border: 0 !important;
        box-shadow: none !important;
      }
      .worker-manual-toolbar { display: none !important; }
      .worker-manual-page {
        width: 100%;
        min-height: 277mm;
        padding: 0;
        break-after: page;
        page-break-after: always;
      }
      .worker-manual-page:last-child {
        break-after: auto;
        page-break-after: auto;
      }
      .worker-manual-header {
        border-bottom: 1px solid #d1d5db;
        padding-bottom: 5mm;
        margin-bottom: 5mm;
      }
      .worker-manual-kicker {
        font-size: 13px;
        font-weight: 700;
        color: #6b7280;
        text-transform: uppercase;
        margin-bottom: 2mm;
      }
      .worker-manual-title {
        font-size: 24px;
        line-height: 1.15;
        font-weight: 800;
        margin: 0 0 3mm;
      }
      .worker-manual-meta {
        display: flex;
        flex-wrap: wrap;
        gap: 1.5mm 6mm;
        font-size: 15px;
      }
      .worker-manual-material-list {
        margin-top: 5mm;
        padding: 4mm;
        border: 1px solid #d1d5db;
        background: #f9fafb;
      }
      .worker-manual-material-list span.font-bold {
        margin: 0 0 2mm;
        font-size: 16px;
      }
      .worker-manual-material-grid {
        display: flex;
        flex-wrap: wrap;
        gap: 1mm 6mm;
        font-size: 15px;
      }
      .worker-manual-section-title {
        font-size: 21px;
        margin: 0 0 4mm;
      }
      .worker-manual-steps {
        display: grid;
        grid-template-columns: minmax(0, 1fr);
        gap: 6mm;
        align-items: start;
      }
      .worker-manual-step {
        position: relative;
        border: 1px solid #cbd5e1;
        border-radius: 4px;
        padding: 3.5mm 12mm 3.5mm 3.5mm;
        break-inside: avoid;
        page-break-inside: avoid;
      }
      .worker-manual-check {
        position: absolute;
        top: 3.5mm;
        right: 3.5mm;
        width: 7mm;
        height: 7mm;
        border: 0.7mm solid #111827;
        border-radius: 1mm;
        display: block;
      }
      .worker-manual-step h4 {
        margin: 0 0 2.5mm;
        font-size: 17px;
        line-height: 1.2;
      }
      .worker-manual-step p,
      .worker-manual-step li {
        font-size: 16px;
        line-height: 1.35;
        margin: 0 0 1.5mm;
      }
      .worker-manual-input-list {
        margin: 1mm 0 1.5mm 5mm;
        padding: 0;
      }
      .worker-manual-operation {
        border-top: 1px solid #e5e7eb;
        padding-top: 2mm;
        margin-top: 2mm;
      }
      .worker-manual-operation-label {
        font-weight: 800;
        margin-bottom: 1mm !important;
      }
      .worker-manual-repeat {
        border-top: 1px solid #e5e7eb;
        padding-top: 2mm;
        margin-top: 2mm;
      }
      .worker-manual-repeat p {
        font-weight: 700;
      }
      .worker-manual-repeat-grid {
        display: flex;
        flex-wrap: wrap;
        gap: 2mm 4mm;
      }
      .worker-manual-repeat-item {
        display: inline-flex;
        align-items: center;
        gap: 1.2mm;
        font-size: 15px;
        font-weight: 700;
      }
      .worker-manual-repeat-check {
        width: 5mm;
        height: 5mm;
        border: 0.5mm solid #111827;
        border-radius: 0.8mm;
        display: inline-block;
      }
      .worker-manual-summary {
        width: 100%;
        border-collapse: collapse;
        font-size: 16px;
      }
      .worker-manual-summary th,
      .worker-manual-summary td {
        border: 1px solid #cbd5e1;
        padding: 3mm;
        text-align: left;
      }
      .worker-manual-summary th {
        background: #f3f4f6;
        color: #374151;
      }
      @media print {
        @page { size: A4 portrait; margin: 10mm 12mm; }
      }
    `;
    pw.document.head.appendChild(printStyle);
    pw.document.body.appendChild(clone);

    setTimeout(() => {
      try { pw.print(); } catch {}
    }, 500);
  };

  if (boards.length === 0 || sections.length === 0) {
    return (
      <div className="bg-card rounded-xl shadow-apple border border-border/30 p-12 text-center text-apple-gray text-[15px]">
        {wm.noData}
      </div>
    );
  }

  const renderHeader = (showMaterialList: boolean) => (
    <div className="worker-manual-header border-b border-slate-200 pb-4 mb-4">
      <div className="worker-manual-kicker worker-manual-no-print text-[13px] font-semibold uppercase text-apple-gray mb-2">{wm.title}</div>
      <h2 className="worker-manual-title text-[22px] font-bold leading-tight mb-2">{wm.orderNo}: {orderLabel}</h2>
      <div className="worker-manual-meta text-[16px] flex flex-wrap gap-x-6">
        <div><strong>{wm.cabinets}:</strong> {cabinetCount}</div>
        <div><strong>{wm.material}:</strong> {material}</div>
        <div><strong>{wm.trim}:</strong> {trimSetting}mm</div>
      </div>
      {showMaterialList && materialTakeRows.length > 0 && (
        <div className="worker-manual-material-list mt-4 p-3 border border-slate-200 bg-slate-50 rounded">
          <div className="worker-manual-material-grid flex flex-wrap gap-x-6 gap-y-1 text-[15px]">
            <span className="font-bold">{wm.materialTakeList}</span>
            {materialTakeRows.map((row) => (
              <span key={row.label}>{row.label} : <strong>{row.count}</strong> {wm.sheets}</span>
            ))}
          </div>
        </div>
      )}
    </div>
  );

  const renderSummary = (section: WorkerManualSection) => (
    <table className="worker-manual-summary">
      <thead>
        <tr>
          <th>{section.summaryType === "recovered" ? wm.summaryType : wm.summaryArea}</th>
          {section.summaryType === "recovered" && <th>{wm.summarySize}</th>}
          <th>{wm.summaryQty}</th>
        </tr>
      </thead>
      <tbody>
        {(section.summaryRows || []).map((row) => (
          <tr key={row.key}>
            <td>{row.label}</td>
            {section.summaryType === "recovered" && <td>{row.size || "-"}</td>}
            <td>{row.count}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );

  return (
    <div ref={printRef} className="worker-manual-root bg-card rounded-xl shadow-apple border border-border/30 overflow-hidden">
      <div className="worker-manual-toolbar worker-manual-no-print p-4 border-b border-border/50 flex items-center justify-between">
        <div>
          <h2 className="text-[22px] font-bold text-foreground leading-tight">{wm.title}</h2>
          <p className="text-[12px] text-apple-gray mt-1">{wm.orderNo}: {orderLabel}</p>
        </div>
        <button
          onClick={handlePrint}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-foreground text-white text-[13px] font-semibold hover:bg-foreground/90 transition-colors shadow-sm"
        >
          <Printer size={14} /> {wm.print}
        </button>
      </div>

      <div className="p-4 space-y-4">
        {sections.map((section, sectionIndex) => (
          <section key={section.key} className="worker-manual-page bg-white border border-border/40 rounded-lg p-5">
            {sectionIndex === 0 && renderHeader(true)}
            <h3 className="worker-manual-section-title">{section.title}</h3>
            {section.steps ? (
              <div className="worker-manual-steps grid grid-cols-1 gap-6">
                {section.steps.map((step) => (
                  <div key={step.key} className="worker-manual-step relative border border-slate-300 rounded p-4 pr-14">
                    <WorkerManualCheckBox />
                    <p><BoldNumbers text={`${step.sourceLine}   ${wm.stack(step.stackQty)}`} /></p>
                    {step.operations.map((operation) => (
                      <WorkerManualOperationBlock
                        key={operation.key}
                        operation={operation}
                        showLabel={step.operations.length > 1}
                        wm={wm}
                      />
                    ))}
                    <WorkerManualRepeatChecks count={step.repeatCount} wm={wm} />
                  </div>
                ))}
              </div>
            ) : (
              renderSummary(section)
            )}
          </section>
        ))}
      </div>
    </div>
  );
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
  const t0Sheets = useMemo<CutPlanT0Sheet[]>(() => {
    const fromPlan = (cutResult?.t0_plan?.t0_sheets || [])
      .map((sheet) => sheet as CutPlanT0Sheet)
      .filter((sheet) => !!sheet.sheet_id);
    if (fromPlan.length > 0) return fromPlan;

    return Array.from(new Set(boards.map((board) => board.t0_sheet_id).filter(Boolean) as string[]))
      .map((sheet_id) => ({ sheet_id }));
  }, [boards, cutResult]);
  const planBlocks = useMemo(() => {
    const rawBlocks: CutPlanBlock[] = [];
    const stockBlocks: CutPlanBlock[] = [];
    const globalTrim = cutResult?.summary?.config_trim_loss_mm ?? 5;

    t0Sheets.forEach((sheet, sheetIdx) => {
      const widthGroups = t0WidthGroupsForSheet(sheet, boards);
      if (widthGroups.length === 0) return;
      // A vertical-rip result can include full dedicated stretcher sheets.
      // They use the legacy horizontal-rip sequence and portrait layout.
      const sheetIsVerticalRip = isVerticalRip && sheet.layout_orientation === "landscape_long_axis";
      const sheetTrim = typeof sheet.trim_loss === "number" ? sheet.trim_loss : globalTrim;
      const sheetWidthWaste = t0SheetWidthWaste(sheet, widthGroups, sheetTrim);

      const steps: CutPlanStep[] = [{
        key: `raw-${sheetIdx}-width`,
        stepNo: 1,
        take: lc.rawSheets,
        stackQty: capStackQty(sheet.t0_sheet_stack || 1),
        stackUnit: lc.sheets,
        cutLabel: sheetIsVerticalRip ? lc.lengthCut : lc.widthCut,
        inputLabel: sheetIsVerticalRip ? lc.cutLength : lc.cutWidth,
        rows: [
          ...widthGroups.map((group) => ({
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
              steps.push({
                key: `raw-${sheetIdx}-length-${widthGroup.rowNo}-${targetGroup.rowNo}-${sectionIdx}-${patternIdx}`,
                stepNo: stepNo++,
                take: `W-${fmt(targetGroup.width)}`,
                stackQty: capStackQty(pattern.boardCount),
                stackUnit: lc.strips,
                cutLabel: sheetIsVerticalRip ? lc.widthCut : lc.lengthCut,
                inputLabel: sheetIsVerticalRip ? lc.cutWidth : lc.cutLength,
                rows: sheetIsVerticalRip
                  ? rowsForCutWidths(pattern, `raw-${sheetIdx}-length-${widthGroup.rowNo}-${targetGroup.rowNo}-${sectionIdx}-${patternIdx}`, targetGroup.width, localeKey)
                  : rowsForCutLengths(pattern, `raw-${sheetIdx}-length-${widthGroup.rowNo}-${targetGroup.rowNo}-${sectionIdx}-${patternIdx}`, targetGroup.width, localeKey),
              });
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
          stackUnit: lc.strips,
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
        stackUnit: lc.strips,
        cutLabel: isVerticalRip ? lc.widthCut : lc.lengthCut,
        inputLabel: isVerticalRip ? lc.cutWidth : lc.cutLength,
        rows: isVerticalRip
          ? rowsForCutWidths(item.pattern, `${item.key}-${item.sectionIdx}-${item.patternIdx}`, item.targetWidth, localeKey)
          : rowsForCutLengths(item.pattern, `${item.key}-${item.sectionIdx}-${item.patternIdx}`, item.targetWidth, localeKey),
      });

      stockBlocks.push({
        key: `stock-block-${blockIdx}-${item.key}`,
        take: item.take,
        stackQty: capStackQty(item.stackQty),
        stackUnit: lc.strips,
        trim: item.trim,
        steps,
      });
    });

    rawBlocks.sort((a, b) => {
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
	  }, [boards, cutResult?.summary?.config_trim_loss_mm, isVerticalRip, lc.cutLength, lc.cutWidth, lc.lengthCut, lc.rawSheets, lc.sheets, lc.strips, lc.widthCut, localeKey, mergeStandardPool, t0Sheets]);

  const recoveryBlocks = useMemo(
    () => buildRecoveryBlocks(cutResult?.recovery_cutting_boards || [], localeKey),
    [cutResult?.recovery_cutting_boards, localeKey]
  );
  const wasteSummaryRows = useMemo(
    () => buildWasteSummaryRows(cutResult, boards, localeKey),
    [boards, cutResult, localeKey]
  );
  const recoveredSummaryRows = useMemo(
    () => buildRecoveredSummaryRows(cutResult),
    [cutResult]
  );

  const t0Batches = useMemo(() => planBlocks.rawBlocks.map((block) => {
    const sheet = t0Sheets.find((entry) => entry.sheet_id === block.sheetId);
    const blockIsVerticalRip = isVerticalRip
      && (sheet?.layout_orientation ?? "landscape_long_axis") === "landscape_long_axis";
    return {
      block,
      widthStep: block.steps.find((step) => isPrimaryRipStep(step, lc, blockIsVerticalRip)),
      cutGroups: buildT1CutPlanGroups([block], lc, blockIsVerticalRip),
    };
  }).filter((batch): batch is { block: CutPlanBlock; widthStep: CutPlanStep; cutGroups: T1CutPlanGroup[] } => !!batch.widthStep), [isVerticalRip, lc, planBlocks.rawBlocks, t0Sheets]);

  const stockT1CutGroups = useMemo(
    () => buildT1CutPlanGroups(planBlocks.stockBlocks, lc, isVerticalRip),
    [isVerticalRip, lc, planBlocks.stockBlocks]
  );

  const layoutSizeColorMap = useMemo(() => {
    const map: Record<string, (typeof SIZE_COLORS)[number]> = {};
    Array.from(new Set(boards.map((board) => board.board_size))).forEach((size, index) => {
      map[size] = SIZE_COLORS[index % SIZE_COLORS.length];
    });
    return map;
  }, [boards]);

  const layoutPatternNumbering = useMemo(() => ({
    byIndex: Object.fromEntries(boards.map((_, index) => [index, index + 1])),
    byFingerprint: {},
    total: boards.length,
  }), [boards]);

  const t0SheetLayoutById = useMemo(() => {
    const map = new Map<string, CutPlanT0Sheet>();
    for (const sheet of (cutResult?.t0_plan?.t0_sheets || [])) {
      if (sheet.sheet_id) map.set(sheet.sheet_id, sheet as CutPlanT0Sheet);
    }
    return map;
  }, [cutResult?.t0_plan?.t0_sheets]);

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
      .map((el) => el.cloneNode(true) as HTMLElement);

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
      .cut-plan-page-number {
        display: none;
      }
	      .cut-plan-print-root {
	        box-shadow: none !important;
	        border: 0 !important;
	        font-size: 14px !important;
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
	      .cut-plan-batch {
	        break-inside: avoid;
	        page-break-inside: avoid;
	      }
	      .cut-plan-batch + .cut-plan-batch {
	        break-before: page;
	        page-break-before: always;
	      }
	      .cut-plan-batch-heading {
	        padding-top: 4mm !important;
	        padding-bottom: 2mm !important;
	      }
	      .cut-plan-batch-heading h3 {
	        font-size: 15px !important;
	      }
	      .cut-plan-layout {
	        padding-bottom: 5mm !important;
	      }
	      .cut-plan-layout-frame {
	        height: 320px !important;
	      }
	      .cut-plan-layout-board {
	        max-width: 500px !important;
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
          display: block;
          position: fixed;
          right: 12mm;
          bottom: 5mm;
          color: #6b7280;
          font: 700 10px ${PRINT_FONT_STACK};
        }
        .cut-plan-page-number::after { content: ${pageNumberContent}; }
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

    setTimeout(() => {
      try { pw.print(); } catch {}
    }, 1000);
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

  const renderT0Batch = ({ block, widthStep, cutGroups }: { block: CutPlanBlock; widthStep: CutPlanStep; cutGroups: T1CutPlanGroup[] }, batchIndex: number) => {
    const layoutOrientation = block.sheetId
      ? t0SheetLayoutById.get(block.sheetId)?.layout_orientation ?? (isVerticalRip ? "landscape_long_axis" : "portrait_width_axis")
      : "portrait_width_axis";
    // Every sheet — including Vertical Rip — is drawn on the portrait board, so
    // the machine view lays them all down the same way. `layoutOrientation` still
    // tells the card which axis the rip lanes run along.
    const layoutClass = "-rotate-90 origin-center";
    return (
    <section
      key={block.key}
      className={`cut-plan-batch cut-plan-section cut-plan-section-t0 ${batchIndex > 0 ? "mt-8 border-t-2 border-border/60" : ""}`}
    >
      <div className="cut-plan-batch-heading px-4 pt-6 pb-3">
        <h3 className="text-[18px] font-bold text-foreground">{lc.cut} {batchIndex + 1}</h3>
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
                  sizeColorMap={layoutSizeColorMap}
                  onBoardClick={() => {}}
                  recoveredStrips={(t0SheetLayoutById.get(block.sheetId)?.recovered_strips || [])
                    .filter((strip) => typeof strip.width === "number")
                    .map((strip) => ({ width: strip.width as number, board_type: strip.board_type || "", label: strip.label }))}
                  patternNumbering={layoutPatternNumbering}
                  compactHeader={true}
                  hideLegend={true}
                  hideDirectionArrow={true}
                  hidePatternLabels={true}
                  rotatePartLabels={true}
                  textCutPlan={true}
                  prioritizeStacked={true}
                  bare={true}
                  layoutOrientation={layoutOrientation}
                  t0SheetStack={t0SheetLayoutById.get(block.sheetId)?.t0_sheet_stack || block.stackQty || 1}
                />
              </div>
            </div>
          </div>
        </div>
      )}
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
              <th className="px-4 py-2.5 text-center font-semibold text-apple-gray">{lc.cutLength} (mm)</th>
              <th className="px-4 py-2.5 text-center font-semibold text-apple-gray">{lc.stack}</th>
              <th className="px-4 py-2.5 text-center font-semibold text-apple-gray">{lc.pieces}</th>
            </tr>
          </thead>
          <tbody>
            {widthStep.rows.filter((row) => !row.isLeftover).map((row, index) => (
              <tr key={row.key} className="border-b border-border/20 last:border-0">
                <td className="px-4 py-2.5 text-center font-mono text-apple-gray">{index + 1}</td>
                <td className="px-4 py-2.5 text-center font-mono font-semibold text-foreground">{fmt(row.value)}</td>
                <td className="px-4 py-2.5 text-center font-mono font-semibold text-apple-red">{block.stackQty}</td>
                <td className="px-4 py-2.5 text-center font-mono font-semibold text-foreground">{row.pieces}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {cutGroups.length > 0 && renderT1ToT2(cutGroups)}
    </section>
    );
  };

  const renderT1ToT2 = (groups: T1CutPlanGroup[]) => (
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
              <th className="px-4 py-2.5 text-center font-semibold text-apple-gray">{lc.cutLength} (mm)</th>
              <th className="px-4 py-2.5 text-center font-semibold text-apple-gray">{lc.stack}</th>
              <th className="px-4 py-2.5 text-center font-semibold text-apple-gray">{lc.pieces}</th>
            </tr>
          </thead>
          <tbody>
            {groups.flatMap((group, groupIndex) => {
              let operationNo = 0;
              return [
                groupIndex > 0 ? <tr key={`gap-${groupIndex}-${group.width}`} className="cut-plan-gap-row"><td colSpan={4} /></tr> : null,
                <tr key={`take-${groupIndex}-${group.width}`} className="border-b border-border/20">
                  <td colSpan={4} className="px-4 py-2.5 text-center font-mono font-semibold text-foreground">take {fmt(group.width)}</td>
                </tr>,
                ...group.entries.flatMap((entry) => entry.rows.map((row) => {
                  operationNo += 1;
                  return (
                    <tr key={`${entry.key}-${row.key}`} className="border-b border-border/20 last:border-0">
                      <td className="px-4 py-2.5 text-center font-mono text-apple-gray">{operationNo}</td>
                      <td className="px-4 py-2.5 text-center font-mono font-semibold text-foreground">{fmt(row.value)}</td>
                      <td className="px-4 py-2.5 text-center font-mono font-semibold text-apple-red">{entry.stackQty}</td>
                      <td className="px-4 py-2.5 text-center font-mono font-semibold text-foreground">{row.pieces}</td>
                    </tr>
                  );
                })),
              ];
            })}
          </tbody>
        </table>
      </div>
    </div>
  );

  const unplacedStretchers = (cutResult?.issues?.unmatched_parts || [])
    .map((part) => part as Record<string, unknown>)
    .filter((part) => String(part.component || "").toLowerCase().includes("stretcher"));

  return (
    <div ref={printRef} className="cut-plan-print-root bg-card rounded-xl shadow-apple border border-border/30 overflow-hidden">
      <div className="p-4 border-b border-border/50 flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <h2 className="text-[22px] font-bold text-foreground leading-tight">{lc.orderNo}: {orderLabel}</h2>
          <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-[12px] text-apple-gray">
            <span className="inline-flex items-center gap-1.5">
              {lc.color}:
              <span className="w-2.5 h-2.5 rounded-full border border-black/10" style={{ backgroundColor: getColor(selectedColor).hex_color }} />
              <strong className="text-foreground font-semibold">{colorLabel(getColor(selectedColor), locale)}</strong>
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
        {t0Batches.map(renderT0Batch)}

        {stockT1CutGroups.length > 0 && (
          <section className="cut-plan-section cut-plan-section-t1">
            {renderT1ToT2(stockT1CutGroups)}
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

        <section className="cut-plan-section">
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
