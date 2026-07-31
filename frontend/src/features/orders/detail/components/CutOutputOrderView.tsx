"use client";
import React, { useMemo, useRef } from "react";
import { Download, Printer } from "lucide-react";
import { useLanguage } from "@/lib/i18n";
import type { Board, CutResult } from "./types";
import { buildCutOutputOrder, type CutOutputRow } from "./cutOutputOrder";

interface CutOutputOrderViewProps {
  boards: Board[];
  orderLabel: string;
  cutResult?: CutResult | null;
}

interface CutGroup {
  cutLabel: string;
  rows: CutOutputRow[];
  startIndex: number;
}

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function cutOrderDocument(title: string, bodyHtml: string): string {
  return `<!DOCTYPE html>
<html xmlns:o="urn:schemas-microsoft-com:office:office"
      xmlns:w="urn:schemas-microsoft-com:office:word"
      xmlns="http://www.w3.org/TR/REC-html40">
<head>
<meta charset="utf-8" />
<meta http-equiv="Content-Type" content="text/html; charset=utf-8" />
<title>${escapeHtml(title)}</title>
<style>
  @page { size: A4 portrait; margin: 12mm; }
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body {
    font-family: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans SC",
      -apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif;
    font-size: 13px;
    color: #1d1d1f;
  }
  .print-header {
    text-align: center;
    padding-bottom: 12px;
    border-bottom: 2px solid #1d1d1f;
    margin-bottom: 14px;
  }
  .print-header h1 { font-size: 20px; font-weight: 700; margin-bottom: 4px; }
  .print-header p { font-size: 12px; color: #6e6e73; }
  .cut-block { margin-bottom: 14px; break-inside: avoid; page-break-inside: avoid; }
  .cut-block h2 {
    font-size: 14px;
    font-weight: 700;
    padding: 6px 8px;
    background: #f5f5f7;
    border: 1px solid #d2d2d7;
    border-bottom: none;
  }
  table { width: 100%; border-collapse: collapse; }
  th, td {
    border: 1px solid #d1d5db;
    padding: 6px 8px;
    vertical-align: middle;
  }
  th {
    background: #f5f5f7;
    font-size: 11px;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    font-weight: 600;
    color: #6e6e73;
    text-align: left;
  }
  th.right, td.right { text-align: right; }
  th.center, td.center { text-align: center; }
  td { font-size: 13px; }
  td.mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  .total-row td { font-weight: 700; background: #f5f5f7; }
  .footer {
    margin-top: 14px;
    text-align: center;
    font-size: 11px;
    color: #6e6e73;
    border-top: 1px solid #e5e5ea;
    padding-top: 10px;
  }
</style>
</head>
<body>
${bodyHtml}
</body>
</html>`;
}

