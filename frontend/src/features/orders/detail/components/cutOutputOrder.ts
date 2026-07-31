import type { Board, CutResult, Part, RecoveryCuttingBoard } from "./types";
import { isVerticalRipAlgorithm } from "@/lib/order_actions";
import { boardFingerprint, getRipWidth } from "./utils";
import { getCutPlanLayoutOrder } from "./CutPlanTable";
import { compareT1StackOrder } from "./cutPlanSequence";

const MACHINE_MAX_STACK = 4;

export interface CutOutputRow {
  key: string;
  cutLabel: string;
  takeLabel: string;
  width: number;
  height: number;
  component: string;
  grainDirection: "LG" | "SG" | "NONE";
  qty: number;
}

function round1(n: number): number {
  return Math.round(n * 10) / 10;
}

function partSize(part: Part): { width: number; height: number } {
  return {
    width: round1((part.cut_width ?? part.Width) || 0),
    height: round1((part.cut_length ?? part.Height) || 0),
  };
}

function partGrainDirection(part: Part): CutOutputRow["grainDirection"] {
  const direction = String(part.grain_direction || "NONE").trim().toUpperCase();
  return direction === "LG" || direction === "SG" ? direction : "NONE";
}

function isVerticalRip(cutResult?: CutResult | null): boolean {
  return isVerticalRipAlgorithm(
    cutResult?.cut_algorithm || cutResult?.summary?.cut_algorithm,
  );
}

function isT0Board(board: Board): boolean {
  const source = String(board.source || "").toUpperCase();
  const boardType = String(board.board || board.board_type || "").toUpperCase();
  return !!board.t0_sheet_id || source === "T0" || boardType.startsWith("T0");
}

function orderPartsForTake(parts: Part[], verticalRip: boolean): Part[] {
  if (verticalRip) return [...parts];
  // Match Cut Plan T1→T2: longest cut first.
  return [...parts].sort(
    (a, b) => ((b.cut_length || b.Height) || 0) - ((a.cut_length || a.Height) || 0),
  );
}

function orderPartsRecovery(parts: Part[]): Part[] {
  // Match Cut Plan recovery length rows: shortest first.
  return [...parts].sort(
    (a, b) => ((a.cut_length || a.Height) || 0) - ((b.cut_length || b.Height) || 0),
  );
}

function pushPartRows(
  rows: CutOutputRow[],
  parts: Part[],
  stackQty: number,
  cutLabel: string,
  takeLabel: string,
  keyPrefix: string,
) {
  for (const part of parts) {
    const { width, height } = partSize(part);
    const component = part.component || "—";
    const grainDirection = partGrainDirection(part);
    const last = rows[rows.length - 1];
    if (
      last
      && last.cutLabel === cutLabel
      && last.takeLabel === takeLabel
      && Math.abs(last.width - width) < 0.05
      && Math.abs(last.height - height) < 0.05
      && last.component === component
      && last.grainDirection === grainDirection
    ) {
      last.qty += stackQty;
      continue;
    }
    rows.push({
      key: `${keyPrefix}-${rows.length}`,
      cutLabel,
      takeLabel,
      width,
      height,
      component,
      grainDirection,
      qty: stackQty,
    });
  }
}

