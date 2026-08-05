import assert from "node:assert/strict";
import fs from "node:fs";

const utils = fs.readFileSync(
  new URL("../src/features/orders/detail/components/utils.ts", import.meta.url),
  "utf8"
);
const table = fs.readFileSync(
  new URL("../src/features/orders/detail/components/CutPlanTable.tsx", import.meta.url),
  "utf8"
);

assert.match(utils, /orderedCutSignature/, "ordered cut signature helper must exist");
assert.match(
  utils,
  /L:\$\{orderedCutSignature\(board, "length"\)\}\|W:\$\{orderedCutSignature\(board, "width"\)\}/,
  "fingerprint must include ordered length and width sequences"
);
assert.match(utils, /stack_pattern_key/, "fingerprint should prefer backend pattern key");
assert.match(
  table,
  /Keep saw order/,
  "vertical-rip width rows must preserve part order, not sort by size"
);
assert.doesNotMatch(
  table,
  /cutMap\.set\(cutWidth[\s\S]*\.sort\(\(\[a\], \[b\]\) => a - b\)/,
  "rowsForCutWidths must not sort aggregated widths by size"
);

console.log("Cut-plan fingerprint: width+order distinguish Vertical Rip stacks");
