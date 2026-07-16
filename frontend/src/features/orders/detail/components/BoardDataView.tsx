"use client";
import React, { useMemo, useRef } from "react";
import { Printer } from "lucide-react";
import { useLanguage } from "@/lib/i18n";
import type { Board, CutResult } from "./types";

interface BoardDataViewProps {
  boards: Board[];
  orderLabel: string;
  cutResult: CutResult | null;
}

interface SizeRow {
  key: string;
  width: number;
  height: number;
  component: string;
  qty: number;
}

export function BoardDataView({ boards, orderLabel, cutResult }: BoardDataViewProps) {
  const { t } = useLanguage();
  const printRef = useRef<HTMLDivElement>(null);

  const { rows, totalQty } = useMemo(() => {
    const map: Record<string, { width: number; height: number; component: string; qty: number }> = {};

    for (const b of boards) {
      for (const p of (b.parts || [])) {
        // Print the actual machine cut size, including edge-band allowances.
        // Height/Width are nominal cabinet dimensions and may be 1mm larger.
        const w = Math.round(((p.cut_width ?? p.Width) || 0) * 10) / 10;
        const h = Math.round(((p.cut_length ?? p.Height) || 0) * 10) / 10;
        const comp = p.component || "—";
        // Group by exact dimensions + component
        const key = `${w}×${h}|${comp}`;
        if (!map[key]) {
          map[key] = { width: w, height: h, component: comp, qty: 0 };
        }
        map[key].qty += 1;
      }
    }

    const rows: SizeRow[] = Object.entries(map)
      .map(([key, data]) => ({ key, ...data }))
      .sort((a, b) => {
        // Sort by width desc, then height desc
        if (Math.abs(a.width - b.width) > 0.05) return b.width - a.width;
        if (Math.abs(a.height - b.height) > 0.05) return b.height - a.height;
        return a.component.localeCompare(b.component);
      });

    const totalQty = rows.reduce((sum, r) => sum + r.qty, 0);
    return { rows, totalQty };
  }, [boards]);

  const handlePrint = () => {
    if (!printRef.current) return;
    const html = printRef.current.innerHTML;
    const win = window.open("", "_blank");
    if (!win) return;
    win.document.write(`<!DOCTYPE html>
<html>
<head>
<title>${t("boardData.printTitle")} — ${orderLabel}</title>
<style>
  @page { size: A4 portrait; margin: 15mm; }
  * { margin: 0; padding: 0; box-sizing: border-box; }
  body { font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; font-size: 13px; color: #1d1d1f; }
  .print-header { text-align: center; padding-bottom: 14px; border-bottom: 2px solid #1d1d1f; margin-bottom: 16px; }
  .print-header h1 { font-size: 18px; font-weight: 700; margin-bottom: 2px; }
  .print-header p { font-size: 12px; color: #6e6e73; }
  table { width: 100%; border-collapse: collapse; }
  th { background: #f5f5f7; font-size: 11px; text-transform: uppercase; letter-spacing: 0.5px; font-weight: 600; color: #6e6e73; padding: 8px 12px; text-align: left; border-bottom: 2px solid #d2d2d7; }
  th.right { text-align: right; }
  td { padding: 7px 12px; border-bottom: 1px solid #e5e5ea; font-size: 13px; }
  td.right { text-align: right; }
  td.mono { font-family: 'SF Mono', 'Menlo', monospace; }
  tr:last-child td { border-bottom: none; }
  .total-row td { font-weight: 700; border-top: 2px solid #1d1d1f; background: #f5f5f7; }
  .footer { margin-top: 16px; text-align: center; font-size: 11px; color: #6e6e73; border-top: 1px solid #e5e5ea; padding-top: 10px; }
</style>
</head>
<body>
${html}
</body>
</html>`);
    win.document.close();
    setTimeout(() => { win.print(); win.close(); }, 400);
  };

  return (
    <div className="space-y-6">
      <div className="bg-card rounded-2xl shadow-apple border border-border/30 overflow-hidden">
        {/* Header */}
        <div className="px-6 py-4 border-b border-border/40 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <h2 className="text-[17px] font-bold text-foreground">{t("boardData.title")}</h2>
            <span className="text-[13px] text-apple-gray font-medium">
              {rows.length} {t("boardData.sizeTypes")} · {totalQty} {t("boardData.pcsTotal")}
            </span>
          </div>
          <button
            onClick={handlePrint}
            className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-foreground text-white text-[13px] font-semibold hover:opacity-90 transition-opacity shadow-sm"
          >
            <Printer size={14} />
            {t("boardData.print")}
          </button>
        </div>

        {/* Table */}
        <div className="overflow-x-auto">
          {rows.length === 0 ? (
            <div className="flex items-center justify-center h-32 text-apple-gray text-[15px]">
              {t("boardData.noData")}
            </div>
          ) : (
            <table className="w-full text-left">
              <thead>
                <tr className="bg-black/[0.02]">
                  <th className="py-3 px-5 text-[11px] font-semibold text-apple-gray uppercase tracking-wide w-8 text-center">#</th>
                  <th className="py-3 px-5 text-[11px] font-semibold text-apple-gray uppercase tracking-wide">{t("boardData.colSize")}</th>
                  <th className="py-3 px-5 text-[11px] font-semibold text-apple-gray uppercase tracking-wide">{t("boardData.colComponent")}</th>
                  <th className="py-3 px-5 text-[11px] font-semibold text-apple-gray uppercase tracking-wide text-right">{t("boardData.colQty")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {rows.map((row, i) => (
                  <tr key={row.key} className="hover:bg-black/[0.02] transition-colors">
                    <td className="py-3 px-5 text-[12px] text-apple-gray text-center">{i + 1}</td>
                    <td className="py-3 px-5 text-[14px] font-mono font-medium text-foreground">
                      {row.width.toFixed(1)} × {row.height.toFixed(1)}
                    </td>
                    <td className="py-3 px-5 text-[13px] text-apple-gray">{row.component}</td>
                    <td className="py-3 px-5 text-[15px] font-bold text-foreground text-right">{row.qty}</td>
                  </tr>
                ))}
                {/* Total row */}
                <tr className="bg-black/[0.03]">
                  <td className="py-3 px-5" colSpan={3}>
                    <span className="text-[13px] font-bold text-foreground">{t("boardData.total")}</span>
                  </td>
                  <td className="py-3 px-5 text-[15px] font-bold text-foreground text-right">{totalQty}</td>
                </tr>
              </tbody>
            </table>
          )}
        </div>
      </div>

      {/* ── Hidden Print Content ── */}
      <div className="hidden">
        <div ref={printRef}>
          <div className="print-header">
            <h1>{t("boardData.printTitle")}</h1>
            <p>{t("boardData.orderNo")}: {orderLabel} &nbsp;|&nbsp; {new Date().toLocaleDateString()}</p>
          </div>
          <table>
            <thead>
              <tr>
                <th>#</th>
                <th>{t("boardData.colSize")}</th>
                <th>{t("boardData.colComponent")}</th>
                <th className="right">{t("boardData.colQty")}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row, i) => (
                <tr key={row.key}>
                  <td>{i + 1}</td>
                  <td className="mono">{row.width.toFixed(1)} × {row.height.toFixed(1)}</td>
                  <td>{row.component}</td>
                  <td className="right" style={{ fontWeight: 700 }}>{row.qty}</td>
                </tr>
              ))}
              <tr className="total-row">
                <td colSpan={3}>{t("boardData.total")}</td>
                <td className="right">{totalQty}</td>
              </tr>
            </tbody>
          </table>
          <div className="footer">
            AI Factory — {orderLabel}
          </div>
        </div>
      </div>
    </div>
  );
}
