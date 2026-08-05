# AGENTS.md

This file gives coding agents the current project map and safe commands for this repository.

## Commands

Run commands from the project root unless noted.

### Backend

```bash
python3 -m backend.core.cloud_controller          # process pending orders once
python3 -m backend.core.cloud_controller --poll   # poll Supabase continuously
bash scripts/start_cloud.sh                       # backend-only polling launcher
bash scripts/dev.sh                               # backend polling + frontend dev server
python3 -m compileall backend scripts/setup_schema.py
python3 scripts/setup_schema.py                   # one-time Supabase schema deploy
```

### Frontend

```bash
cd frontend
npm run dev      # http://localhost:3000
npm run build
npm run lint
```

The frontend uses Next.js 16.2.3 and React 19. Prefer local project patterns over older Next.js assumptions.

## Runtime Flow

```
Dashboard / Supabase Storage
      │ upload order Excel, orders.status=pending
      ▼
backend.core.cloud_controller
      ├── cabinet_calculator.process_order()
      │     Excel rows → expanded cabinet parts
      ├── cutting.efficient.run_engine()
      │     default FFD + inventory-first / T0-start cutting
      ├── cutting.stack.run_engine()
      │     stack-efficiency strategy for repeated machine cuts
      ├── cutting.stack.full_sheet_stack.run_engine()
      │     material-optimized Vertical Rip variant
      └── writes cut_result_json, cabinet summary, BOM history back to Supabase
```

`backend.core.cloud_controller` is the only normal backend entry point. It chooses the cutting strategy from the order/upload settings:

- `efficient`: `backend/cutting/efficient/`
- `stack_efficiency`: `backend/cutting/stack/`
- `vertical_rip_stack`: `backend/cutting/stack/vertical_rip.py`
- `full_sheet_stack`: `backend/cutting/stack/full_sheet_stack.py`

## Backend Structure

```
backend/
├── cabinet_calculator.py          # Excel order parser and cabinet part expansion
├── core/
│   └── cloud_controller.py        # Supabase polling, order claim, pipeline, write-back
├── cutting/
│   ├── cutting_engine.py          # compatibility facade for cutting.efficient
│   ├── stack_efficiency_engine.py # compatibility facade for cutting.stack
│   ├── t0_optimizer.py            # compatibility facade for cutting.t0
│   ├── efficient/
│   │   ├── constants.py
│   │   ├── primitives.py
│   │   ├── loaders.py
│   │   ├── demand.py
│   │   ├── packing.py
│   │   ├── validator.py
│   │   └── engine.py
│   ├── stack/
│   │   ├── constants.py
│   │   ├── primitives.py
│   │   ├── strips.py
│   │   ├── recovery.py
│   │   ├── t0_packer.py
│   │   ├── allocation.py
│   │   ├── vertical_rip.py
│   │   ├── full_sheet_stack.py
│   │   └── engine.py
│   └── t0/
│       ├── packer.py
│       ├── recovery.py
│       ├── rip_stack.py           # shared-rip (共同叠切) planner, used by all strategies
│       └── planner.py
├── config/
│   ├── board_config.json
│   ├── board_config_loader.py
│   ├── logger.py
│   ├── settings.py
│   └── supabase_client.py
```

`scripts/setup_schema.py` is the one-time Supabase schema utility. Keep migration/setup scripts in `scripts/`, not `backend/config/`.

`backend/config/schema.sql` is the full current schema (paste into the Supabase
SQL Editor for a fresh project). `backend/config/migrations/*.sql` holds the
incremental changes an already-deployed database needs, applied the same way and
in filename order. `001_inventory_thickness_key.sql` re-keys `inventory` on
`(board_type, color, thickness)` — without it a shop cannot stock 18mm and 15mm
of the same board type at once, which makes mixed-thickness orders unusable.

## Cutting Notes

Board system:

- `T0`: raw sheet, 1219.2 × 2438.4 mm
- `T1`: strips cut from T0 or inventory
- `T2`: final cabinet parts

Dimension terms are intentional:

- `Height`: along the 2438.4 mm axis
- `Width`: along the 1219.2 mm axis

