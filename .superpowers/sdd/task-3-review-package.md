 .superpowers/sdd/task-3-report.md                  | 29 ++++++++++++++++++
 .../scripts/test-cabinet-structure-settings.mjs    | 25 ++++++++++++++++
 .../orders/components/CutSettingsModal.tsx         | 34 +++++++++++++++++++++-
 frontend/src/lib/cabinet_structure_settings.d.mts  | 11 +++++++
 frontend/src/lib/cabinet_structure_settings.mjs    | 15 ++++++++++
 frontend/src/lib/i18n.tsx                          | 15 ++++++++++
 frontend/src/lib/order_actions.ts                  | 14 ++++++---
 7 files changed, 138 insertions(+), 5 deletions(-)
diff --git a/.superpowers/sdd/task-3-report.md b/.superpowers/sdd/task-3-report.md
new file mode 100644
index 0000000..9ba600b
--- /dev/null
+++ b/.superpowers/sdd/task-3-report.md
@@ -0,0 +1,29 @@
+# Task 3 report
+
+Status: complete
+
+Implemented the shared upload setting and serialization:
+
+- Added `CabinetStructure` (`v1`/`v2`) with normalization defaulting missing/invalid values to `v2`.
+- Added `cabinet_structure` to the Supabase order payload and legacy JSON fallback; the fallback now also recognizes a missing `cabinet_structure` column.
+- Added an accessible segmented v1/v2 selector and translated labels/descriptions in English, Chinese, and Spanish.
+- Added `frontend/scripts/test-cabinet-structure-settings.mjs` regression checks.
+
+Verification:
+
+- `node frontend/scripts/test-cabinet-structure-settings.mjs` — passed.
+- `npm run build` — passed.
+- `npm run lint` — existing repository errors remain in unrelated files (8 errors, 26 warnings); no new errors were reported for the changed files.
+
+Commit: `82ed5fe feat: add cabinet structure upload setting`
+
+Concerns: Existing callers that construct `UploadSettings` dynamically should include `cabinetStructure`; the shared modal normalizes legacy/missing initial values to v2.
+
+Review follow-up (on top of 82ed5fe):
+
+- Replaced the source-string regression check with runtime execution of the browser-safe `src/lib/cabinet_structure_settings.mjs` helper. The test now exercises missing/invalid normalization, v1 preservation, and complete payload serialization while retaining cut algorithm and trim values.
+- Wrapped the structure selector in an explicit `fieldset`/`legend` group for accessible labeling.
+- Clarified Spanish v1 copy to identify the outer back as `panel trasero`.
+- `node frontend/scripts/test-cabinet-structure-settings.mjs` — passed.
+- `npm run build` — passed.
+- Targeted ESLint for changed TypeScript/TSX files — passed. Full repository lint still reports the pre-existing unrelated errors/warnings documented above.
diff --git a/frontend/scripts/test-cabinet-structure-settings.mjs b/frontend/scripts/test-cabinet-structure-settings.mjs
new file mode 100644
index 0000000..74bd388
--- /dev/null
+++ b/frontend/scripts/test-cabinet-structure-settings.mjs
@@ -0,0 +1,25 @@
+import { buildSettingsPayload, normalizeCabinetStructure } from "../src/lib/cabinet_structure_settings.mjs";
+
+if (normalizeCabinetStructure(undefined) !== "v2") {
+  throw new Error("Missing structure must normalize to v2");
+}
+if (normalizeCabinetStructure("invalid") !== "v2") {
+  throw new Error("Invalid structure must normalize to v2");
+}
+if (normalizeCabinetStructure("v1") !== "v1") {
+  throw new Error("v1 must be preserved");
+}
+
+const payload = buildSettingsPayload({
+  cutAlgorithm: "stack_efficiency",
+  trimLossMm: 2,
+  cabinetStructure: "v1",
+});
+if (payload.cabinet_structure !== "v1") {
+  throw new Error("Submit payload must serialize cabinet_structure");
+}
+if (payload.cut_algorithm !== "stack_efficiency" || payload.trim_loss_mm !== 2) {
+  throw new Error("Submit payload must retain existing cut settings");
+}
+
+console.log("cabinet structure settings regression checks passed");
diff --git a/frontend/src/features/orders/components/CutSettingsModal.tsx b/frontend/src/features/orders/components/CutSettingsModal.tsx
index c205e29..6070a14 100644
--- a/frontend/src/features/orders/components/CutSettingsModal.tsx
+++ b/frontend/src/features/orders/components/CutSettingsModal.tsx
@@ -6,7 +6,9 @@ import { useLanguage } from "@/lib/i18n";
 import {
   CutAlgorithm,
   CutMode,
+  CabinetStructure,
   DEFAULT_UPLOAD_SETTINGS,
+  normalizeCabinetStructure,
   UploadSettings,
 } from "@/lib/order_actions";
 
