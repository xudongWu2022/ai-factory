# Real-data T0 x4 stack HTML design

## Objective

Replace the synthetic examples in `outputs/stack_x4_text_cut_plan_demo.html` with the user's real 47-row, 216-piece cutting demand. The demonstration must optimize cutting speed first by forming four-sheet T0 rip groups, while still producing the exact requested finished-part quantities.

The HTML remains a standalone, dependency-free artifact. It does not change the production backend in this scope.

## Confirmed production assumptions

- Raw T0 size: 1219.2 x 2438.4 mm.
- Edge trim: 5 mm on each side.
- Saw kerf: 5 mm.
- Maximum physical stack: 4 sheets.
- Every listed rectangular part may rotate 90 degrees.
- The optimizer chooses orientation independently for each physical part.
- Finished-part demand must be exact: no missing parts, duplicate assignments, or deliberate overproduction.
- Material, color, thickness, and grain constraints are outside this standalone demo because the supplied data contains no such distinctions.
- Recovered full-length stock is limited to 608.6 mm and 303.8 mm widths.
- A four-sheet T0 master pattern may add at most one recovery rip after demand strips.
- Residual width that cannot become one preferred recovery width is waste.

## Selected approach

Use a two-stage cutting model.

### Stage 1: T0 to T1, four-sheet rip optimization

Four physical T0 sheets share one identical width-rip program. Each lane position therefore has the same width on all four layers.

The four strips produced at one lane position do not need identical length-cut contents. After ripping, they become independent T1 strips. A layer that does not need its physical strip may yield preferred recovered stock when the width is 608.6 or 303.8 mm; otherwise that strip is classified as waste.

This preserves real four-sheet T0 ripping without forcing extra finished parts.

### Stage 2: T1 to finished parts, strip restacking

After Stage 1, strips are grouped by:

- strip width;
- exact ordered cut-length sequence;
- trim and kerf behavior.

Identical strips are restacked in groups of 4, then 3, 2, or 1. The Text Cut Plan displays the per-strip cut sequence and the physical stack quantity for each pass.

## Optimization priority

The optimizer uses strict lexicographic priority rather than one blended utilization score:

1. Place all 216 requested parts exactly once.
2. Keep every placement inside usable T0/T1 geometry.
3. Maximize physical T0 sheets processed in groups of 4.
4. Minimize distinct T0 rip programs and T0 loading operations.
5. Maximize T1 length-cut passes processed in groups of 4.
6. Prefer a single 608.6 mm recovery strip when feasible, otherwise a single 303.8 mm strip.
7. Minimize physical T0 consumption and waste only after the speed objectives above are tied.

## Dynamic rotation

Each demand item expands from one aggregated row into individual part instances. For every instance, the optimizer considers both orientations:

- original: width = first dimension, length = second dimension;
- rotated: width = second dimension, length = first dimension.

An orientation is feasible only when its width fits the usable T0 width and its length fits the usable T1 length. Orientation selection is part of the search and may differ between identical source rows if that improves four-layer balancing.

Every rendered part records whether it was rotated so assignments remain auditable.

## Data model

### Demand row

```js
{
  sourceRow: 1,
  width: 990.6,
  length: 531.4,
  component: "Back Panel",
  quantity: 2
}
```

### Expanded part instance

```js
{
  id: "R01-01",
  sourceRow: 1,
  originalWidth: 990.6,
  originalLength: 531.4,
  cutWidth: 531.4,
  cutLength: 990.6,
  component: "Back Panel",
  rotated: true
}
```

### T1 strip

```js
{
  width: 531.4,
  parts: ["R01-01", "..."],
  usedLength: 1990.2,
  wasteLength: 438.2,
  cutSignature: "990.6|..."
}
```

### Four-layer T0 master group

```js
{
  id: "T0-G01",
  stackQty: 4,
  lanes: [
    {
      width: 590.6,
      layers: ["strip-a", "strip-b", "strip-c", "strip-d"]
    }
  ],
  recoveredWidth: 303.8,
  residualWasteWidth: 18.4
}
```

