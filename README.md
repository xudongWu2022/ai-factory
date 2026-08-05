<p align="center">
  <img src="./assets/readme/hero.svg" width="100%"
       alt="AI Factory — turns a cabinet order spreadsheet into a machine-ready cut plan. One T0 sheet planned into three rip lanes of 876.3, 876.3 and 573.6 mm, with a shared-rip ×4 badge.">
</p>

A cabinet shop receives an order as a spreadsheet. Someone still has to decide which
raw sheets to open, where to rip them, which offcuts are worth keeping, and in what
order to feed the panel saw. **AI Factory makes that decision.** An order is uploaded
from the browser; a Python service running on a machine in the shop picks it up and
writes back a complete, validated cut plan — boards, rip sequences, cross-cut
positions, stack groupings, inventory movements and BOM history.

<p align="center">
  <img src="./assets/readme/section-what.svg" width="100%" alt="01 — What it does">
</p>

- **Expands the order into panels.** `cabinet_calculator` reads the customer workbook,
  resolves each row's `ABC Item` through the `cabinet_item_rules` table, and expands the
  cabinet into individual panels — sides, backs, shelves, stretchers, toe kicks. A
  `单独板子裁切` sheet lets the shop add loose panels that belong to no cabinet.
- **Plans the cuts.** A cutting strategy decides how many raw sheets to open, the rip
  width sequence for each one, and where every cross-cut falls along the resulting strips.
- **Spends inventory before it opens a sheet.** Matching T1 strips already in stock are
  consumed first, unless the order explicitly forces a T0 start.
- **Groups sheets for the machine, not just for yield.** Identical sheets are piled and
  cut once; sheets that merely agree on their rip sequence are piled for the rip pass and
  separated afterwards. Pile height is capped at 4 physical sheets.
- **Validates before it writes.** Every placement is re-checked for overlap, over-length
  parts and sheet integrity before the result reaches Supabase.

### The board system

<p align="center">
  <img src="./assets/readme/board-system.svg" width="100%"
       alt="T0 raw sheet 1219.2 by 2438.4 mm, ripped to width into T1 strips of 608.6, 303.8 and 264.8 mm, then cross-cut into T2 parts of 1064.8, 876.3, 722.0 and 573.6 mm.">
</p>

| Stage | Meaning | Size |
| --- | --- | --- |
| **T0** | raw sheet as delivered | `1219.2 × 2438.4 mm` |
| **T1** | strip ripped to width, still full length | width varies, e.g. `608.6` / `303.8` / `100.6` |
| **T2** | finished cabinet panel | cross-cut to final length |

Two dimension terms are used consistently and are **not** interchangeable:

- **`Height`** runs along the `2438.4 mm` axis.
- **`Width`** runs along the `1219.2 mm` axis.

> [!IMPORTANT]
> **4″ is `100.6 mm` in this codebase — never `101.6`.** It is the nominal 101.6 minus
> the 1 mm edge band, the same deduction that produces `608.6` (24″−1) and `303.8`
> (12″−1). It is the stretcher (拉条) width and the default toe-kick height, and every
> strategy recognises a stretcher by its cut width rather than by component name.
> The constant lives in `cabinet_calculator.STRETCHER_DEPTH`,
> `cutting.stack.constants.STRETCHER_WIDTH` and `lib/board_size_presets.STRETCHER_WIDTH`,
> which must stay in sync.

<p align="center">
  <img src="./assets/readme/section-how.svg" width="100%" alt="02 — How it works">
</p>

<p align="center">
  <img src="./assets/readme/pipeline.svg" width="100%"
       alt="The browser uploads an order to Supabase with status pending. The local Python cloud_controller polls, claims the order, runs cabinet_calculator, applies a cutting strategy, validates, and writes the result back. The browser then reads the finished cut plan.">
</p>

`backend.core.cloud_controller` is the only normal backend entry point. It claims one
pending order at a time, runs the pipeline, and writes the result back. Nothing but
Supabase is reachable from the browser — the optimizer stays on the shop's own machine.

### Cutting strategies

The strategy is chosen per order, in the upload dialog or on the order detail page.