/** Group identical strip layouts into machine takes (max stack 4), Cut-Plan style. */
function appendTakesFromBoards(
  boards: Board[],
  cutLabel: string,
  verticalRip: boolean,
  rows: CutOutputRow[],
  keyPrefix: string,
  cutPlanBoardOrder?: Map<string, number>,
) {
  if (boards.length === 0) return;

  type Layout = { width: number; order: number; boards: Board[]; firstLen: number };
  const layoutMap = new Map<string, Layout>();

  for (const board of boards) {
    const width = round1(getRipWidth(board) || board.strip_width || 0);
    const sig = boardFingerprint(board);
    const key = `${width}|${sig}`;
    let layout = layoutMap.get(key);
    if (!layout) {
      const lengths = (board.parts || []).map((p) => p.cut_length || p.Height || 0);
      layout = {
        width,
        order: layoutMap.size,
        boards: [],
        firstLen: lengths.length ? Math.max(...lengths) : 0,
      };
      layoutMap.set(key, layout);
    }
    layout.boards.push(board);
  }

  const layouts = Array.from(layoutMap.values())
    .sort((a, b) => a.width - b.width || b.firstLen - a.firstLen || a.order - b.order)
    .map((layout, originalOrder) => ({
      layout,
      order: {
        width: layout.width,
        stackQty: Math.min(MACHINE_MAX_STACK, layout.boards.length),
        originalOrder,
      },
    }))
    .sort((a, b) => {
      const planOrderA = Math.min(
        ...a.layout.boards.map((board) => cutPlanBoardOrder?.get(board.board_id) ?? Infinity),
      );
      const planOrderB = Math.min(
        ...b.layout.boards.map((board) => cutPlanBoardOrder?.get(board.board_id) ?? Infinity),
      );
      if (Number.isFinite(planOrderA) || Number.isFinite(planOrderB)) {
        if (!Number.isFinite(planOrderA)) return 1;
        if (!Number.isFinite(planOrderB)) return -1;
        return planOrderA - planOrderB;
      }
      return compareT1StackOrder(a.order, b.order);
    })
    .map(({ layout }) => layout);

  for (const layout of layouts) {
    const takeLabel = `W-${layout.width.toFixed(1)}`;
    for (let i = 0; i < layout.boards.length; i += MACHINE_MAX_STACK) {
      const chunk = layout.boards.slice(i, i + MACHINE_MAX_STACK);
      const sample = chunk[0];
      const stackQty = chunk.length;
      const parts = orderPartsForTake(sample.parts || [], verticalRip);
      pushPartRows(rows, parts, stackQty, cutLabel, takeLabel, `${keyPrefix}-${layout.order}-${i}`);
    }
  }
}

function sheetStack(sheet: { t0_sheet_stack?: unknown }, boards: Board[]): number {
  const fromSheet = Number(sheet.t0_sheet_stack) || 0;
  const fromBoards = Math.max(0, ...boards.map((b) => b.stack_layers || b.stack_size || 1));
  return Math.max(1, fromSheet, fromBoards);
}

function resolveSheets(boards: Board[], cutResult?: CutResult | null) {
  const fromPlan = (cutResult?.t0_plan?.t0_sheets || []).filter((s) => !!s.sheet_id);
  if (fromPlan.length > 0) return fromPlan;

  const ids = Array.from(new Set(boards.map((b) => b.t0_sheet_id).filter(Boolean) as string[]));
  return ids.map((sheet_id) => ({ sheet_id }));
}

function appendRecovery(
  recoveryBoards: RecoveryCuttingBoard[],
  rows: CutOutputRow[],
  cutLabel: string,
) {
  const grouped = new Map<string, RecoveryCuttingBoard[]>();
  for (const board of recoveryBoards) {
    if (board.status !== "used" || !board.lanes?.length) continue;
    const key = board.stack_group_id || board.id;
    const list = grouped.get(key) || [];
    list.push(board);
    grouped.set(key, list);
  }

  let groupIdx = 0;
  for (const [, group] of grouped) {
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

    let remaining = totalStack;
    let passIdx = 0;
    while (remaining > 0) {
      const stackQty = Math.min(MACHINE_MAX_STACK, remaining);
      for (const lane of sample.lanes) {
        const takeLabel = `W-${round1(lane.width).toFixed(1)}`;
        const parts = orderPartsRecovery(lane.parts || []);
        pushPartRows(
          rows,
          parts,
          stackQty,
          cutLabel,
          takeLabel,
          `rcv-${groupIdx}-p${passIdx}-w${lane.width}`,
        );
      }
      remaining -= stackQty;
      passIdx += 1;
    }
    groupIdx += 1;
  }
}

