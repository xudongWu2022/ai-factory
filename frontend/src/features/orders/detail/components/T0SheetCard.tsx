"use client";
import React, { useMemo } from "react";
import { useLanguage } from "@/lib/i18n";
import type { Board, PatternNumbering, RipStackInfo, T0RipStackStage } from "./types";
import { T0_STRIP_COLORS, WASTE_PATTERN, WASTE_PATTERN_PRINT } from "./constants";
import { clamp, getRipWidth, safeNum } from "./utils";

const CUT_PLAN_PART_ABBREVIATIONS: Record<string, string> = {
  "side panel": "SDP",
  "top panel": "TOP",
  "bottom panel": "BTM",
  "back panel": "BCK",
  "stretcher": "/",
  "adjustable shelf": "ADS",
  "fixed shelf": "FXS",
  "standalone board": "B",
};

function compactCutPlanPartLabel(label: string): string {
  const normalized = label.trim().toLowerCase();
  return CUT_PLAN_PART_ABBREVIATIONS[normalized] ?? label;
}

function displayPartLabel(label: string, compact: boolean): string {
  const normalized = label.trim().toLowerCase();
  if (normalized === "standalone board") return "B";
  return compact ? compactCutPlanPartLabel(label) : label;
}

export function T0SheetCard({ strips, onBoardClick, recoveredStrips = [], patternNumbering, stackLookup, ripStackLookup, hideLegend = false, hideDirectionArrow = false, hidePatternLabels = false, rotatePartLabels = false, textCutPlan = false, prioritizeStacked = false, bare = false, t0SheetStack = 1, layoutOrientation = "portrait_width_axis", ripStackSize = 1, sharedRipWidths = [], ripStackStages = [], fillStatus }: {
  sheetId: string;
  strips: { board: Board; index: number }[];
  onBoardClick: (b: Board) => void;
  recoveredStrips?: { width: number; board_type: string; label?: string }[];
  patternNumbering: PatternNumbering;
  stackLookup?: Record<number, { groupSize: number; stackOf: number; isLeader: boolean }>;
  ripStackLookup?: Record<number, RipStackInfo>;
  hideLegend?: boolean;
  hideDirectionArrow?: boolean;
  hidePatternLabels?: boolean;
  rotatePartLabels?: boolean;
  textCutPlan?: boolean;
  prioritizeStacked?: boolean;
  bare?: boolean;
  /** Number of physical T0 raw sheets stacked together (叠切). */
  t0SheetStack?: number;
  /** Portrait is the normal T0 width-first plan; vertical rip uses long-axis lanes. */
  layoutOrientation?: "portrait_width_axis" | "landscape_long_axis";
  /** Common raw-sheet rip only (共同叠切); sheets separate afterward. */
  ripStackSize?: number;
  sharedRipWidths?: number[];
  ripStackStages?: T0RipStackStage[];
  fillStatus?: string;
}) {
  const { t } = useLanguage();
  const T0_FULL_WIDTH = 1219.2;
  const T0_BOARD_HEIGHT = 2438.4;
  const cappedT0SheetStack = Math.max(1, Math.min(4, t0SheetStack || 1));
  // The sheet is always drawn on the physical portrait canvas (1219.2 × 2438.4),
  // the same board every other strategy is drawn on. Vertical Rip only changes
  // which axis the rip runs along: its lanes are horizontal bands stacked down
  // the long axis, with parts advancing across the short axis inside each band.
  const isHorizontalRip = layoutOrientation === "landscape_long_axis";
  const horizontalAxisMm = T0_FULL_WIDTH;
  const verticalAxisMm = T0_BOARD_HEIGHT;
  const sheetAspect = "1219.2/2438.4";
  // Axis the rip lanes are positioned along, and the axis parts advance along
  // inside a lane. Vertical Rip swaps the two.
  const laneAxisMm = isHorizontalRip ? verticalAxisMm : horizontalAxisMm;
  const partAxisMm = isHorizontalRip ? horizontalAxisMm : verticalAxisMm;
  // Painted once on the sheet; every waste area below is transparent so the
  // hatch stays one continuous pattern across the whole sheet.
  const wastePattern = textCutPlan ? WASTE_PATTERN_PRINT : WASTE_PATTERN;
  const monochromeStripColors = [
    { bg: "#ffffff", border: "#6b7280", text: "#374151" },
    { bg: "#ffffff", border: "#6b7280", text: "#374151" },
  ];
  const displayStrips = useMemo(
    () => {
      const filtered = strips.filter(({ board }) => !board.t0_source_strip_secondary);
      if (!prioritizeStacked) return filtered;
      // Stacked (叠切) sheets contribute multiple boards that share the same
      // physical slot (identical t0_strip_position). The cumulative layout below
      // assumes one board per slot, so collapse duplicates to a single
      // representative — otherwise the extra copies get laid out side-by-side and
      // overflow past the sheet edge. The ×N stack badge conveys the count.
      const bySlot = new Map<string, { board: Board; index: number }>();
      for (const item of filtered) {
        const slot = safeNum(item.board.t0_strip_position).toFixed(1);
        if (!bySlot.has(slot)) bySlot.set(slot, item);
      }
      return [...bySlot.values()].sort((a, b) => {
        const stackA = safeNum(a.board.stack_size) || 1;
        const stackB = safeNum(b.board.stack_size) || 1;
        return stackB - stackA || safeNum(a.board.t0_strip_position) - safeNum(b.board.t0_strip_position);
      });
    },
    [prioritizeStacked, strips]
  );
  const hasGrain = displayStrips.some(({ board }) => board.has_grain || board.parts.some((part) => part.grain_locked));

  const placedEdge = useMemo(() => {
    return displayStrips.reduce((max, { board }) => {
      const x = safeNum(board.t0_strip_position);
      const w = safeNum(board.t0_source_strip_width) || safeNum(board.strip_width);
      return Math.max(max, x + w);
    }, 0);
  }, [displayStrips]);

  const recoveredLayout = useMemo(() => {
    return recoveredStrips.reduce<Array<{ width: number; board_type: string; label?: string; left: number }>>((acc, rs) => {
      const previous = acc[acc.length - 1];
      const left = previous ? previous.left + safeNum(previous.width) + 5 : placedEdge;
      acc.push({ ...rs, left });
      return acc;
    }, []);
  }, [placedEdge, recoveredStrips]);

  return (
    <div className={bare ? "t0-sheet-card space-y-4" : "rounded-xl border border-slate-200 bg-white p-4 space-y-4 shadow-sm"}>


      <div className="flex justify-center pt-1">
        <div className="w-full max-w-[340px]">
          <div className="flex flex-wrap items-center justify-center gap-2 mb-2">
            {!textCutPlan && <div className="h-px bg-slate-200 flex-1" />}
            <span className={`text-[10px] font-mono ${textCutPlan ? "text-gray-700" : "text-slate-500"}`}>{horizontalAxisMm} mm</span>
            {cappedT0SheetStack > 1 && !textCutPlan && (
              <span className={`px-2 py-0.5 rounded-full text-[9px] font-bold ${textCutPlan ? "bg-white text-black border border-black" : "bg-red-50 text-red-600 border border-red-200"}`}>
                ×{cappedT0SheetStack} T0 Stacked
              </span>
            )}
            {(ripStackStages.length > 0 || ripStackSize > 1) && !textCutPlan && (
              <span className="rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-[9px] font-bold text-amber-700">
                {t("orderDetail.sharedRipBadge")} {ripStackStages.length > 0
                  ? ripStackStages.map((stage) => (
                    `×${Math.min(4, stage.stack_size)} · ${stage.shared_rip_widths.map((width) => `${width}mm`).join("+")}`
                  )).join(" → ")
                  : `×${Math.min(4, ripStackSize)}${sharedRipWidths.length > 0 ? ` · ${sharedRipWidths.map((width) => `${width}mm`).join("+")}` : ""}`}
              </span>
            )}
            {!textCutPlan && <div className="h-px bg-slate-200 flex-1" />}
          </div>

          <div className="flex items-center gap-2">
            <div
              className={`relative w-full min-h-[360px] max-h-[520px] rounded-sm border-2 overflow-visible ${textCutPlan ? "border-gray-500 bg-white" : "border-slate-300 bg-slate-50"}`}
              style={{
                backgroundImage: hasGrain
                  ? `repeating-linear-gradient(90deg, rgba(146, 96, 51, 0.20) 0, rgba(146, 96, 51, 0.20) 1px, transparent 1px, transparent 13px), ${wastePattern}`
                  : wastePattern,
                aspectRatio: sheetAspect,
              }}
            >
              {hasGrain && !textCutPlan && (
                <div className="absolute right-[-64px] top-1/2 z-20 flex -translate-y-1/2 flex-col items-center gap-1 text-[9px] font-bold text-amber-800 pointer-events-none">
                  <span>8ft grain</span>
                  <svg width="18" height="96" viewBox="0 0 18 96" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M9 90V6M3 13l6-7 6 7M3 83l6 7 6-7" />
                  </svg>
                  <span>2438.4</span>
                </div>
              )}
              {!hideDirectionArrow && <div className="absolute left-[-26px] top-1/2 -translate-y-1/2 z-10 pointer-events-none">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#2563eb" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M19 12H5M12 19l-7-7 7-7" />
                </svg>
              </div>}
              {displayStrips.map(({ board, index: idx }, stripIdx) => {
                const stripColor = textCutPlan
                  ? monochromeStripColors[stripIdx % monochromeStripColors.length]
                  : T0_STRIP_COLORS[stripIdx % T0_STRIP_COLORS.length];
                const stripW = safeNum(board.t0_source_strip_width) || safeNum(board.strip_width);
                const ripW = stripW || getRipWidth(board);
                // Keep the engine's physical slot. Sorting is only a display preference;
                // recomputing this coordinate would make a Vertical Rip layout look like
                // a different cutting strategy.
                const stripX = safeNum(board.t0_strip_position);
                const stripPosPct = clamp((stripX / laneAxisMm) * 100, 0, 100);
                const stripWidthPct = clamp((ripW / laneAxisMm) * 100, 0, 100);
                let y = safeNum(board.trim_loss);

                return (
                  <button
                    type="button"
                    key={`${board.board_id}-${idx}`}
                    data-pattern-no={patternNumbering.byIndex[idx] ?? undefined}
                    onClick={() => onBoardClick(board)}
                    className="absolute text-left overflow-hidden focus:outline-none focus:ring-2 focus:ring-apple-blue/40"
                    title={`${board.board_id} · ${ripW}mm`}
                    style={{
                      ...(isHorizontalRip ? {
                        top: `${stripPosPct}%`,
                        height: `${stripWidthPct}%`,
                        left: 0,
                        width: "100%",
                        borderTop: `1px solid ${stripColor.border}`,
                        borderBottom: `1px solid ${stripColor.border}`,
                      } : {
                        left: `${stripPosPct}%`,
                        width: `${stripWidthPct}%`,
                        top: 0,
                        height: "100%",
                        borderLeft: `1px solid ${stripColor.border}`,
                        borderRight: `1px solid ${stripColor.border}`,
                      }),
                    }}
                  >
                    {board.parts.map((part, partIdx) => {
                      const partLen = safeNum(part.cut_length) || safeNum(part.Height);
                      const partWidth = safeNum(part.cut_width) || safeNum(part.Width);
                      const crossCutLength = isHorizontalRip ? partWidth : partLen;
                      const laneFillLength = isHorizontalRip ? partLen : partWidth;
                      const posPct = clamp((y / partAxisMm) * 100, 0, 100);
                      const lengthPct = clamp(((crossCutLength + safeNum(board.saw_kerf)) / partAxisMm) * 100, 0, 100);
                      const fillPct = ripW > 0 ? clamp((laneFillLength / ripW) * 100, 0, 100) : 100;
                      y += crossCutLength + safeNum(board.saw_kerf);
                      const showLabel = stripWidthPct > 8 && lengthPct > 4;
                      return (
                        <React.Fragment key={`${part.part_id}-${partIdx}`}>
                          <div
                            className="absolute overflow-hidden flex items-center justify-center"
                            style={{
                              ...(isHorizontalRip ? {
                                left: `${posPct}%`,
                                width: `${lengthPct}%`,
                                top: 0,
                                height: `${fillPct}%`,
                                borderLeft: `1px solid ${stripColor.border}`,
                                borderBottom: `1px solid ${stripColor.border}`,
                              } : {
                                top: `${posPct}%`,
                                height: `${lengthPct}%`,
                                left: 0,
                                width: `${fillPct}%`,
                                borderTop: `1px solid ${stripColor.border}`,
                                borderRight: `1px solid ${stripColor.border}`,
                              }),
                              backgroundColor: stripColor.bg,
                              backgroundImage: part.grain_locked
                                ? "repeating-linear-gradient(90deg, rgba(120,78,40,.22) 0, rgba(120,78,40,.22) 1px, transparent 1px, transparent 11px)"
                                : undefined,
                            }}
                          >
                            {showLabel && (
                              <span 
                                className="text-[9px] font-bold truncate px-1" 
                                  style={{
                                    color: stripColor.text,
                                    // Turn the label sideways only when the cell is too
                                    // narrow across the sheet to read it flat.
                                    writingMode: rotatePartLabels
                                      ? "horizontal-tb"
                                      : ((isHorizontalRip ? lengthPct : stripWidthPct) < 12 ? "vertical-rl" : "horizontal-tb"),
                                    transform: rotatePartLabels ? "rotate(90deg)" : undefined,
                                  }}
                              >
                                {displayPartLabel(part.component || part.part_id, textCutPlan)}{part.grain_locked ? ` · ${part.grain_direction}` : ""}
                              </span>
                            )}
                          </div>
                          {fillPct < 99 && (
                            <div
                              className="absolute"
                              style={{
                                ...(isHorizontalRip ? {
                                  left: `${posPct}%`,
                                  width: `${lengthPct}%`,
                                  bottom: 0,
                                  height: `${100 - fillPct}%`,
                                  borderLeft: `1px solid ${stripColor.border}55`,
                                } : {
                                  top: `${posPct}%`,
                                  height: `${lengthPct}%`,
                                  right: 0,
                                  width: `${100 - fillPct}%`,
                                  borderTop: `1px solid ${stripColor.border}55`,
                                }),
                              }}
                            />
                          )}
                        </React.Fragment>
                      );
                    })}
                    {y < partAxisMm && (
                      <div
                        className="absolute"
                        style={{
                          ...(isHorizontalRip ? {
                            left: `${clamp((y / partAxisMm) * 100, 0, 100)}%`,
                            right: 0,
                            top: 0,
                            bottom: 0,
                            borderLeft: `1px solid ${stripColor.border}`,
                          } : {
                            top: `${clamp((y / partAxisMm) * 100, 0, 100)}%`,
                            bottom: 0,
                            left: 0,
                            right: 0,
                            borderTop: `1px solid ${stripColor.border}`,
                          }),
                        }}
                      />
                    )}
                    {!hidePatternLabels && <div className="absolute left-1 top-1 rounded bg-white/80 px-1 py-0.5 text-[9px] font-bold shadow-sm" style={{ color: stripColor.text }}>
                      {patternNumbering.byIndex[idx] ? `P${patternNumbering.byIndex[idx]}` : `${ripW}mm`}
                    </div>}
                    {((ripStackLookup?.[idx]?.stackOf || stackLookup?.[idx]?.stackOf || 1) > 1) && (
                      <div 
                        className={`absolute shadow-sm font-bold flex items-center justify-center whitespace-nowrap z-20 ${textCutPlan ? "border border-gray-500 bg-white text-gray-700" : "border border-red-200 bg-red-50 text-red-600"}`}
                        style={
                          // A horizontal-rip band always spans the full sheet width,
                          // so the badge stays a normal pill there.
                          !isHorizontalRip && stripWidthPct < 12
                            ? {
                                top: "4px",
                                left: "50%",
                                transform: "translateX(-50%)",
                                writingMode: "vertical-rl",
                                padding: "4px 2px",
                                borderRadius: "4px",
                                fontSize: "8px",
                              }
                            : {
                                top: "4px",
                                right: "4px",
                                padding: "2px 6px",
                                borderRadius: "9999px",
                                fontSize: "8px",
                              }
                        }
                      >
                        ×{Math.min(4, ripStackLookup?.[idx]?.stackOf || stackLookup?.[idx]?.stackOf || 1)} Stack
                      </div>
                    )}
                  </button>
                );
              })}

              {recoveredLayout.map((rs, rIdx) => {
                const leftPct = clamp((rs.left / laneAxisMm) * 100, 0, 100);
                const widthPct = clamp((safeNum(rs.width) / laneAxisMm) * 100, 0, 100);
                return (
                  <div
                    key={`recovered-${rIdx}`}
                    className={`absolute ${isHorizontalRip ? 'left-0 w-full' : 'top-0 h-full'} flex items-center justify-center ${textCutPlan ? `bg-white ${isHorizontalRip ? 'border-y' : 'border-x'} border-gray-500` : `bg-[#a1f2c6] ${isHorizontalRip ? 'border-y' : 'border-x'} border-emerald-500`}`}
                    title={`${rs.board_type} · ${rs.width}mm`}
                    style={isHorizontalRip ? { top: `${leftPct}%`, height: `${widthPct}%` } : { left: `${leftPct}%`, width: `${widthPct}%` }}
                  >
                    <div
                      className={`${isHorizontalRip ? '' : '-rotate-90'} whitespace-nowrap text-[10px] font-bold ${textCutPlan ? "text-gray-700" : "text-emerald-700"}`}
                      title={`${rs.width}mm recovered`}
                    >
                      R
                    </div>
                  </div>
                );
              })}
            </div>
            <div className={`flex items-center gap-1 text-[10px] font-mono whitespace-nowrap ${textCutPlan ? "text-gray-700 rotate-90" : "text-slate-500 -rotate-90"} w-6`}>
              {!textCutPlan && <span>{verticalAxisMm} mm</span>}
              {textCutPlan && cappedT0SheetStack > 1 && (
                <span className="rounded-full bg-red-50 px-2 py-0.5 text-[12px] font-bold text-red-600 border-2 border-red-500">×{cappedT0SheetStack}</span>
              )}
            </div>
          </div>

          {!hideLegend && <div className="mt-3 flex flex-wrap gap-2 text-[10px]">
            {displayStrips.map(({ board, index: idx }, stripIdx) => {
              const stripColor = T0_STRIP_COLORS[stripIdx % T0_STRIP_COLORS.length];
              const legendW = safeNum(board.t0_source_strip_width) || getRipWidth(board) || safeNum(board.strip_width);
              return (
                <span key={`${board.board_id}-legend-${idx}`} className="inline-flex items-center gap-1 rounded bg-black/[0.03] px-1.5 py-0.5">
                  <span className="h-2 w-2 rounded-sm" style={{ backgroundColor: stripColor.bg, border: `1px solid ${stripColor.border}` }} />
                  P{patternNumbering.byIndex[idx] ?? stripIdx + 1} · {legendW}mm
                </span>
              );
            })}
            {recoveredStrips.length > 0 && (
              <span className="inline-flex items-center gap-1 rounded bg-apple-green/10 px-1.5 py-0.5 text-apple-green">
                <span className="h-2 w-2 rounded-sm bg-apple-green/50 border border-apple-green" />
                {t("orderDetail.modalThRecovered")} · {recoveredStrips.map((r) => `${r.width}mm`).join(", ")}
              </span>
            )}
            {fillStatus === "all_demand_placed" && placedEdge < laneAxisMm - 0.5 && (
              <span className="inline-flex items-center gap-1 rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-600">
                {t("orderDetail.allDemandPlaced")}
              </span>
            )}
            <span className="inline-flex items-center gap-1 rounded bg-black/[0.03] px-1.5 py-0.5 text-slate-500">
              <span className="h-2 w-3 rounded-sm border border-slate-300" style={{ backgroundImage: wastePattern }} />
              Waste
            </span>
          </div>}

        </div>
      </div>
    </div>
  );
}