| Strategy | Entry point | What it optimizes |
| --- | --- | --- |
| `efficient` | `cutting.efficient.run_engine()` | Material yield. FFD strip packing, inventory-first, and offcut recovery into standard widths. |
| `stack_efficiency` | `cutting.stack.run_engine()` | Machine time. Repeatable strip patterns bundled up to ×4; width residuals become waste rather than recovered stock. |
| `vertical_rip_stack` | `cutting.stack.vertical_rip.run_engine()` | Handling simplicity. Keeps parts of identical cut width *and* length in one repeated fence sequence, so no later individual end cut is needed. |
| `full_sheet_stack` | `cutting.stack.full_sheet_stack.run_engine()` | Opt-in material-optimized Vertical Rip. May rotate a whole equal-dimension family and nest shorter parts into a longer lane's cross-width gap — but only when that removes a physical T0. |

The stack strategies deliberately trade yield for fewer machine inputs. A dedicated
stretcher sheet rips at one fence value for the whole board; mixed into the main layout,
every stretcher costs its own `100.6` lane and breaks the ×4 pattern — so
`split_stretchers()` gives them their own sheet even when there are only two of them.

### Two independent stacking concepts

Both are capped at 4 physical raw sheets, and both are planned through
`cutting.t0.plan_shared_rip_stacks`, so the badge means the same thing in every strategy.

| Concept | Field | Meaning | Badge |
| --- | --- | --- | --- |
| **整张叠切** | `t0_sheet_stack` | Rip widths **and** cross-cut contents are identical — the pile stays together for both stages. | red `×N T0 Stacked` |
| **共同叠切** (shared rip) | `rip_stack_*`, `shared_rip_widths` | Only the *complete ordered* rip-width sequence matches — the pile is ripped together, then separates for its own T1→T2 cross-cuts. | amber `Shared rip ×4 · 876.3mm+876.3mm+573.6mm` |

Partial-width matches are rejected on purpose: they force the operator to separate and
re-measure mid-rip.

### Board thickness partitions everything

Every part carries a `thickness` (default `18.0`), and every strategy partitions by
**`(color, thickness)`** — never by colour alone. Sheets, stacks and inventory rows are
never shared across a thickness boundary, so an 18 mm carcass and a 15 mm drawer box can
ride the same order safely. Thickness resolves per order row: a `Thickness` / `板厚` /
`厚度` column wins, otherwise the order-level `board_thickness_mm` setting applies.
Anything outside 3–50 mm is treated as a typo and falls back to 18.

<p align="center">
  <img src="./assets/readme/section-start.svg" width="100%" alt="03 — Quick start">
</p>

You need Python 3, Node 20+ (Next.js 16), and a Supabase project.

```bash
# 1. backend dependencies
python3 -m venv venv
source venv/bin/activate
pip install -r backend/requirements.txt

# 2. environment
cp .env.example .env      # then fill in the Supabase keys

# 3. one-time Supabase schema deploy
python3 scripts/setup_schema.py

# 4. backend polling + frontend dev server
bash scripts/dev.sh       # http://localhost:3000
```

Other entry points:

```bash
bash scripts/start_cloud.sh                       # backend polling only
python3 -m backend.core.cloud_controller          # process pending orders once, then exit
python3 -m backend.core.cloud_controller --poll   # poll Supabase continuously
```

Frontend on its own:

```bash
cd frontend
npm install
npm run dev      # http://localhost:3000
npm run build
npm run lint
```

The frontend is Next.js 16.2.3 with React 19 — prefer the patterns already in the
repository over older Next.js assumptions.

<p align="center">
  <img src="./assets/readme/section-reference.svg" width="100%" alt="04 — Reference">
</p>

### Repository layout

