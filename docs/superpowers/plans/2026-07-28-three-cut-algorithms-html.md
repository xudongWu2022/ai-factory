# Three Cutting Algorithms HTML Comparison Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an interactive in-conversation HTML fragment that applies three deterministic cutting-strategy simulations to one 26-part dataset and displays their geometric and operational differences side by side.

**Architecture:** Keep the artifact self-contained in one thread-scoped HTML fragment. Inline JavaScript creates the shared parts, runs three small scenario-focused simulation functions into one normalized geometry schema, validates all geometry and part accounting, and renders aligned SVG small multiples. One shared phase control changes emphasis across all three facets without changing the simulated results.

**Tech Stack:** HTML fragment, CSS using Codex theme variables, vanilla JavaScript, inline SVG, bundled visualization renderer.

## Global Constraints

- Write only an HTML fragment to `/Users/abcabinet/.codex/visualizations/2026/07/28/019faa08-615a-7ac0-a0ad-30cdee4f38c1/cutting-algorithm-comparison.html`.
- Do not modify production frontend or backend code and do not call Python cutting engines.
- Use the fixed 26-part, one-color, T0-only scenario with 5 mm trim and 5 mm kerf.
- Label the result as an algorithm simulation, not an exact production quote.
- Render all three algorithms simultaneously; at narrow widths stack the facets vertically.
- Use one three-state control only: Overall, T0 → T1, and T1 → T2.
- Derive all metrics from normalized simulated geometry.
- Use theme variables for all colors and no network requests.

---

### Task 1: Shared data, simulation schema, and integrity checks

**Files:**
- Create: `/Users/abcabinet/.codex/visualizations/2026/07/28/019faa08-615a-7ac0-a0ad-30cdee4f38c1/cutting-algorithm-comparison.html`

**Interfaces:**
- Produces: `createParts(): Part[]` where `Part` has `id`, `family`, `label`, `length`, and `width`.
- Produces: `simulateEfficient(parts): SimulationResult`.
- Produces: `simulateStackEfficiency(parts): SimulationResult`.
- Produces: `simulateVerticalRip(parts): SimulationResult`.
- Produces: `validateSimulation(parts, result): void`, throwing on duplicate/missing parts, invalid stack counts, or out-of-bounds rectangles.
- `SimulationResult` contains `key`, `label`, `subtitle`, `decision`, `sheets`, and `recovered`; each sheet contains physical dimensions, orientation, `stack`, `dedicated`, and lane/part rectangles.

- [ ] **Step 1: Write the fragment skeleton and shared constants**

Add a unique root, inline styles, and a script that declares:

```js
const BOARD = { short: 1219.2, long: 2438.4, trim: 5, kerf: 5 };
const FAMILY_ORDER = ["side", "shelf", "back", "stretcher"];
const FAMILY_META = {
  side: { label: "Tall side", length: 1800, width: 569.6, qty: 4 },
  shelf: { label: "Shelf", length: 1064.8, width: 285.8, qty: 8 },
  back: { label: "Wide-short back", length: 531.4, width: 990.6, qty: 2 },
  stretcher: { label: "Stretcher", length: 600, width: 101.6, qty: 12 }
};
```

`createParts()` must generate IDs `SIDE-01` through `STRETCHER-12`, totaling 26.

- [ ] **Step 2: Add deterministic lane and sheet helpers**

Implement these exact helpers:

```js
function makeLane({ id, width, axisLength, parts, x = 0, source = "T0" })
function placePartsInLane(lane, direction)
function packLanesFFD(lanes, sheetWidth, sheetLength, orientation)
function sheetSignature(sheet)
function groupIdentical(items, maxStack = 4)
function recoverResidual(width, layerCount)
```

`placePartsInLane` lays parts sequentially with 5 mm kerf. `packLanesFFD`
places widest lanes first onto the first sheet with enough remaining primary-rip
width. `recoverResidual` greedily chooses 608.6 then 303.8 mm widths while
including kerf, emitting one recovered strip per physical layer.

- [ ] **Step 3: Implement the Efficient simulation**

Build portrait and landscape lane candidates from the same parts. In portrait,
use part width as lane width and part length as the cross-cut dimension. In
landscape, use part length as lane width and part width as the cross-cut
dimension. Rotate the two wide-short backs in the portrait candidate. Select
the candidate with fewer physical sheets, then fewer lanes. Stamp only
opportunistic identical lane groups as cross-cut stacks; emit no recovered T1.

- [ ] **Step 4: Implement the Stack Efficiency simulation**

Use portrait lanes. Group exact family cut patterns into 4/3/2/1 repeated lane
bundles before packing. Place bundles with the same layer count together,
preserving their layer count as the T0 template stack. Rotate the two wide-short
backs when that lowers consumed lane width. Apply `recoverResidual` after all
production lanes are placed. Emit stack metadata for both raw-sheet templates
and identical cross-cut lanes.

- [ ] **Step 5: Implement the Vertical Rip Stack simulation**

Remove stretchers from the normal pool. Build normal landscape lanes using
`part.length` as lane width and sequential `part.width` cross-cuts. Balance
identical families across lanes, pack them along the 2438.4 mm primary axis,
and merge identical sheet signatures into stacks capped at four. Put all 12
stretchers on a separate portrait sheet with dedicated 101.6 mm lanes. Emit no
recovered T1.

