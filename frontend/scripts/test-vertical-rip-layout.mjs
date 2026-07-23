import assert from "node:assert/strict";
import fs from "node:fs";

const card = fs.readFileSync(new URL("../src/features/orders/detail/components/T0SheetCard.tsx", import.meta.url), "utf8");
const table = fs.readFileSync(new URL("../src/features/orders/detail/components/CutPlanTable.tsx", import.meta.url), "utf8");
const detail = fs.readFileSync(new URL("../src/features/orders/detail/OrderDetailPage.tsx", import.meta.url), "utf8");

assert.ok(card.includes("layoutOrientation"));
assert.ok(card.includes("isLandscape ? T0_BOARD_HEIGHT : T0_FULL_WIDTH"));
assert.ok(card.includes("isLandscape ? partWidth : partLen"));
assert.ok(card.includes('isLandscape ? "max-w-[560px]" : "max-w-[340px]"'));
assert.ok(
  card.includes("const stripX = safeNum(board.t0_strip_position);"),
  "Text Cut Plan must preserve the backend's physical T0 strip positions",
);
assert.ok(
  !card.includes("const stripX = prioritizeStacked"),
  "Text Cut Plan must not reflow stacked vertical-rip strips by display order",
);
assert.ok(table.includes("function isVerticalRipResult"));
assert.ok(table.includes('isVerticalRip ? "landscape_long_axis"'));
assert.ok(table.includes('isLandscapeLayout ? "" : "-rotate-90 origin-center"'));
assert.ok(detail.includes("layout_orientation"));

console.log("Vertical rip landscape layout: enabled");
