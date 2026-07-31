import assert from "node:assert/strict";
import fs from "node:fs";

const cutOrder = fs.readFileSync(
  new URL("../src/features/orders/detail/components/cutOutputOrder.ts", import.meta.url),
  "utf8"
);
const cutOrderView = fs.readFileSync(
  new URL("../src/features/orders/detail/components/CutOutputOrderView.tsx", import.meta.url),
  "utf8"
);
const utils = fs.readFileSync(
  new URL("../src/features/orders/detail/components/utils.ts", import.meta.url),
  "utf8"
);

assert.match(
  cutOrder,
  /grainDirection: "LG" \| "SG" \| "NONE"/,
  "Cut Order rows must carry each part's grain direction"
);
assert.match(
  cutOrder,
  /last\.grainDirection === grainDirection/,
  "Cut Order must not merge equal-size LG and SG rows"
);
assert.match(
  utils,
  /G:\$\{orderedGrainSignature\(board\)\}/,
  "Cut Plan and Cut Order fingerprints must keep ordered LG/SG identity"
);
assert.match(
  cutOrderView,
  /row\.grainDirection !== "NONE"/,
  "Cut Order must show its grain column when directional parts are present"
);
assert.match(
  cutOrderView,
  /cutOutputOrder\.colGrain/,
  "Cut Order must render the grain column"
);
assert.doesNotMatch(
  cutOrderView,
  /t\("cutOutputOrder\.colTake"\)/,
  "Cut Order must not render a Take column"
);
assert.match(
  cutOrderView,
  /application\/msword;charset=utf-8/,
  "Cut Order download must create a Word-compatible document"
);
assert.match(
  cutOrderView,
  /-cut-order\.doc/,
  "Cut Order download must use the requested .doc extension"
);
assert.match(
  cutOrderView,
  /t\("cutOutputOrder\.download"\)/,
  "Cut Order must render a download button beside Print"
);

console.log("Cut Order: LG/SG stays aligned with Cut Plan grouping");
