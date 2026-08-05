# Dynamic T1 Cross-Cut Stacking Design

## Goal

Give `stack_efficiency`, `stack_stretcher`, and `vertical_rip_stack` the same
post-rip T1-to-T2 dynamic rebalancing capability already used by `efficient`.
Compatible T1 strips may exchange assigned parts so more strips share an exact
cross-cut layout and can be processed in machine stacks of two to four.

The optimization must work when all candidate T1 strips came from a single T0
sheet. It must also include 101.6 mm stretcher strips after their dedicated T0
rip phase.

## Confirmed Production Rule

Parts may be reassigned among compatible T1 strips after T0-to-T1 ripping when
all of the following remain unchanged:

- the set of part IDs and each required part quantity;
- the number, width, usable length, trim mode, color, and physical source of
  every T1 strip;
- T0 sheet geometry, strip coordinates, inventory consumption, recovery
  quantities, and material usage;
- the machine maximum of four stacked layers.

The optimizer changes only which compatible T1 strip receives each part. It
does not create strips, delete strips, rotate parts, or move a strip to a
different source board.

## Existing Reference Behavior

`cutting.efficient.packing.rebalance_for_cross_cut_stacks()` is the reference
optimizer. It pools the part-size counters from two to four compatible strips,
accepts a group only when every counter divides evenly by the group size, and
redistributes the parts into identical per-strip layouts. The total strip count
does not change.

The stack engines already have downstream exact-pattern grouping and metadata
generation. The missing step is applying the same dynamic averaging before
those grouping functions run.

## Architecture

### Shared optimizer, engine-specific adapters

Keep `rebalance_for_cross_cut_stacks()` as the single averaging implementation.
Add small adapters in the stack domain that:

1. partition strips into physically compatible candidate pools;
2. call the shared optimizer for each pool;
3. assign the optimized part lists back onto the original strip/lane objects;
4. refresh engine-specific cut signatures and length accounting;
5. reject the optimized pool and retain the original assignment if any safety
   invariant fails.

Reassigning parts onto the original objects preserves T0 positions, source
metadata, inventory identifiers, and downstream object references.

### Stack-efficiency flow

Run dynamic rebalancing separately for:

- allocated inventory T1 strips; and
- T1 strips produced from T0.

Candidate pools must match on color, target strip width, usable length/no-trim
mode, and source compatibility. T0-derived strips are pooled within one
physical T0 sheet context or one already-merged raw-sheet stack context. This
enables the single-T0 case without moving planned work between unrelated T0
source groups. Original T0 coordinates and source IDs remain attached to the
strip objects.

After reassignment, refresh each strip's `pattern_key`, then pass the same strip
objects to `_bundle_into_stacks()`. Existing exact-pattern, cross-width gang,
cross-batch, and maximum-stack logic remains responsible for emitting stack
metadata.

The existing stack-first lane builder remains in place. Dynamic averaging is a
post-processing step that catches valid ×2/×3/×4 layouts the 4/2/1 symmetric
builder misses without replacing the engine's material strategy.

### Vertical-rip flow

Generalize the current inventory-only vertical-lane adapter so its core can
also rebalance T0-derived lanes. For normal T0 lanes, first preserve the current
`pack_vertical_t0_lanes()` result, then rebalance compatible lanes inside each
packed T0 sheet. This makes the optimization effective with one T0 sheet while
leaving every T0 lane width and coordinate unchanged.

Keep `rebalance_vertical_sheets_for_stacks()` afterward. That separate pass may
still average complete equal-rip T0 layouts to improve raw-sheet stacking.

Dedicated 101.6 mm stretchers retain their sequential, dedicated T0 sheet
layout. After `_finalize_t0_sheets()` produces the physical stretcher strips,
apply the portrait-axis dynamic T1 rebalancer and exact-pattern stack bundler.
This changes only the T1-to-T2 phase; it does not mix stretchers back into normal
T0 layouts.

## Compatibility Pools

A pool is valid only when all strips share the physical conditions needed for
part reassignment:

- same color;
- same target T1 width;
- same active cutting orientation;
- same usable cross-cut length and trim/no-trim behavior;
- same material/source compatibility where inventory stock dimensions or a
  secondary width-rip operation differ.

Part identity for divisibility uses both active cut dimensions, matching the
efficient reference. This prevents parts with equal cross-cut length but
different finished widths from being exchanged incorrectly.

## Safety and Fallback

Before accepting a rebalanced pool, verify:

- original and optimized part-ID multisets are identical;
- optimized strip count equals original strip count;
- every optimized strip fits its usable length including saw kerf;
- no optimized strip changes width, source, color, trim mode, T0 sheet ID, or
  T0 strip position;
- generated stack layers stay within `MAX_STACK == 4`.

If validation fails, return the original strip assignments for that pool. A
failure in one pool must not disable optimization for unrelated widths or
colors.

## Output Contract

No JSON schema changes are required. Existing fields remain authoritative:

- `stack_group_id`;
- `stack_layers`;
- `stack_gang`;
- `stack_size`;
- `stack_layer`;
- `stack_pattern_key`.

The frontend continues grouping exact board fingerprints into machine `take`
entries. Refreshed backend patterns and part assignments cause it to display
the newly available ×2/×3/×4 operations without a presentation-only merge.

## Tests

Add focused regression tests before implementation:

1. Given three existing compatible `stack_efficiency` T1 strips containing
   `[760, 760, 760]`, `[715.5, 715.5, 715.5]`, and
   `[715.5, 715.5, 715.5]`, dynamic rebalancing produces three identical
   `[760, 715.5, 715.5]` strips while preserving the three physical strips and
   all part IDs.
2. A normal `vertical_rip_stack` job dynamically averages compatible lanes
   inside the packed T0 sheet, including when all lanes fit on one T0 sheet.
3. Dedicated 101.6 mm vertical-rip stretcher strips retain their T0 positions
   but receive valid exact-pattern stack metadata after dynamic averaging.
4. Non-divisible demands fall back safely without duplicating or dropping
   parts.
5. Different colors, widths, trim modes, orientations, and incompatible stock
   sources never share a rebalancing pool.
6. Existing efficient dynamic-rebalance tests, vertical-rip tests, validation,
   Python compilation, frontend lint, and frontend production build continue
   to pass.

## Non-Goals

- Changing T0 bin packing, orientation selection, strip coordinates, or sheet
  count.
- Replacing stack-first heuristics with efficient FFD.
- Increasing the machine stack limit beyond four.
- Merging different finished part sizes merely because their cross-cut length
  matches.
- Changing inventory allocation, recovered stock, waste classification, or the
  output schema.
