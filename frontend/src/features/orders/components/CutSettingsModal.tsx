"use client";

import { useEffect, useState } from "react";
import { AlertTriangle, Columns3, Layers, Package, Scissors, X, Zap } from "lucide-react";
import { useLanguage, type TranslationKey } from "@/lib/i18n";
import {
  CutAlgorithm,
  CutMode,
  CabinetStructure,
  DEFAULT_UPLOAD_SETTINGS,
  normalizeBoardThickness,
  normalizeCabinetStructure,
  normalizeToeKickHeight,
  UploadSettings,
} from "@/lib/order_actions";

// 车间常备板厚。柜体走 18mm，抽屉走 15mm；其他值可以直接在输入框里填。
const COMMON_THICKNESSES = [18, 15];

type AlgorithmOption = {
  value: CutAlgorithm;
  Icon: React.ComponentType<{ size?: number; className?: string }>;
  labelKey: TranslationKey;
};

const ALGORITHMS: AlgorithmOption[] = [
  { value: "vertical_rip_stack", Icon: Columns3, labelKey: "orders.algorithm.verticalRipStack" },
  { value: "efficient", Icon: Zap, labelKey: "orders.algorithm.efficient" },
  { value: "full_sheet_stack", Icon: Layers, labelKey: "orders.algorithm.fullSheetStack" },
  { value: "stack_efficiency", Icon: Layers, labelKey: "orders.algorithm.stackEfficiency" },
];

interface CutSettingsModalProps {
  filename: string;
  submitting: boolean;
  error: string | null;
  initialSettings?: UploadSettings;
  onCancel: () => void;
  onConfirm: (settings: UploadSettings) => void;
}