```
ai-factory/
├── backend/
│   ├── cabinet_calculator.py            # Excel order parser, cabinet → panel expansion
│   ├── core/cloud_controller.py         # poll, claim, run pipeline, write back
│   ├── cutting/
│   │   ├── efficient/                   # FFD + inventory-first + recovery
│   │   ├── stack/                       # stack strategies (incl. vertical_rip, full_sheet_stack)
│   │   ├── t0/                          # T0 mixed packing, recovery, shared-rip planning
│   │   ├── cutting_engine.py            # compatibility facade → cutting.efficient
│   │   ├── stack_efficiency_engine.py   # compatibility facade → cutting.stack
│   │   └── t0_optimizer.py              # compatibility facade → cutting.t0
│   ├── config/                          # Supabase client, board config, logging, settings
│   │   ├── schema.sql                   # full current schema, for a fresh project
│   │   └── migrations/*.sql             # incremental changes for a deployed database
│   └── tests/
├── frontend/src/
│   ├── app/                             # Next.js App Router: orders, inventory, config,
│   │                                    #   standard-cabinets, bom-analytics, cut-stats
│   ├── features/orders/                 # upload modal + order detail UI
│   ├── components/                      # CabinetViewer 3D preview, layout shell
│   └── lib/                             # Supabase client, i18n (en/zh/es), catalog, presets
├── scripts/
│   ├── dev.sh                           # backend polling + frontend dev server
│   ├── start_cloud.sh                   # backend polling only
│   ├── setup_schema.py                  # one-time Supabase schema deploy
│   └── bench_cut.py                     # replay historical orders across strategy variants
├── assets/readme/                       # README visuals
└── docs/
```

> `backend/config/migrations/001_inventory_thickness_key.sql` re-keys `inventory` on
> `(board_type, color, thickness)`. Without it a shop cannot stock 18 mm and 15 mm of the
> same board type at once, which makes mixed-thickness orders unusable. Apply migrations
> in filename order.

### Environment variables

Copy `.env.example` to `.env`. Required:

| Variable | Used by | Purpose |
| --- | --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | frontend | Supabase project URL |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | frontend | anon key |
| `SUPABASE_SERVICE_KEY` | backend | service-role key |

Optional, all with defaults:

| Variable | Default | Purpose |
| --- | --- | --- |
| `POLL_INTERVAL_SECONDS` | `30` | backend poll interval |
| `PANEL_THICKNESS` | `18` | default panel thickness, mm |
| `TRIM_LOSS` | `5` | trim allowance, mm |
| `SAW_KERF` | `5` | saw kerf, mm |
| `DEFAULT_BOX_COLOR` | `WhiteBirch` | fallback when the order has no Box Color |

Sheet geometry, recovery widths and standard strip widths live in
`backend/config/board_config.json` — edit that file rather than the code.

### Supabase tables

| Table | Purpose |
| --- | --- |
| `orders` | order queue: `status`, `cut_result_json`, `cabinets_summary`, `utilization` |
| `bom_history` | per-order BOM aggregation — sheet usage, utilization, waste |
| `inventory` | live T0/T1 stock, keyed on `(board_type, color, thickness)` |
| `inventory_transactions` | audit trail of every consumption, recovery and undo |
| `box_colors` | box colour registry (WhiteBirch, WhiteMelamine, …) |
| `material_options` | material types (MDF, Plywood, SolidWood) |
| `board_specs` | T0 / T1 specification templates |
| `cabinet_item_rules` | ABC Item resolution rules |

The cabinet catalog itself is still frontend-only JSON
(`frontend/src/lib/cabinet_catalog_data.json`, ~200 SKUs); Supabase has no cabinet master
data table yet.

### Verification

```bash
# Python compiles
python3 -m compileall backend scripts/setup_schema.py

# backend test suite (needs pytest: pip install pytest)
python3 -m pytest backend/tests

# subpackage import smoke test
python3 - <<'PY'
import sys; sys.path.insert(0, "backend")
from cutting.efficient import run_engine as efficient
from cutting.stack import run_engine as stack
from cutting.t0 import optimize_t0_from_strips
print(efficient.__name__, stack.__name__, optimize_t0_from_strips.__name__)
PY

# frontend
cd frontend && npm run build
```

`scripts/bench_cut.py` replays cached historical orders across strategy variants and
reports distributions rather than a single number — use it when changing a packer:

```bash
python3 scripts/bench_cut.py --pull 30   # cache 30 historical orders
python3 scripts/bench_cut.py             # run every cached order
```

### Further reading

- [`AGENTS.md`](AGENTS.md) — project map, commands, and the invariants a coding agent
  must not break.
- [`CABINET_CUTTING_SPEC.md`](CABINET_CUTTING_SPEC.md) — the cabinet construction and
  cutting specification the calculator implements.