**4″ is 100.6 mm in this codebase, never 101.6.** The nominal 101.6 minus the
1 mm edge band, the same deduction as 608.6 (24″−1) and 303.8 (12″−1). It is
the stretcher (拉条) width and the default toe-kick height, and it lives in
`cabinet_calculator.STRETCHER_DEPTH`, `cutting.stack.constants.STRETCHER_WIDTH`,
and `lib/board_size_presets.STRETCHER_WIDTH`, which must stay in sync. If you
are about to write 101.6 anywhere, you want 100.6.

All three strategies recognise a stretcher by `cut_width`, never by component
name, so any part that should be treated as a stretcher must carry 100.6 in its
width. The `单独板子裁切` sheet has no component column, so
`cabinet_calculator.classify_standalone_board()` flags a row as a stretcher
when *either* dimension is 100.6 and rotates it into the width axis.

Efficient algorithm:

1. `load_parts()` reads expanded parts.
2. `build_strip_demand()` groups parts into strip demand.
3. `apply_inventory()` consumes matching inventory unless T0-start is forced.
4. `cutting.t0.optimize_t0_from_strips()` mixed-packs T0 sheets.
5. `recover_leftover()` creates recoverable T1 strips.
6. `ffd_strip_pack()` packs parts along each strip length.
7. `_validate_cut_result()` checks placement/integrity before write-back.

Stack algorithm:

1. Splits every stretcher out onto dedicated T0 sheets.
2. Normalizes/rotates the remaining parts where valid.
3. Builds repeatable strip patterns and bundles max stack size 4.
4. Allocates matching T1 inventory or T0-derived strips.
5. Packs required T0 sheets; leftover sheet width is waste, not recovery.
6. Emits machine-friendly stack metadata.

Two shop rules the stack strategies (`stack_efficiency` and
`vertical_rip_stack`) enforce, both deliberately trading material yield for
fewer machine inputs and simpler handling:

- **Vertical Rip keeps exact dimensions together.** Its production path does
  not nest a shorter part into a longer lane when that would require a later
  individual end cut. Parts with the same cut width and cut length retain one
  repeated fence sequence, even when mixed-length nesting could save a T0.

- **Full Sheet Stack is the opt-in material-optimized Vertical Rip variant.**
  It is not an Efficient wrapper. In T0-start mode it may rotate an entire
  equal-dimension family and place shorter parts in the cross-width gap of a
  longer lane, but adopts that candidate only when it reduces the physical T0
  count. The added end trims remain explicit in Cut Plan. Inventory-first keeps
  exact T1 matching, and stretcher handling stays identical to Vertical Rip.

- **Stretchers always get their own sheet.** `split_stretchers()` no longer
  returns them to the main layout when there are too few to fill a board — two
  stretchers still open a near-empty T0. A dedicated board rips at one input
  value for the whole sheet; mixed in, each stretcher costs its own 100.6 lane
  and breaks the ×4 pattern. Only over-length stretchers (the ones that skip the
  short-edge trim) stay in the main layout. `stack_stretcher` is now just a
  legacy algorithm name for the same behaviour.
- **No recovery, waste only** (`constants.WIDTH_RESIDUAL_RECOVERY = False`).
  Post-stack width residuals are never ripped into 608.6/303.8 stock. Flip the
  constant to restore it. This does not affect `efficient`, which recovers
  through `cutting.t0.recover_leftover()`.

Two independent stacking concepts, both capped at 4 physical raw sheets:

- **整张叠切** (`t0_sheet_stack`): sheets whose rip widths *and* cross-cut
  contents are identical stay piled for both stages. Red `×N T0 Stacked` badge.
- **共同叠切 / shared rip** (`rip_stack_*`, `shared_rip_widths`): sheets that
  agree only on the *complete ordered* rip-width sequence pile for the one rip
  pass, then separate for their own T1→T2 cross-cuts. Amber
  `Shared rip ×4 · 876.3mm+876.3mm+573.6mm` badge.

**Board thickness partitions cutting.** Every part carries a `thickness`
(default 18.0), and all three strategies partition by **`(color, thickness)`**,
not by colour alone — `parts_by_material` in each engine's `run_engine`. Sheets,
stacks, and inventory rows are never shared across a thickness boundary, so an
18mm carcass and a 15mm drawer box can ride the same order safely.

