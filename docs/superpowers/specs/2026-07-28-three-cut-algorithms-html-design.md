# Three Cutting Algorithms HTML Comparison Design

## Goal

Create an in-conversation interactive HTML comparison of `efficient`,
`stack_efficiency`, and `vertical_rip_stack`. All three panels must be generated
from the same fixed part list by running the repository's real backend engines.
The visual should make the differences in T0 direction, stack construction,
part rotation, stretcher handling, and recovered T1 stock visible without
requiring the reader to understand the JSON result contract.

This is an explanatory visualization, not a production application page. It
must not modify frontend or backend business code.

## Shared Showcase Dataset

Use one color and `force_t0_start=true` so inventory availability does not hide
the algorithms' intrinsic material and geometry choices. Use 5 mm trim and the
repository's configured 5 mm saw kerf.

The fixed dataset contains 26 expanded parts:

| Family | Quantity | `cut_length × cut_width` | Purpose |
| --- | ---: | ---: | --- |
| Tall side | 4 | 1800.0 × 569.6 mm | Creates a repeated long-part stack family and recoverable residual width |
| Shelf | 8 | 1064.8 × 285.8 mm | Creates repeated compact strips that can join stack templates |
| Wide-short back | 2 | 531.4 × 990.6 mm | Exposes rotation and direction-selection behavior |
| Stretcher | 12 | 600.0 × 101.6 mm | Exposes ordinary-lane versus dedicated-board handling |

Every part receives a unique `part_id`, cabinet/component metadata, and the same
color. The inventory fixture contains ample T0 stock only. No T1 stock is
available or consumed.

If a current engine rejects a part, the visualization must show that real
result rather than silently changing the dataset. The dataset may only be
adjusted before implementation if it fails to produce at least three of the
five intended differentiators below; any adjustment must preserve the four
families and their stated purpose.

## Intended Differentiators

The real outputs should visibly demonstrate at least three of these differences:

1. `efficient` compares portrait and landscape T0 candidates and selects the
   denser orientation.
2. `stack_efficiency` builds repeated 4/3/2-layer templates before maximizing
   sheet density.
3. `vertical_rip_stack` fixes normal T0 work to `landscape_long_axis` lanes.
4. `stack_efficiency` may emit recovered 608.6/303.8 mm T1 strips while the
   other two engines emit no recovered inventory.
5. Vertical Rip sends 101.6 mm stretchers to dedicated portrait sheets, while
   the other engines treat them through their normal strip flows.

## Engine Execution and Data Integrity

Generate a temporary parts workbook and T0-only inventory workbook. Run all
three engines with identical inputs and settings:

- `cutting.efficient.run_engine(..., force_t0_start=True)`;
- `cutting.stack.run_engine(..., force_t0_start=True, trim_loss_mm=5)`;
- `cutting.stack.vertical_rip.run_engine(..., force_t0_start=True,
  trim_loss_mm=5)`.

Before rendering, verify for each result:

- every required part ID is accounted for exactly once across placed and
  explicitly unmatched/oversized output;
- placed plus explicitly unmatched parts totals 26;
- every physical T0 stack count is between one and four;
- every T0 sheet and strip references valid dimensions and positions;
- the displayed counts are derived from the result rather than hand-entered.

Store only the reduced fields needed by the visual. Do not expose environment
variables, Supabase settings, local paths, or unrelated result metadata.

## Visual Composition

The visualization fills the available conversation width and remains usable at
736 px and 320 px.

### Shared-data strip

Show the four part families once at the top, with quantity and cut dimensions.
Use stable family colors across all three algorithm panels. This establishes
that every panel receives the same input.

### Three aligned algorithm facets

Render `efficient`, `stack_efficiency`, and `vertical_rip_stack` simultaneously
as aligned small multiples. Each facet contains:

- a compact metric line showing physical T0 sheets, rendered templates,
  strongest stack, part-only utilization, and recovered T1 count;
- proportional T0 diagrams derived from `t0_plan.t0_sheets`;
- stack multiplicity (`×2`, `×3`, or `×4`) attached to the corresponding sheet;
- visible part-family fills and neutral waste/remainder regions;
- orientation and dedicated-stretcher labels taken from output metadata.

Do not hide algorithms behind tabs. At narrow widths the facets stack vertically
in the same order.

### Primary interaction

Provide one three-state segmented control:

- **Overall** — shows complete T0 sheets and all parts;
- **T0 → T1** — emphasizes primary rip lanes, sheet orientation, stacking, and
  recovered strips;
- **T1 → T2** — emphasizes part cross-cuts and strip stack groups.

Changing the state updates all three facets together. A compact selected-state
line may explain the currently emphasized operation. No editable dimensions,
search, reset, or unrelated controls are included.

## Metric Definitions

Use comparable metrics, not the engines' potentially different
`overall_utilization` conventions:

- **Physical T0 sheets:** sum of `t0_sheet_stack`, defaulting to one.
- **Templates:** number of emitted T0 sheet entries.
- **Strongest stack:** maximum of T0 `t0_sheet_stack` and board
  `stack_layers`, capped at four.
- **Part-only utilization:** total unique placed-part area divided by physical
  T0 sheet area. Recovered strips are excluded.
- **Recovered T1:** count and total area from `recovered_inventory`.

The same definitions apply to every engine. Engine-native utilization may be
retained only as accessible detail, never as the main comparison value.

## Rendering Rules

- Use an HTML fragment in the thread-scoped visualization directory.
- Use inline data, CSS, JavaScript, and SVG only; no network requests.
- Use theme variables for every color, fill, stroke, and text value.
- Use semantic buttons and preserve keyboard focus behavior.
- Scale T0 geometry proportionally according to each sheet's orientation.
- Add concise accessible labels describing sheet number, orientation, stack
  count, lane widths, parts, remainder, and recovered strips.
- Avoid decorative dashboards, nested cards, invented scores, or redundant
  explanatory prose.

## Failure Handling

If an engine crashes or violates the accounting checks, stop generation and
report the engine and invariant that failed. A valid explicit unmatched result
is rendered as an algorithm outcome. Do not substitute manually drawn output.
If the fragment has a JavaScript or layout failure, fix it before showing the
visualization.

## Verification

1. Compile the backend modules used by all three engines.
2. Run the three engines against the fixed temporary workbooks.
3. Validate part identity, counts, stack caps, orientations, and metric math.
4. Read the completed fragment back and scan for escaped literal markup,
   undefined identifiers, or missing queried elements.
5. Render it with the bundled visualization renderer.
6. Inspect the rendered result at desktop and narrow widths, exercising all
   three interaction states.

## Out of Scope

- Editing the production upload modal or changing the default algorithm.
- Querying Supabase or using customer orders.
- Reimplementing the cutting algorithms in JavaScript.
- Claiming one algorithm is universally superior.
- Turning the visualization into a hosted website or production simulator.