## Optimizer structure

The standalone JavaScript is separated into small pure functions:

1. `expandDemandRows()` validates and expands all quantities.
2. `buildOrientationCandidates()` produces legal 0-degree and 90-degree choices.
3. `buildT1Strips()` constructs length-feasible strips while favoring repeated cut signatures.
4. `balanceFourLayerLanes()` assigns four same-width strips to one T0 lane slot and adds empty physical strips only when necessary.
5. `packMasterGroups()` combines lane slots within the 1209.2 mm usable T0 width.
6. `selectRecoveryRip()` adds at most one preferred full-length recovery width.
7. `groupLengthCutPasses()` restacks identical T1 strips up to four high.
8. `validatePlan()` checks conservation, geometry, stack depth, recovery policy, and duplicate assignments.
9. Rendering functions consume the validated plan only.

The optimizer must produce a deterministic result for the same input data.

## HTML presentation

The current visual language is retained: monochrome cutting diagrams, red stack quantities, green RCV material, hatched waste, and project-style Text Cut Plan tables.

### Summary

Show calculated values rather than hard-coded sample metrics:

- requested and placed parts;
- physical T0 sheet count;
- four-sheet T0 group count;
- T0 x4 coverage;
- T1 stack-size breakdown;
- rotated part count;
- 608.6 and 303.8 recovery quantities;
- total waste area and utilization.

### T0 master group view

Each tab represents one T0 master program. It shows:

- the common width-rip layout;
- the four physical layers for every lane;
- which T1 strip and part IDs occupy each layer;
- recovery and waste regions;
- width closure to exactly 1219.2 mm including trim and kerf.

### Text Cut Plan

Each master group contains:

1. T0 to T1 width-rip rows with stack quantity 4.
2. T1 to finished-part sections grouped by strip width and exact cut signature.
3. Per-pass stack quantity and per-layer piece quantity.
4. Recovered-stock and waste disposition.

### Source-data audit

Include a collapsible demand table containing all 47 source rows and their quantities. It reports 216 requested parts and lets the user trace a rendered part back to its source row.

## Validation and error behavior

The page must not render a successful plan when validation fails. Instead it shows a visible error panel containing the failed invariant.

Required invariants:

- source row count is 47;
- expanded quantity is 216;
- placed part IDs equal requested part IDs exactly;
- no part is assigned twice;
- every lane width and master-group width is feasible;
- every T1 strip length, kerf, and trim total is feasible;
- every T0 group stack quantity is at most 4;
- every recovery strip is 608.6 or 303.8 mm;
- every master group has at most one recovery rip;
- displayed summary values are derived from the validated plan.

## Testing strategy

- Unit-style assertions embedded in the standalone script for data conservation and geometry.
- Determinism check by running the optimizer twice and comparing normalized output.
- DOM assertions for tab count, active master group, source-row count, and Text Cut Plan sections.
- Browser checks at desktop and mobile widths.
- Interaction checks for master-group switching, dimension visibility, layer inspection, continuous view, and print layout.
- Console error and horizontal-overflow checks.

## Out of scope

- Changing the production Python stack optimizer.
- Supabase inventory mutations.
- Material/color/thickness splitting without corresponding source data.
- Grain-direction enforcement.
- Persisting user changes from the standalone HTML.

## Acceptance criteria

The work is complete when the standalone HTML:

1. contains all 47 supplied source rows totaling 216 pieces;
2. dynamically selects legal orientations;
3. generates a deterministic two-stage cutting plan;
4. places every requested part exactly once;
5. visualizes actual four-sheet T0 rip groups;
6. emits project-style Text Cut Plan tables for both stages;
7. limits recovery to 608.6/303.8 mm and one extra rip per master group;
8. passes all geometry and conservation assertions;
9. has no browser console errors or horizontal overflow at tested widths.