Thickness resolves per order row: a `Thickness` / `板厚` / `厚度` column in the
order sheet (or in `单独板子裁切`) wins, otherwise the order-level
`board_thickness_mm` setting applies. `cabinet_calculator.normalize_board_thickness`
and `lib/cabinet_structure_settings.normalizeBoardThickness` must stay in sync;
both reject anything outside 3–50mm as a typo and fall back to 18.

When adding code that builds a **group identifier or a stacking context key**,
scope it with `cutting.stack.primitives._material_tag(color, thickness)`, never
the bare colour. `_material_tag` returns the plain colour at 18mm (so
single-thickness orders keep their historical ids) and `"<color>-15mm"`
otherwise. Two partitions of the same colour would otherwise mint the same
`stack_group_id` / `rip_stack_group_id` / `stack_context_key`, and the shop
floor gets told to pile 15mm on top of 18mm. The same rule applies on the
frontend: `boardFingerprint()` leads with thickness, and `buildCutSections()`
carries it in the section key.

All three strategies plan shared rips through `cutting.t0.plan_shared_rip_stacks`,
so the badge means the same thing everywhere. Pile height is counted in physical
raw sheets, so a `t0_sheet_stack=2` entry plus a single sheet reads `×3`, and an
entry already at `×4` has no room left on the saw. Partial-width matches are
rejected by design — they force the operator to separate and re-measure mid-rip.

## Import Policy

The backend currently supports the historical path style because `cloud_controller.py` inserts `backend/` into `sys.path`:

```python
from config.supabase_client import supabase
from cutting.efficient import run_engine
```

Do not reintroduce large monolithic algorithm files. Add new helper code under the relevant domain package:

- efficient FFD/inventory logic → `backend/cutting/efficient/`
- stack-cut logic → `backend/cutting/stack/`
- T0 mixed packing/recovery/planning → `backend/cutting/t0/`

The old `cutting_engine.py`, `stack_efficiency_engine.py`, and `t0_optimizer.py` files are small compatibility facades only.

## Frontend Structure

```
frontend/src/
├── app/                              # Next.js App Router pages and API routes
│   ├── page.tsx                      # landing / dashboard
│   ├── login/                        # auth gate
│   ├── orders/                       # orders list
│   ├── order/[id]/                   # order detail (delegates to features/orders/detail)
│   ├── inventory/                    # T0/T1 stock + transactions
│   ├── standard-cabinets/            # cabinet catalog browser (reads cabinet_catalog_data.json)
│   ├── config/                       # board specs, box_colors registry CRUD, runtime config
│   ├── bom-analytics/                # BOM history aggregation
│   ├── cut-stats/                    # cut performance stats
│   └── api/
│       ├── cabinets/resolve/         # ABC Item → dimension resolver
│       └── sync-board-config/        # push board_config.json to Supabase
├── features/orders/
│   ├── components/
│   │   └── CutSettingsModal.tsx      # shared cut-strategy modal (used in upload + detail)
│   └── detail/
│       ├── OrderDetailPage.tsx       # main order detail container
│       └── components/               # board tiles, machine cut plan, recovery cards,
│                                     # cut plan table, reconciliation, modals, copy/print helpers
├── components/
│   ├── CabinetViewer.tsx             # 3D cabinet preview
│   └── layout/                       # Shell, Sidebar, Topbar
└── lib/
    ├── supabase.ts                   # Supabase client
    ├── i18n.tsx                      # useLanguage() / translations (en/zh/es)
    ├── order_actions.ts              # order CRUD / cut-result mutations
    ├── inventory_movements.ts        # inventory delta queries
    ├── cabinet_catalog.ts            # ABC Item dimension resolver (frontend-only)
    ├── cabinet_catalog_data.json     # ~200 SKU catalog (frontend-only, ~600KB)
    ├── box_colors.ts                 # box color queries
    ├── material_options.ts           # material options queries
    └── board_size_presets.ts         # T1 strip width presets
```

Use `useLanguage()` for UI text. Keep order-detail-specific UI inside `features/orders/detail/`, and reusable order modals/widgets inside `features/orders/components/`. The cabinet catalog is currently a frontend-only JSON; Supabase has no cabinet master data table yet.
