# Vertical Rip Stack Cutting Design

## Goal

Add a third, selectable cutting strategy that produces the long-axis vertical-rip plan shown in the approved reference layout. It must preserve the existing Efficient and Stack Efficiency strategies unchanged.

## Strategy Identity

- Persisted key: `vertical_rip_stack`
- English label: `Vertical Rip Stack Algorithm`
- Chinese label: `纵切叠切算法`
- Default: unchanged (`stack_efficiency`)

The `orders.cut_algorithm` database constraint, frontend type unions, upload settings, order-detail type unions, and controller dispatch must accept this key. Orders created with the existing two keys retain their current processing and display behavior.

## Cut Geometry

The new strategy uses a landscape T0 coordinate system:

- X axis: 2438.4 mm long edge, rendered left to right.
- Y axis: 1219.2 mm short edge, rendered top to bottom.
- First operation: split the T0 along the long edge into full-height vertical lanes. These cuts are the full-height vertical lines in the approved layout.
- Second operation: cross-cut each lane along the 1219.2 mm direction into final parts.

Each lane has an explicit placement rectangle and axis metadata. The engine must not derive one orientation for the machine plan and a different orientation for the layout.

## Material Source Modes

The existing upload choice remains available for the new strategy:

- **T0 Sheet:** ignore T1 inventory; create the required lanes from raw T0 sheets.
- **T1 Stock:** allocate compatible T1 boards before opening T0. A wider compatible T1 source can be ripped once, with the source, rip width, and remainder recorded in the result.

Source selection is deterministic: exact compatible stock first, then the narrowest usable wider stock, then T0. The strategy does not change the inventory rules of the existing algorithms.

## Stacking

The engine groups lanes only when their ordered cross-cut sequence is identical. It records the physical layer count, caps each machine pass at four, and never merges different lane layouts just because their lane dimensions match.

## Result Contract and Rendering

The vertical-rip engine emits the standard `boards`, `t0_plan.t0_sheets`, inventory usage, and summary fields used by the order detail screen. It additionally marks the result as `vertical_rip_stack` and annotates its T0 sheets with `layout_orientation: "landscape_long_axis"`.

`T0SheetCard` receives this orientation as data rather than being wrapped in a CSS rotation. Both the Cutting Layout and Text Cut Plan render the same lanes, part coordinates, stack quantities, and waste regions from that result. For the new algorithm, the Text Cut Plan must render in landscape and contain no compensating `rotate-90` layout transform.

## UI

The upload modal displays three algorithm choices:

1. 叠切效率算法
2. 高效算法
3. 纵切叠切算法

The new choice uses the same cut-start selector and trim input as the stack strategy. The order-detail algorithm badge resolves all three keys and presents the correct localized label and icon.

## Failure Handling

- A part that cannot fit in either orientation is reported in the existing oversized/unplaced result lists rather than silently omitted.
- If no compatible T1 stock exists in inventory-first mode, the engine falls back to T0.
- Unknown or legacy algorithm keys retain the existing safe fallback to Efficient; only the new explicit key dispatches the new engine.

## Verification

Backend tests will prove that a mixed-size fixture creates full-height landscape lanes, preserves the selected T0/T1 source behavior, and limits stacked passes to four. A controller test will prove the new algorithm dispatch and persistence.

Frontend source tests will prove the third upload choice, type support, localized label, and orientation-aware Text Cut Plan rendering. The frontend lint and production build will be run after the targeted tests.