- [ ] **Step 6: Add and run integrity assertions**

Add startup checks equivalent to:

```js
const expectedIds = new Set(parts.map(part => part.id));
for (const result of results) {
  validateSimulation(parts, result);
  if (result.sheets.reduce((n, sheet) => n + sheet.parts.length, 0) !== 26) {
    throw new Error(`${result.key}: expected 26 placed parts`);
  }
  if ([...expectedIds].some(id => !result.sheets.some(sheet =>
      sheet.parts.some(part => part.id === id)))) {
    throw new Error(`${result.key}: missing part`);
  }
}
```

Run the fragment through the renderer after Task 2 is complete. Expected at
this intermediate checkpoint: no JavaScript exception and all three simulation
results pass validation, even though presentation is minimal.

---

### Task 2: Comparative SVG rendering and phase interaction

**Files:**
- Modify: `/Users/abcabinet/.codex/visualizations/2026/07/28/019faa08-615a-7ac0-a0ad-30cdee4f38c1/cutting-algorithm-comparison.html`

**Interfaces:**
- Consumes: the `Part[]` and three validated `SimulationResult` objects from Task 1.
- Produces: `render(mode: "overall" | "rip" | "crosscut"): void`.
- Produces: `renderFacet(result, mode): HTMLElement` and `renderSheetSvg(sheet, mode): SVGElement`.
- Produces: `metricsFor(result)` returning `physicalSheets`, `templates`, `strongestStack`, `partUtilization`, `recoveredCount`, and `recoveredArea`.

- [ ] **Step 1: Render the shared 26-part input strip**

Render one compact row with the four family labels, quantities, dimensions, and
stable family swatches. Add a visible “算法规则模拟 · 非生产报价” label.

- [ ] **Step 2: Render computed metric lines**

Calculate physical T0 sheets as `sum(sheet.stack)`, templates as
`result.sheets.length`, strongest stack from sheet and lane stack metadata,
part-only utilization as unique part area divided by physical T0 area, and
recovery from `result.recovered`. Render these values once per algorithm facet.

- [ ] **Step 3: Render proportional sheet SVGs**

For each sheet, set the SVG viewBox to its physical axes, render trim/remainder
as neutral structure, lane boundaries as 1–2 px neutral paths, and part
rectangles with family series variables. Render `×N`, landscape/portrait, and
dedicated-stretcher labels from sheet data. Provide an accessible label with
sheet number, orientation, physical layers, part count, and recovery count.

- [ ] **Step 4: Implement the shared phase control**

Use three native buttons with `aria-pressed`. `render("rip")` reduces part-fill
opacity and emphasizes lane/rip paths, while `render("crosscut")` reduces lane
emphasis and emphasizes part boundaries and stack groups. `render("overall")`
shows both at normal emphasis. All three facets update together.

- [ ] **Step 5: Add responsive behavior**

Use a three-column grid above 900 px, two columns where space permits, and one
column below 620 px. Avoid fixed outer widths, horizontal scrolling, nested
cards, and viewport-height sizing. Confirm labels wrap without covering SVGs.

---

### Task 3: Render and visual verification

**Files:**
- Verify: `/Users/abcabinet/.codex/visualizations/2026/07/28/019faa08-615a-7ac0-a0ad-30cdee4f38c1/cutting-algorithm-comparison.html`

**Interfaces:**
- Consumes: completed fragment from Tasks 1–2.
- Produces: a verified inline visualization referenced by `cutting-algorithm-comparison.html`.

- [ ] **Step 1: Perform source checks**

Run searches for literal escaped markup (`\\"`, `\\n`), forbidden document
wrappers (`<!doctype>`, `<html>`, `<head>`, `<body>`), network calls (`fetch`,
`XMLHttpRequest`, `WebSocket`), undefined query selectors, and hard-coded light
or dark colors. Expected: no violations.

- [ ] **Step 2: Render the fragment**

Run:

```bash
python3 /Users/abcabinet/.codex/plugins/cache/openai-bundled/visualize/1.0.15/skills/visualize/scripts/render.py \
  /Users/abcabinet/.codex/visualizations/2026/07/28/019faa08-615a-7ac0-a0ad-30cdee4f38c1/cutting-algorithm-comparison.html \
  /tmp/cutting-algorithm-comparison-preview.html
```

Expected: renderer exits successfully and creates the standalone preview.

- [ ] **Step 3: Inspect desktop and narrow layouts**

Open the rendered preview using the available local browser/testing surface.
At desktop width confirm three aligned facets; at 320 px confirm a one-column
layout with no clipping. Activate all three phase buttons and confirm every SVG
updates its emphasis while metrics and geometry remain unchanged.

- [ ] **Step 4: Final invariant check**

Confirm the visual simultaneously shows: Efficient choosing its simulated best
direction, Stack Efficiency reaching a stronger deliberate stack and showing
recovered T1, and Vertical Rip using fixed landscape normal lanes plus a
dedicated portrait stretcher sheet. Confirm the same 26 IDs appear exactly once
in every algorithm result.

- [ ] **Step 5: Deliver inline**

Return only a concise explanation followed by:

```text
::codex-inline-vis{file="cutting-algorithm-comparison.html"}
```
