import type { Board } from "./types";

/** 安全数字 — returns a finite non-negative number or fallback. */
export function safeNum(v: unknown, fallback = 0): number {
  const n = typeof v === "number" ? v : parseFloat(String(v));
  return Number.isFinite(n) && n >= 0 ? n : fallback;
}

/** Clamp a number into [lo, hi], coercing NaN/Infinity to lo. */
export function clamp(n: number, lo = 0, hi = 100): number {
  if (!Number.isFinite(n)) return lo;
  return Math.min(hi, Math.max(lo, n));
}

/**
 * Effective rip width for a strip — the saw's actual rip setting after
 * accounting for edge-banding allowance. Falls back to strip_width if the
 * board doesn't carry rip_width or per-part cut_width data.
 */
export function getRipWidth(board: Board): number {
  const explicit = safeNum(board.rip_width);
  if (explicit > 0) return explicit;
  if (Array.isArray(board.parts) && board.parts.length > 0) {
    const widths = board.parts
      .map((p) => safeNum(p.cut_width) || safeNum(p.Width))
      .filter((w) => w > 0);
    if (widths.length > 0) return Math.max(...widths);
  }
  return safeNum(board.strip_width);
}

/** Parse "1219.2×2438.4" / "1219x2438" from board.board or board.board_size. */
export function parseBoardDims(board: { board?: string; board_size?: string }):
  { width: number; height: number; ok: boolean } {
  const sources = [board.board, board.board_size].filter(Boolean) as string[];
  for (const src of sources) {
    const m = src.match(/(\d+(?:\.\d+)?)\s*[×x*]\s*(\d+(?:\.\d+)?)/i);
    if (m) {
      const w = safeNum(m[1]);
      let h = safeNum(m[2]);
      if (h === 2438) h = 2438.4;
      if (w > 0 && h > 0) return { width: w, height: h, ok: true };
    }
  }
  return { width: 0, height: 0, ok: false };
}

function roundCutMm(raw: number): number {
  return Math.round(raw * 1000) / 1000;
}

/* ── Cut-length multiset (order-independent) for stack-cut matching ── */
export function cutLengthMultisetSignature(board: Board): string {
  const counts = new Map<number, number>();
  for (const p of board.parts) {
    const raw = p.cut_length ?? p.Height;
    const len = roundCutMm(raw);
    counts.set(len, (counts.get(len) || 0) + 1);
  }
  const sorted = [...counts.keys()].sort((a, b) => a - b);
  return sorted.map((k) => `${k}×${counts.get(k)!}`).join("|");
}

/** Ordered cut sequence — stack cuts must share saw order, not just sizes. */
export function orderedCutSignature(
  board: Board,
  axis: "length" | "width",
): string {
  return (board.parts || [])
    .map((part) => {
      const raw = axis === "length"
        ? (part.cut_length ?? part.Height)
        : (part.cut_width ?? part.Width);
      return String(roundCutMm(safeNum(raw)));
    })
    .join("+");
}

/** Ordered per-part grain identity used to keep LG and SG output distinct. */
export function orderedGrainSignature(board: Board): string {
  return (board.parts || [])
    .map((part) => {
      const direction = String(part.grain_direction || "NONE").trim().toUpperCase();
      return direction === "LG" || direction === "SG" ? direction : "NONE";
    })
    .join("+");
}

/**
 * Stack cutting identity. Length alone is not enough: Vertical Rip lanes share
 * the same cut_length (lane width) and only differ by cross-cut widths. Include
 * both ordered axes so mismatched strips are not false-merged into Stack N.
 */
export function boardFingerprint(board: Board): string {
  // Thickness leads the fingerprint: identical cut patterns at 18mm and 15mm
  // are NOT the same board and must never merge into one ×N stack instruction.
  const t = `T:${board.thickness ?? 18}`;
  // Equal dimensions can still represent different finished grain directions.
  // Keep their exact per-part sequence in both Cut Plan and Cut Order grouping.
  const g = `G:${orderedGrainSignature(board)}`;
  if (board.stack_pattern_key) {
    return `${t}|${g}|${board.board_size}|P:${board.stack_pattern_key}`;
  }
  return `${t}|${g}|${board.board_size}|L:${orderedCutSignature(board, "length")}|W:${orderedCutSignature(board, "width")}`;
}

/** Nominal stock width from SKU label (e.g. T0-1219x2438 → 1219). Not from board_size (often strip width). */
export function nominalStockWidthFromLabel(label: string): number | null {
  if (!label) return null;
  const m = label.match(/T\d+\s*-\s*([\d.]+)\s*[x×*]\s*([\d.]+)/i);
  if (m) return parseFloat(m[1]);
  return null;
}

export function nominalStockWidthForBoard(board: Board): number | null {
  for (const s of [board.board, board.board_type, board.board_id]) {
    const w = nominalStockWidthFromLabel(s || "");
    if (w != null && !Number.isNaN(w)) return w;
  }
  return null;
}

export function formatWasteDimensions(board: Board): string {
  // board.waste from the backend is actually waste AREA in mm^2
  const wasteArea = safeNum(board.waste);
  const stripW = safeNum(board.strip_width);
  if (wasteArea <= 0) return "0";
  if (stripW > 0) {
    const wasteLength = wasteArea / stripW;
    return `${wasteLength.toFixed(1)}×${stripW.toFixed(1)}`;
  }
  // Fallback: show just the area if no strip width
  return `${wasteArea.toFixed(0)}`;
}
