import assert from "node:assert/strict";
import fs from "node:fs";

const card = fs.readFileSync(new URL("../src/features/orders/detail/components/T0SheetCard.tsx", import.meta.url), "utf8");
const table = fs.readFileSync(new URL("../src/features/orders/detail/components/CutPlanTable.tsx", import.meta.url), "utf8");
const detail = fs.readFileSync(new URL("../src/features/orders/detail/OrderDetailPage.tsx", import.meta.url), "utf8");

assert.ok(card.includes("layoutOrientation"));

// Every strategy is drawn on the physical portrait board. Vertical Rip must not
// rotate the canvas into landscape — it only ripped along the other axis.
assert.ok(
  card.includes('const sheetAspect = "1219.2/2438.4";'),
  "T0 sheets must always be drawn on the portrait 1219.2 × 2438.4 canvas",
);
assert.ok(
  !card.includes("2438.4/1219.2"),
  "Vertical Rip must not re-introduce a landscape sheet canvas",
);

// Vertical Rip lanes are horizontal bands down the long axis, with parts
// advancing across the short axis inside each band.
assert.ok(
  card.includes("const laneAxisMm = isHorizontalRip ? verticalAxisMm : horizontalAxisMm;"),
  "Vertical Rip must position its lanes along the long axis",
);
assert.ok(
  card.includes("const partAxisMm = isHorizontalRip ? horizontalAxisMm : verticalAxisMm;"),
  "Vertical Rip parts must advance across the short axis",
);
assert.ok(card.includes("isHorizontalRip ? partWidth : partLen"));

assert.ok(
  card.includes("const stripX = safeNum(board.t0_strip_position);"),
  "Text Cut Plan must preserve the backend's physical T0 strip positions",
);
assert.ok(
  !card.includes("const stripX = prioritizeStacked"),
  "Text Cut Plan must not reflow stacked vertical-rip strips by display order",
);

assert.ok(table.includes("function isVerticalRipResult"));
// Orientation still drives the cut-plan step semantics (which dimension is ripped)…
assert.ok(table.includes('isVerticalRip ? "landscape_long_axis"'));
// …but no longer the drawing: all sheets lie down the same way in the machine view.
assert.ok(
  table.includes('const layoutClass = "-rotate-90 origin-center";'),
  "Machine cut plan must lay every T0 sheet down the same way",
);
assert.ok(detail.includes("layout_orientation"));

console.log("Vertical rip portrait-canvas layout: enabled");