function safeDownloadName(value: string): string {
  return value.trim().replace(/[\\/:*?"<>|]+/g, "-") || "order";
}

function groupByCut(rows: CutOutputRow[]): CutGroup[] {
  const groups: CutGroup[] = [];
  for (const [index, row] of rows.entries()) {
    const last = groups[groups.length - 1];
    if (last && last.cutLabel === row.cutLabel) {
      last.rows.push(row);
    } else {
      groups.push({ cutLabel: row.cutLabel, rows: [row], startIndex: index });
    }
  }
  return groups;
}

export function CutOutputOrderView({ boards, orderLabel, cutResult }: CutOutputOrderViewProps) {
  const { t } = useLanguage();
  const printRef = useRef<HTMLDivElement>(null);

  const { rows, totalQty, cutGroups, showGrain } = useMemo(() => {
    const rows = buildCutOutputOrder(boards, cutResult, {
      cut: t("cutOutputOrder.colCut"),
      t1: t("cutOutputOrder.labelT1"),
      recovery: t("cutOutputOrder.labelRecovery"),
    });
    const totalQty = rows.reduce((sum, r) => sum + r.qty, 0);
    const showGrain = rows.some((row) => row.grainDirection !== "NONE");
    return { rows, totalQty, cutGroups: groupByCut(rows), showGrain };
  }, [boards, cutResult, t]);

  const handlePrint = () => {
    if (!printRef.current) return;
    const win = window.open("", "_blank", "width=900,height=800");
    if (!win) {
      alert("Popup blocked — please allow popups for printing.");
      return;
    }
    const title = `${t("cutOutputOrder.printTitle")} — ${orderLabel}`;
    win.document.write(cutOrderDocument(title, printRef.current.innerHTML));
    win.document.close();
    setTimeout(() => { win.print(); win.close(); }, 400);
  };

  const handleDownload = () => {
    if (!printRef.current) return;
    const title = `${t("cutOutputOrder.printTitle")} — ${orderLabel}`;
    const documentHtml = cutOrderDocument(title, printRef.current.innerHTML);
    const blob = new Blob(["\ufeff", documentHtml], {
      type: "application/msword;charset=utf-8",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${safeDownloadName(orderLabel)}-cut-order.doc`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  };

  return (
    <div className="space-y-6">
      <div className="bg-card rounded-2xl shadow-apple border border-border/30 overflow-hidden">
        <div className="px-6 py-4 border-b border-border/40 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <h2 className="text-[17px] font-bold text-foreground">{t("cutOutputOrder.title")}</h2>
            <span className="text-[13px] text-apple-gray font-medium">
              {rows.length} {t("cutOutputOrder.rows")} · {totalQty} {t("boardData.pcsTotal")}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handlePrint}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-foreground text-white text-[13px] font-semibold hover:opacity-90 transition-opacity shadow-sm"
            >
              <Printer size={14} />
              {t("cutOutputOrder.print")}
            </button>
            <button
              onClick={handleDownload}
              className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl border border-border bg-white text-foreground text-[13px] font-semibold hover:bg-black/[0.03] transition-colors shadow-sm"
            >
              <Download size={14} />
              {t("cutOutputOrder.download")}
            </button>
          </div>
        </div>

        <div className="overflow-x-auto">
          {rows.length === 0 ? (
            <div className="flex items-center justify-center h-32 text-apple-gray text-[15px]">
              {t("cutOutputOrder.noData")}
            </div>
          ) : (
            <table className="w-full text-left">
              <thead>
                <tr className="bg-black/[0.02]">
                  <th className="py-3 px-5 text-[11px] font-semibold text-apple-gray uppercase tracking-wide w-8 text-center">#</th>
                  <th className="py-3 px-5 text-[11px] font-semibold text-apple-gray uppercase tracking-wide">{t("cutOutputOrder.colCut")}</th>
                  <th className="py-3 px-5 text-[11px] font-semibold text-apple-gray uppercase tracking-wide">{t("boardData.colSize")}</th>
                  <th className="py-3 px-5 text-[11px] font-semibold text-apple-gray uppercase tracking-wide">{t("boardData.colComponent")}</th>
                  {showGrain && (
                    <th className="py-3 px-5 text-[11px] font-semibold text-apple-gray uppercase tracking-wide text-center">{t("cutOutputOrder.colGrain")}</th>
                  )}
                  <th className="py-3 px-5 text-[11px] font-semibold text-apple-gray uppercase tracking-wide text-right">{t("boardData.colQty")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {rows.map((row, i) => (
                  <tr key={row.key} className="hover:bg-black/[0.02] transition-colors">
                    <td className="py-3 px-5 text-[12px] text-apple-gray text-center">{i + 1}</td>
                    <td className="py-3 px-5 text-[13px] font-medium text-foreground whitespace-nowrap">{row.cutLabel}</td>
                    <td className="py-3 px-5 text-[14px] font-mono font-medium text-foreground">
                      {row.width.toFixed(1)} × {row.height.toFixed(1)}
                    </td>
                    <td className="py-3 px-5 text-[13px] text-apple-gray">{row.component}</td>
                    {showGrain && (
                      <td className="py-3 px-5 text-center">
                        {row.grainDirection === "NONE" ? (
                          <span className="text-[13px] text-apple-gray">—</span>
                        ) : (
                          <span className="inline-flex min-w-9 justify-center rounded-md bg-apple-orange/10 px-2 py-1 font-mono text-[12px] font-bold text-apple-orange">
                            {row.grainDirection}
                          </span>
                        )}
                      </td>
                    )}
                    <td className="py-3 px-5 text-[15px] font-bold text-foreground text-right">{row.qty}</td>
                  </tr>
                ))}
                <tr className="bg-black/[0.03]">
                  <td className="py-3 px-5" colSpan={showGrain ? 5 : 4}>
                    <span className="text-[13px] font-bold text-foreground">{t("boardData.total")}</span>
                  </td>
                  <td className="py-3 px-5 text-[15px] font-bold text-foreground text-right">{totalQty}</td>
                </tr>
              </tbody>
            </table>
          )}
        </div>
      </div>

      {/* Print document: grouped by Cut for shop-floor reading */}
      <div className="hidden">
        <div ref={printRef}>
          <div className="print-header">
            <h1>{t("cutOutputOrder.printTitle")}</h1>
            <p>
              {t("boardData.orderNo")}: {orderLabel}
              {" · "}
              {totalQty} {t("boardData.pcsTotal")}
              {" · "}
              {new Date().toLocaleDateString()}
            </p>
          </div>

          {cutGroups.map((group) => (
            <div key={group.cutLabel} className="cut-block">
              <h2>{group.cutLabel}</h2>
              <table>
                <thead>
                  <tr>
                    <th className="center">#</th>
                    <th>{t("boardData.colSize")}</th>
                    <th>{t("boardData.colComponent")}</th>
                    {showGrain && <th className="center">{t("cutOutputOrder.colGrain")}</th>}
                    <th className="right">{t("boardData.colQty")}</th>
                  </tr>
                </thead>
                <tbody>
                  {group.rows.map((row, rowIndex) => (
                    <tr key={row.key}>
                      <td className="center">{group.startIndex + rowIndex + 1}</td>
                      <td className="mono">{row.width.toFixed(1)} × {row.height.toFixed(1)}</td>
                      <td>{row.component}</td>
                      {showGrain && (
                        <td className="center" style={{ fontWeight: 700 }}>
                          {row.grainDirection === "NONE" ? "—" : row.grainDirection}
                        </td>
                      )}
                      <td className="right" style={{ fontWeight: 700 }}>{row.qty}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}

          <table>
            <tbody>
              <tr className="total-row">
                <td>{t("boardData.total")}</td>
                <td className="right">{totalQty}</td>
              </tr>
            </tbody>
          </table>

          <div className="footer">AI Factory — {orderLabel}</div>
        </div>
      </div>
    </div>
  );
}