@@ -28,7 +30,10 @@ export default function CutSettingsModal({
   onConfirm,
 }: CutSettingsModalProps) {
   const { t } = useLanguage();
-  const [settings, setSettings] = useState<UploadSettings>(initialSettings ?? DEFAULT_UPLOAD_SETTINGS);
+  const [settings, setSettings] = useState<UploadSettings>(() => ({
+    ...(initialSettings ?? DEFAULT_UPLOAD_SETTINGS),
+    cabinetStructure: normalizeCabinetStructure(initialSettings?.cabinetStructure),
+  }));
 
   const setAlgorithm = (cutAlgorithm: CutAlgorithm) => {
     setSettings(prev => ({
@@ -38,6 +43,7 @@ export default function CutSettingsModal({
     }));
   };
   const setCutMode = (cutMode: CutMode) => setSettings(prev => ({ ...prev, cutMode }));
+  const setCabinetStructure = (cabinetStructure: CabinetStructure) => setSettings(prev => ({ ...prev, cabinetStructure }));
   const setTrim = (value: number) => setSettings(prev => ({
     ...prev,
     trimLossMm: Number.isFinite(value) ? Math.max(0, Math.min(10, value)) : 2,
@@ -73,6 +79,32 @@ export default function CutSettingsModal({
         </div>
 
         <div className="space-y-5">
+          <fieldset aria-labelledby="cabinet-structure-label">
+            <legend id="cabinet-structure-label" className="text-[12px] font-semibold text-apple-gray mb-2">
+              {t("orders.cabinetStructure")}
+            </legend>
+            <div className="grid grid-cols-2 gap-1 rounded-full bg-black/5 p-1">
+              {(["v2", "v1"] as CabinetStructure[]).map((cabinetStructure) => (
+                <button
+                  key={cabinetStructure}
+                  type="button"
+                  aria-pressed={settings.cabinetStructure === cabinetStructure}
+                  onClick={() => setCabinetStructure(cabinetStructure)}
+                  className={`rounded-full px-3 py-2 text-[13px] font-semibold transition-colors ${
+                    settings.cabinetStructure === cabinetStructure
+                      ? "bg-white text-foreground shadow-sm"
+                      : "text-apple-gray hover:text-foreground"
+                  }`}
+                >
+                  {t(`orders.cabinetStructure.${cabinetStructure}`)}
+                </button>
+              ))}
+            </div>
+            <p className="text-[12px] text-apple-gray mt-2">
+              {t(`orders.cabinetStructure.${settings.cabinetStructure}.description`)}
+            </p>
+          </fieldset>
+
           <div>
             <div className="text-[12px] font-semibold text-apple-gray mb-2">
               {t("orders.algorithm")}
diff --git a/frontend/src/lib/cabinet_structure_settings.d.mts b/frontend/src/lib/cabinet_structure_settings.d.mts
new file mode 100644
index 0000000..56a254e
--- /dev/null
+++ b/frontend/src/lib/cabinet_structure_settings.d.mts
@@ -0,0 +1,11 @@
+export function normalizeCabinetStructure(value: unknown): "v1" | "v2";
+export function buildSettingsPayload(settings: {
+  cutAlgorithm: "efficient" | "stack_efficiency";
+  cutMode?: "inventory_first" | "t0_start";
+  trimLossMm: number;
+  cabinetStructure?: unknown;
+}): {
+  cut_algorithm: "efficient" | "stack_efficiency";
+  cabinet_structure: "v1" | "v2";
+  trim_loss_mm: number;
+};
diff --git a/frontend/src/lib/cabinet_structure_settings.mjs b/frontend/src/lib/cabinet_structure_settings.mjs
new file mode 100644
index 0000000..f8f8553
--- /dev/null
+++ b/frontend/src/lib/cabinet_structure_settings.mjs
@@ -0,0 +1,15 @@
+/**
+ * Runtime-safe upload setting helpers shared by the browser code and the
+ * Node regression check. Keep this module free of browser/Supabase imports.
+ */
+export function normalizeCabinetStructure(value) {
+  return value === "v1" ? "v1" : "v2";
+}
+
+export function buildSettingsPayload(settings) {
+  return {
+    cut_algorithm: settings.cutAlgorithm,
+    cabinet_structure: normalizeCabinetStructure(settings.cabinetStructure),
+    trim_loss_mm: settings.trimLossMm,
+  };
+}
diff --git a/frontend/src/lib/i18n.tsx b/frontend/src/lib/i18n.tsx
index db5c84d..c94143d 100644
--- a/frontend/src/lib/i18n.tsx
+++ b/frontend/src/lib/i18n.tsx
@@ -53,6 +53,11 @@ const translations = {
     "orders.cutMode.t0": "T0 Sheet",
     "orders.trim": "Trim",
     "orders.trim.efficientDisabled": "Efficient Algorithm uses the existing engine configuration.",
+    "orders.cabinetStructure": "Cabinet Structure",
+    "orders.cabinetStructure.v1": "v1 Structure",
+    "orders.cabinetStructure.v1.description": "No side grooves; sides wrap top/bottom, and the back wraps the entire cabinet.",
+    "orders.cabinetStructure.v2": "v2 Structure",
+    "orders.cabinetStructure.v2.description": "Side grooves; the back panel inserts into the side panels.",
     
     "dash.overview": "Overview",
     "dash.subtitle": "Real-time factory metrics and system status.",
@@ -294,6 +299,11 @@ const translations = {
     "orders.cutMode.t0": "T0 原板",
     "orders.trim": "扫边长度",
     "orders.trim.efficientDisabled": "高效算法使用现有引擎配置。",
+    "orders.cabinetStructure": "柜体结构",
+    "orders.cabinetStructure.v1": "v1 结构",
+    "orders.cabinetStructure.v1.description": "侧板无凹槽并包住顶底板，背板包住整个柜体。",
+    "orders.cabinetStructure.v2": "v2 结构",
+    "orders.cabinetStructure.v2.description": "侧板有凹槽，背板插入侧板。",
     
     "dash.overview": "总览",
     "dash.subtitle": "实时工厂指标和系统状态。",
@@ -535,6 +545,11 @@ const translations = {
     "orders.cutMode.t0": "Hoja T0",
     "orders.trim": "Recorte",
     "orders.trim.efficientDisabled": "El algoritmo eficiente usa la configuración actual del motor.",
+    "orders.cabinetStructure": "Estructura del gabinete",
+    "orders.cabinetStructure.v1": "Estructura v1",
+    "orders.cabinetStructure.v1.description": "Sin ranuras laterales; los laterales envuelven las tapas y el panel trasero envuelve todo el gabinete.",
+    "orders.cabinetStructure.v2": "Estructura v2",
+    "orders.cabinetStructure.v2.description": "Con ranuras laterales; el panel trasero se inserta en los laterales.",
     
     "dash.overview": "Visión General",
     "dash.subtitle": "Métricas de fábrica y estado del sistema en tiempo real.",
diff --git a/frontend/src/lib/order_actions.ts b/frontend/src/lib/order_actions.ts
index 2a1544d..90a3899 100644
--- a/frontend/src/lib/order_actions.ts
+++ b/frontend/src/lib/order_actions.ts
@@ -6,20 +6,28 @@ import {
   logInventoryTransaction,
   summarizeRecoveredInventory,
 } from "@/lib/inventory_movements";
+import {
+  buildSettingsPayload,
+} from "@/lib/cabinet_structure_settings.mjs";
 
 export type CutMode = "inventory_first" | "t0_start";
 export type CutAlgorithm = "efficient" | "stack_efficiency";
+export type CabinetStructure = "v1" | "v2";
+
+export { normalizeCabinetStructure } from "@/lib/cabinet_structure_settings.mjs";
 
 export interface UploadSettings {
   cutAlgorithm: CutAlgorithm;
   cutMode: CutMode;
   trimLossMm: number;
+  cabinetStructure: CabinetStructure;
 }
 
 export const DEFAULT_UPLOAD_SETTINGS: UploadSettings = {
   cutAlgorithm: "stack_efficiency",
   cutMode: "inventory_first",
   trimLossMm: 2,
+  cabinetStructure: "v2",
 };
 
 export interface SubmitOrderInput {
@@ -60,10 +68,7 @@ export async function submitOrder({ blob, filename, settings }: SubmitOrderInput
 
   const fileUrl = supabase.storage.from("order-files").getPublicUrl(storagePath).data.publicUrl;
 
-  const settingsPayload = {
-    cut_algorithm: settings.cutAlgorithm,
-    trim_loss_mm: settings.trimLossMm,
-  };
+  const settingsPayload = buildSettingsPayload(settings);
   const orderPayload = {
     job_id: jobId,
     filename,
@@ -78,6 +83,7 @@ export async function submitOrder({ blob, filename, settings }: SubmitOrderInput
 
   if (insertError) {
     const missingSettingsColumn = insertError.message.includes("cut_algorithm")
+      || insertError.message.includes("cabinet_structure")
       || insertError.message.includes("trim_loss_mm");
     if (!missingSettingsColumn) {
       throw new Error(`订单创建失败: ${insertError.message}`);
