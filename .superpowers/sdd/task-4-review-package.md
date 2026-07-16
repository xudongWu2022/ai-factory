 frontend/src/app/orders/page.tsx                       | 17 +++++++++++++++++
 .../src/features/orders/detail/OrderDetailPage.tsx     |  7 +++++++
 .../src/features/orders/detail/components/types.ts     | 18 ++++++++++++++++++
 3 files changed, 42 insertions(+)
diff --git a/frontend/src/app/orders/page.tsx b/frontend/src/app/orders/page.tsx
index 9a8ee22..49986e7 100644
--- a/frontend/src/app/orders/page.tsx
+++ b/frontend/src/app/orders/page.tsx
@@ -19,6 +19,7 @@ interface Order {
   total_parts: number | null;
   created_at: string;
   cut_algorithm?: CutAlgorithm | null;
+  cabinet_structure?: "v1" | "v2" | null;
   trim_loss_mm?: number | null;
   cut_result_json: Record<string, unknown> | null;
 }
@@ -40,6 +41,17 @@ function algorithmLabelKey(algorithm: CutAlgorithm): "orders.algorithm.stackEffi
     : "orders.algorithm.efficient";
 }
 
+function orderCabinetStructure(order: Order): "v1" | "v2" {
+  const result = order.cut_result_json || {};
+  const summary = (result.summary || {}) as Record<string, unknown>;
+  const uploadSettings = (result.upload_settings || {}) as Record<string, unknown>;
+  const raw = order.cabinet_structure
+    || (result.cabinet_structure as string | undefined)
+    || (summary.cabinet_structure as string | undefined)
+    || (uploadSettings.cabinet_structure as string | undefined);
+  return raw === "v1" ? "v1" : "v2";
+}
+
 export default function Orders() {
   const { t } = useLanguage();
   const [isDragging, setIsDragging] = useState(false);
@@ -406,6 +418,8 @@ function OrderRow({ order, isSelected, isDeleteMode, onToggle }: { order: Order,
   const algorithm = orderCutAlgorithm(order);
   const algorithmText = t(algorithmLabelKey(algorithm));
   const AlgorithmIcon = algorithm === "stack_efficiency" ? Layers : Zap;
+  const cabinetStructure = orderCabinetStructure(order);
+  const cabinetStructureText = t(`orders.cabinetStructure.${cabinetStructure}`);
 
   // Extract error message from cut_result_json when order failed
   const errorMessage = isFailed && order.cut_result_json
@@ -457,6 +471,9 @@ function OrderRow({ order, isSelected, isDeleteMode, onToggle }: { order: Order,
             <AlgorithmIcon size={13} />
             {algorithmText}
           </span>
+          <span className="inline-flex items-center justify-center rounded-full px-2.5 py-1 text-[12px] font-semibold whitespace-nowrap bg-black/[0.05] text-foreground" title={cabinetStructureText}>
+            {cabinetStructureText}
+          </span>
         </td>
         <td className="py-4 px-4 align-middle text-center">
           <div className="flex flex-col items-center gap-1 w-full max-w-[200px] mx-auto">
diff --git a/frontend/src/features/orders/detail/OrderDetailPage.tsx b/frontend/src/features/orders/detail/OrderDetailPage.tsx
index 75a0081..d67d04b 100644
--- a/frontend/src/features/orders/detail/OrderDetailPage.tsx
+++ b/frontend/src/features/orders/detail/OrderDetailPage.tsx
@@ -12,6 +12,7 @@ import { colorLabel, DEFAULT_BOX_COLOR, useBoxColors } from "@/lib/box_colors";
 
 /* ── Component imports ── */
 import type { Part, Board, CutResult, Order, Cabinet } from "./components/types";
+import { resolveCabinetStructure } from "./components/types";
 import { SIZE_COLORS } from "./components/constants";
 import { boardFingerprint, getRipWidth, nominalStockWidthForBoard, safeNum } from "./components/utils";
 import { BoardTile } from "./components/BoardTile";
@@ -82,6 +83,7 @@ export default function OrderDetail() {
   );
   const summary = cutResult?.summary;
   const cutAlgorithm = resolveCutAlgorithm(order, cutResult);
+  const cabinetStructure = resolveCabinetStructure(order, cutResult);
   const CutAlgorithmIcon = cutAlgorithm === "stack_efficiency" ? Layers : Zap;
   const shortages = summary?.inventory_shortage ?? EMPTY_INVENTORY_SHORTAGES;
   const orderDisplayName = formatOrderDisplayName(order?.filename, id as string);
@@ -471,6 +473,11 @@ export default function OrderDetail() {
               <span className="text-apple-gray">{t("orderDetail.algorithm")}</span>
               <span>{t(cutAlgorithmLabelKey(cutAlgorithm))}</span>
             </div>
+            <div className="mt-2 inline-flex items-center gap-2 rounded-full bg-black/[0.04] px-3 py-1.5 text-[13px] font-semibold text-foreground">
+              <Box size={14} className="text-apple-gray" />
+              <span className="text-apple-gray">{t("orders.cabinetStructure")}</span>
+              <span>{t(`orders.cabinetStructure.${cabinetStructure}`)}</span>
+            </div>
           </div>
         </div>
         <div className="flex items-center gap-3">
diff --git a/frontend/src/features/orders/detail/components/types.ts b/frontend/src/features/orders/detail/components/types.ts
index 1fef9ef..ceafc77 100644
--- a/frontend/src/features/orders/detail/components/types.ts
+++ b/frontend/src/features/orders/detail/components/types.ts
@@ -154,6 +154,7 @@ export interface CutResult {
     total_waste: number;
     cut_mode?: "inventory_first" | "t0_start";
     cut_algorithm?: "efficient" | "stack_efficiency";
+    cabinet_structure?: "v1" | "v2";
     config_trim_loss_mm?: number;
     max_stack?: number;
     inventory_shortage?: InventoryShortage[];
@@ -172,10 +173,12 @@ export interface CutResult {
   boards: Board[];
   cut_mode?: "inventory_first" | "t0_start";
   cut_algorithm?: "efficient" | "stack_efficiency";
+  cabinet_structure?: "v1" | "v2";
   upload_settings?: {
     cut_algorithm?: "efficient" | "stack_efficiency";
     cut_mode?: "inventory_first" | "t0_start";
     trim_loss_mm?: number;
+    cabinet_structure?: "v1" | "v2";
   };
   recovered_inventory?: RecoveredStrip[];
   recovery_cutting_boards?: RecoveryCuttingBoard[];
@@ -206,12 +209,27 @@ export interface Order {
   status: string;
   cut_mode?: "inventory_first" | "t0_start";
   cut_algorithm?: "efficient" | "stack_efficiency";
+  cabinet_structure?: "v1" | "v2" | null;
   trim_loss_mm?: number;
   cut_result_json: CutResult | null;
   cabinets_summary: string;
   extra_boards_used?: { board_type: string; color?: string; count: number }[];
 }
 
+export type CabinetStructure = "v1" | "v2";
+
+/** Resolve persisted structure metadata while keeping legacy results on v2. */
+export function resolveCabinetStructure(
+  order: Pick<Order, "cabinet_structure"> | null | undefined,
+  cutResult: Pick<CutResult, "cabinet_structure" | "summary" | "upload_settings"> | null | undefined,
+): CabinetStructure {
+  const raw = order?.cabinet_structure
+    || cutResult?.cabinet_structure
+    || cutResult?.summary?.cabinet_structure
+    || cutResult?.upload_settings?.cabinet_structure;
+  return raw === "v1" ? "v1" : "v2";
+}
+
 export interface Cabinet {
   cab_id: string;
   cab_type: string;