export interface CutOutputLabels {
  cut: string; // e.g. "Cut" → "Cut 1"
  t1: string;
  recovery: string;
}

const DEFAULT_LABELS: CutOutputLabels = {
  cut: "Cut",
  t1: "T1",
  recovery: "RCV",
};

/**
 * Finished T2 boards in machine output order:
 * Cut Plan Cut sequence → each take → T2 cuts inside that take.
 */
export function buildCutOutputOrder(
  boards: Board[],
  cutResult?: CutResult | null,
  labels: CutOutputLabels = DEFAULT_LABELS,
): CutOutputRow[] {
  const rows: CutOutputRow[] = [];
  const verticalRip = isVerticalRip(cutResult);
  const sheets = resolveSheets(boards, cutResult);
  const cutPlanLayoutOrder = getCutPlanLayoutOrder(boards, cutResult);
  const cutPlanSheetOrder = new Map(
    cutPlanLayoutOrder.t0SheetIds.map((sheetId, index) => [sheetId, index]),
  );
  const cutPlanT0BoardOrder = new Map(
    cutPlanLayoutOrder.t0BoardIds.map((boardId, index) => [boardId, index]),
  );
  const cutPlanT1BoardOrder = new Map(
    cutPlanLayoutOrder.t1BoardIds.map((boardId, index) => [boardId, index]),
  );

  const withMeta = sheets.map((sheet) => {
    const sheetBoards = boards
      .filter((b) => b.t0_sheet_id === sheet.sheet_id)
      .sort((a, b) => (a.t0_strip_position || 0) - (b.t0_strip_position || 0));
    return {
      sheet,
      boards: sheetBoards,
      stretcher: !!(sheet as { stretcher_board?: boolean }).stretcher_board,
      stack: sheetStack(sheet as { t0_sheet_stack?: unknown }, sheetBoards),
      key: sheet.sheet_id || "",
    };
  });

  const sortSheets = (list: typeof withMeta) =>
    [...list].sort((a, b) => {
      // Cut labels must refer to the same T0 sheet in both views. This is the
      // exact order produced by Cut Plan, including its stackable T1→T2 work.
      const cutPlanOrderA = cutPlanSheetOrder.get(a.key);
      const cutPlanOrderB = cutPlanSheetOrder.get(b.key);
      if (cutPlanOrderA != null || cutPlanOrderB != null) {
        if (cutPlanOrderA == null) return 1;
        if (cutPlanOrderB == null) return -1;
        return cutPlanOrderA - cutPlanOrderB;
      }
      // Fallback for legacy/incomplete plan data which has no Cut Plan block.
      if (a.stack !== b.stack) return b.stack - a.stack;
      return a.key.localeCompare(b.key);
    });

  const normalSheets = sortSheets(withMeta.filter((s) => !s.stretcher && s.boards.length > 0));
  const stretcherSheets = sortSheets(withMeta.filter((s) => s.stretcher && s.boards.length > 0));

  let cutNo = 0;
  for (const entry of normalSheets) {
    cutNo += 1;
    appendTakesFromBoards(
      entry.boards,
      `${labels.cut} ${cutNo}`,
      verticalRip,
      rows,
      `t0-${entry.key}`,
      cutPlanT0BoardOrder,
    );
  }

  const stockBoards = boards.filter(
    (b) => String(b.source || "").toLowerCase() !== "recovery" && !isT0Board(b),
  );
  appendTakesFromBoards(
    stockBoards,
    labels.t1,
    verticalRip,
    rows,
    "stock",
    cutPlanT1BoardOrder,
  );

  appendRecovery(cutResult?.recovery_cutting_boards || [], rows, labels.recovery);

  for (const entry of stretcherSheets) {
    cutNo += 1;
    appendTakesFromBoards(
      entry.boards,
      `${labels.cut} ${cutNo}`,
      verticalRip,
      rows,
      `str-${entry.key}`,
      cutPlanT0BoardOrder,
    );
  }

  return rows;
}