export default function CutSettingsModal({
  filename,
  submitting,
  error,
  initialSettings,
  onCancel,
  onConfirm,
}: CutSettingsModalProps) {
  const { t } = useLanguage();
  const [settings, setSettings] = useState<UploadSettings>(() => ({
    ...(initialSettings ?? DEFAULT_UPLOAD_SETTINGS),
    cabinetStructure: normalizeCabinetStructure(initialSettings?.cabinetStructure),
    toeKickHeightMm: normalizeToeKickHeight(initialSettings?.toeKickHeightMm),
    boardThicknessMm: normalizeBoardThickness(initialSettings?.boardThicknessMm),
  }));

  const setAlgorithm = (cutAlgorithm: CutAlgorithm) => {
    setSettings(prev => ({
      ...prev,
      cutAlgorithm,
      trimLossMm: cutAlgorithm === "efficient" ? prev.trimLossMm : prev.trimLossMm ?? DEFAULT_UPLOAD_SETTINGS.trimLossMm,
    }));
  };
  const setCutMode = (cutMode: CutMode) => setSettings(prev => ({ ...prev, cutMode }));
  const setCabinetStructure = (cabinetStructure: CabinetStructure) => setSettings(prev => ({ ...prev, cabinetStructure }));
  const setTrim = (value: number) => setSettings(prev => ({
    ...prev,
    trimLossMm: Number.isFinite(value) ? Math.max(0, Math.min(10, value)) : DEFAULT_UPLOAD_SETTINGS.trimLossMm,
  }));
  const setToeKickHeight = (value: number) => setSettings(prev => ({
    ...prev,
    toeKickHeightMm: normalizeToeKickHeight(value),
  }));
  const setBoardThickness = (value: number) => setSettings(prev => ({
    ...prev,
    boardThicknessMm: normalizeBoardThickness(value),
  }));
  const usesEfficientTrim = settings.cutAlgorithm === "efficient";

  const handleBackdrop = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (!submitting) onCancel();
  };

  // Escape always gets you out. The panel is tall enough on small viewports
  // that the backdrop can be a thin strip, and there is no other way out
  // until the footer scrolls into reach.
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !submitting) onCancel();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [submitting, onCancel]);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      onClick={handleBackdrop}
    >
      <div className="absolute inset-0 bg-black/30 backdrop-blur-sm" />
      {/* Header and footer are pinned; only the settings list scrolls, so the
          Cancel/Upload buttons stay reachable no matter how short the viewport. */}
      <div
        className="relative bg-white w-full max-w-2xl rounded-[24px] shadow-[0_8px_40px_rgba(0,0,0,0.16)] border border-black/5 flex flex-col max-h-[calc(100dvh-2rem)]"
        onClick={(e) => e.stopPropagation()}
        style={{ animation: "modalIn 0.22s cubic-bezier(0.16, 1, 0.3, 1)" }}
      >
        <style>{`
          @keyframes modalIn {
            from { opacity: 0; transform: scale(0.92) translateY(8px); }
            to   { opacity: 1; transform: scale(1) translateY(0); }
          }
        `}</style>
        <div className="shrink-0 px-7 pt-7 pb-4 flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h3 className="text-[20px] font-semibold tracking-tight">{t("orders.uploadSettings")}</h3>
          </div>
          <button
            type="button"
            aria-label={t("orders.cancel")}
            onClick={(e) => { e.stopPropagation(); if (!submitting) onCancel(); }}
            disabled={submitting}
            className="shrink-0 -mr-1 -mt-1 p-2 rounded-full text-apple-gray hover:bg-black/5 hover:text-foreground transition-colors disabled:opacity-40"
          >
            <X size={18} />
          </button>
        </div>

        <div className="grow min-h-0 overflow-y-auto px-7 pb-1 space-y-5">
          <fieldset aria-labelledby="cabinet-structure-label">
            <legend id="cabinet-structure-label" className="text-[12px] font-semibold text-apple-gray mb-2">
              {t("orders.cabinetStructure")}
            </legend>
            <div className="grid grid-cols-2 gap-1 rounded-full bg-black/5 p-1">
              {(["v2", "v1"] as CabinetStructure[]).map((cabinetStructure) => (
                <button
                  key={cabinetStructure}
                  type="button"
                  aria-pressed={settings.cabinetStructure === cabinetStructure}
                  onClick={() => setCabinetStructure(cabinetStructure)}
                  className={`rounded-full px-3 py-2 text-[13px] font-semibold transition-colors ${
                    settings.cabinetStructure === cabinetStructure
                      ? "bg-white text-foreground shadow-sm"
                      : "text-apple-gray hover:text-foreground"
                  }`}
                >
                  {t(`orders.cabinetStructure.${cabinetStructure}`)}
                </button>
              ))}
            </div>
          </fieldset>

          <div>
            <label className="text-[12px] font-semibold text-apple-gray mb-2 block">
              {t("orders.boardThickness")}
            </label>
            <div className="flex items-center gap-3">
              <div className="flex gap-1 rounded-full bg-black/5 p-1">
                {COMMON_THICKNESSES.map((thickness) => (
                  <button
                    key={thickness}
                    type="button"
                    aria-pressed={settings.boardThicknessMm === thickness}
                    onClick={() => setBoardThickness(thickness)}
                    className={`rounded-full px-3 py-1.5 text-[12.5px] font-semibold transition-colors ${
                      settings.boardThicknessMm === thickness
                        ? "bg-white text-foreground shadow-sm"
                        : "text-apple-gray hover:text-foreground"
                    }`}
                  >
                    {thickness}
                  </button>
                ))}
              </div>
              <input
                type="number"
                min={3}
                max={50}
                step={0.1}
                value={settings.boardThicknessMm}
                onChange={(e) => setBoardThickness(Number(e.target.value))}
                className="w-20 rounded-xl bg-black/[0.04] border border-transparent px-3 py-2.5 text-[14px] font-semibold focus:outline-none focus:bg-white focus:border-apple-blue/30"
              />
              <span className="text-[14px] font-medium text-apple-gray">mm</span>
            </div>
          </div>

          <div>
            <div className="text-[12px] font-semibold text-apple-gray mb-2">
              {t("orders.algorithm")}
            </div>
            <div className="grid grid-cols-2 md:grid-cols-4 gap-1 rounded-2xl md:rounded-full bg-black/5 p-1">
              {ALGORITHMS.map(({ value, Icon, labelKey }) => (
                <button
                  key={value}
                  type="button"
                  aria-pressed={settings.cutAlgorithm === value}
                  onClick={() => setAlgorithm(value)}
                  className={`inline-flex min-w-0 items-center justify-center gap-1.5 rounded-full px-2.5 py-2 text-[12.5px] font-semibold transition-colors whitespace-nowrap ${
                    settings.cutAlgorithm === value
                      ? "bg-white text-foreground shadow-sm"
                      : "text-apple-gray hover:text-foreground"
                  }`}
                >
                  <Icon size={14} className="shrink-0" />
                  <span className="truncate">{t(labelKey)}</span>
                </button>
              ))}
            </div>
          </div>

          <div>
            <div className="text-[12px] font-semibold text-apple-gray mb-2">
              {t("orders.cutMode")}
            </div>
            <div className="grid grid-cols-2 gap-1 rounded-full bg-black/5 p-1">
              <button
                type="button"
                aria-pressed={settings.cutMode === "t0_start"}
                onClick={() => setCutMode("t0_start")}
                className={`inline-flex items-center justify-center gap-1.5 rounded-full px-3 py-2 text-[13px] font-semibold transition-colors whitespace-nowrap ${
                  settings.cutMode === "t0_start"
                    ? "bg-white text-foreground shadow-sm"
                    : "text-apple-gray hover:text-foreground"
                }`}
              >
                <Scissors size={14} />
                {t("orders.cutMode.t0")}
              </button>
              <button
                type="button"
                aria-pressed={settings.cutMode === "inventory_first"}
                onClick={() => setCutMode("inventory_first")}
                className={`inline-flex items-center justify-center gap-1.5 rounded-full px-3 py-2 text-[13px] font-semibold transition-colors whitespace-nowrap ${
                  settings.cutMode === "inventory_first"
                    ? "bg-white text-foreground shadow-sm"
                    : "text-apple-gray hover:text-foreground"
                }`}
              >
                <Package size={14} />
                {t("orders.cutMode.inventory")}
              </button>
            </div>
          </div>

          <div>
            <label className="text-[12px] font-semibold text-apple-gray mb-2 block">
              {t("orders.trim")}
            </label>
            <div className="flex items-center gap-3">
              <input
                type="number"
                min={0}
                max={10}
                step={0.5}
                value={settings.trimLossMm}
                disabled={usesEfficientTrim}
                onChange={(e) => setTrim(Number(e.target.value))}
                className="w-28 rounded-xl bg-black/[0.04] border border-transparent px-4 py-2.5 text-[14px] font-semibold focus:outline-none focus:bg-white focus:border-apple-blue/30 disabled:opacity-50"
              />
              <span className="text-[14px] font-medium text-apple-gray">mm</span>
            </div>
            {usesEfficientTrim && (
              <p className="text-[12px] text-apple-gray mt-2">{t("orders.trim.efficientDisabled")}</p>
            )}
          </div>

          <div>
            <label className="text-[12px] font-semibold text-apple-gray mb-2 block">
              {t("orders.toeKickHeight")}
            </label>
            <div className="flex items-center gap-3">
              <input
                type="number"
                min={0}
                max={300}
                step={0.1}
                value={settings.toeKickHeightMm}
                onChange={(e) => setToeKickHeight(Number(e.target.value))}
                className="w-28 rounded-xl bg-black/[0.04] border border-transparent px-4 py-2.5 text-[14px] font-semibold focus:outline-none focus:bg-white focus:border-apple-blue/30"
              />
              <span className="text-[14px] font-medium text-apple-gray">mm</span>
            </div>
          </div>
        </div>

        {/* Pinned with the footer, not inside the scroll area — a failed upload
            must be visible next to the button that triggered it. */}
        {error && (
          <div className="shrink-0 mx-7 mt-4 p-3 rounded-xl bg-apple-red/10 text-apple-red text-[13px] font-medium flex items-start gap-2">
            <AlertTriangle size={16} className="shrink-0 mt-0.5" />
            <span>{error}</span>
          </div>
        )}

        <div className="shrink-0 flex gap-3 px-7 pt-5 pb-7 border-t border-black/5">
          <button
            onClick={(e) => { e.stopPropagation(); if (!submitting) onCancel(); }}
            disabled={submitting}
            className="flex-1 px-4 py-3 rounded-xl bg-black/5 text-foreground text-[15px] font-semibold hover:bg-black/10 transition-colors disabled:opacity-50"
          >
            {t("orders.cancel")}
          </button>
          <button
            onClick={(e) => { e.stopPropagation(); onConfirm(settings); }}
            disabled={submitting}
            className="flex-1 px-4 py-3 rounded-xl bg-apple-blue text-white text-[15px] font-semibold hover:bg-apple-blue/90 transition-colors disabled:opacity-50"
          >
            {submitting ? t("orders.uploading") : t("orders.upload")}
          </button>
        </div>
      </div>
    </div>
  );
}
