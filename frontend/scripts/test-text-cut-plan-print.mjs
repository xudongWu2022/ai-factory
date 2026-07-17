import assert from "node:assert/strict";
import fs from "node:fs";

const source = fs.readFileSync(new URL("../src/features/orders/detail/components/CutPlanTable.tsx", import.meta.url), "utf8");

assert.match(source, /cut-plan-page-number/, "Text Cut Plan print should include a page-number footer");
assert.match(source, /counter\(page\)/, "Text Cut Plan print should use the print page counter");
assert.match(source, /pageNumber\.className = "cut-plan-page-number"/, "page-number footer should be added to the print window");

console.log("Text Cut Plan print page numbers: enabled");
