import assert from "node:assert/strict";
import fs from "node:fs";

const source = fs.readFileSync(new URL("../src/features/orders/detail/components/CutPlanTable.tsx", import.meta.url), "utf8");
const sheetCard = fs.readFileSync(new URL("../src/features/orders/detail/components/T0SheetCard.tsx", import.meta.url), "utf8");

assert.match(source, /cut-plan-page-number/, "Text Cut Plan print should include a page-number footer");
assert.match(source, /counter\(page\)/, "Text Cut Plan print should use the print page counter");
assert.match(source, /pageNumber\.className = "cut-plan-page-number"/, "page-number footer should be added to the print window");
assert.match(source, /waitForPrintWindowReady/, "printing should wait for styles and fonts to load");
assert.match(source, /clonedStyle\.href = el\.href/, "print stylesheets should use absolute URLs");
assert.match(source, /\.cut-plan-sheet-canvas/, "the cutting layout should have standalone print geometry");
assert.match(source, /rotate: -90deg !important/, "the cutting layout should print horizontally");
assert.doesNotMatch(source, /transform: rotate\(-90deg\)/, "Tailwind rotate and transform rotation must not stack");
assert.match(sheetCard, /hasGrain && !textCutPlan/, "printed sheets must not send grain gradients to the printer");
assert.match(sheetCard, /part\.grain_locked && !textCutPlan/, "printed parts must not send grain gradients to the printer");
assert.doesNotMatch(sheetCard, /↕ GRAIN/, "printed cutting layouts should not show a Grain marker");

console.log("Text Cut Plan print: layout geometry, stylesheet readiness, and page numbers enabled");
