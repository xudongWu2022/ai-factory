# Three Cutting Algorithms HTML Comparison Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Generate and verify an interactive in-conversation HTML fragment that compares real `efficient`, `stack_efficiency`, and `vertical_rip_stack` outputs for one fixed 26-part dataset.

**Architecture:** A temporary Python harness writes identical parts/inventory workbooks, runs all three production engines, validates part accounting, and reduces their JSON results into one visualization payload. A self-contained HTML fragment embeds that payload, normalizes the three result contracts into proportional SVG T0 diagrams, and synchronizes one Overall/T0→T1/T1→T2 control across all three facets.

**Tech Stack:** Python 3, pandas/openpyxl, production cutting engines, HTML/CSS/JavaScript, inline SVG, bundled visualization renderer.

## Global Constraints

- Do not modify frontend or backend business code.
- Use one color, `force_t0_start=true`, 5 mm trim, 5 mm saw kerf, and T0-only inventory.
- Use the fixed four-family, 26-part dataset from the approved design.
- Display real engine output; never substitute manually invented layouts or metrics.
- Use one comparable part-only utilization formula for all algorithms.
- Write only an HTML fragment to the thread-scoped visualization directory.
- Use inline data and theme variables; make no network requests.
- Support both 736 px and 320 px widths.

---

## File Structure

- Create temporarily: `/private/tmp/three_cut_comparison_harness.py` — build fixtures, run engines, validate accounting, and emit reduced JSON.
- Create temporarily: `/private/tmp/three-cut-comparison-results.json` — reduced real-engine payload consumed while authoring the fragment.
- Create: `/Users/abcabinet/.codex/visualizations/2026/07/28/019faa08-615a-7ac0-a0ad-30cdee4f38c1/three-cut-algorithm-comparison.html` — final inline visualization fragment.

### Task 1: Generate and validate real engine outputs

**Files:**
- Create temporarily: `/private/tmp/three_cut_comparison_harness.py`
- Create temporarily: `/private/tmp/three-cut-comparison-results.json`

**Interfaces:**
- Consumes: production `run_engine` functions and the approved 26-part fixture.
- Produces: one JSON object with `dataset` and ordered `algorithms` entries. Each algorithm entry contains `key`, `label`, `summary`, `boards`, `sheets`, and `recovered`.

- [ ] **Step 1: Write the harness with the exact fixture**

Create 4 parts named `SIDE-01..04` at 1800.0×569.6, 8 parts named
`SHELF-01..08` at 1064.8×285.8, 2 parts named `BACK-01..02` at
531.4×990.6, and 12 parts named `STRETCHER-01..12` at 600.0×101.6. Set
`qty=1`, `color="WhiteBirch"`, and matching component names. Write them to
`parts.xlsx`; write one T0 inventory row with quantity 999 to `inventory.xlsx`.

- [ ] **Step 2: Run all three production engines**

Run these calls inside one temporary directory while capturing their console
output:

```python
efficient.run_engine(parts_path, inventory_path, efficient_output,
                     force_t0_start=True)
stack.run_engine(parts_path, inventory_path, stack_output,
                 force_t0_start=True, trim_loss_mm=5)
vertical.run_engine(parts_path, inventory_path, vertical_output,
                    force_t0_start=True, trim_loss_mm=5)
```

- [ ] **Step 3: Assert complete accounting and stack caps**

For each result, construct the placed-ID multiset from `boards[*].parts` and
explicit issue-ID multiset from `issues.unmatched_parts` plus
`issues.oversized_parts`. Assert their union equals the 26 required unique IDs,
with no duplicate. Assert every board `stack_layers` and sheet
`t0_sheet_stack` is within 1..4.

- [ ] **Step 4: Compute comparable metrics and reduce the payload**

Compute physical T0 sheets as `sum(sheet.get("t0_sheet_stack", 1))`. Compute
part-only utilization as the sum of unique placed `cut_length * cut_width`
divided by `physical_t0 * 1219.2 * 2438.4`. Compute strongest stack from sheet
and board metadata. Keep only geometry, placement, family, stack, orientation,
recovery, and metric fields needed by the fragment.

- [ ] **Step 5: Run the harness and inspect differentiators**

Run:

```bash
PYTHONPATH=backend python3 /private/tmp/three_cut_comparison_harness.py
```

Expected: exit 0, three valid result entries, 26 accounted parts per engine,
and at least three approved differentiators present. If fewer than three appear,
adjust only family quantities while preserving all four families and rerun.

### Task 2: Build the interactive comparison fragment

**Files:**
- Create: `/Users/abcabinet/.codex/visualizations/2026/07/28/019faa08-615a-7ac0-a0ad-30cdee4f38c1/three-cut-algorithm-comparison.html`

**Interfaces:**
- Consumes: the reduced JSON produced by Task 1.
- Produces: an HTML fragment rooted at `#three-cut-algorithm-comparison` with a synchronized `data-phase` state of `overall`, `rip`, or `crosscut`.

- [ ] **Step 1: Add the shared input and synchronized phase control**

Render the four family swatches with quantity and dimensions, followed by three
native buttons labelled `总览`, `T0 → T1`, and `T1 → T2`. Each click sets
`aria-pressed`, updates the root `data-phase`, changes the selected-state line,
and rerenders all facets.

- [ ] **Step 2: Render three simultaneous algorithm facets**

Render facets in this fixed order: Efficient, Stack Efficiency, Vertical Rip
Stack. Each facet shows one compact metric line with physical T0, templates,
strongest stack, part-only utilization, and recovered T1 count. Do not put
algorithms behind tabs.

- [ ] **Step 3: Normalize and draw proportional SVG sheet diagrams**

For each emitted T0 sheet, derive the axes from `layout_orientation`; draw a
proportional sheet outline, strip/lane boundaries, representative part
rectangles, waste/remainder, recovered strips, and `×N` stack label. Match
boards to sheets by `t0_sheet_id` and to lanes by `t0_strip_position`; use the
representative layer when several stacked boards share a position.

- [ ] **Step 4: Implement phase emphasis**

In `overall`, show all geometry at normal opacity. In `rip`, emphasize lane
boundaries, orientation labels, stack multiplicity, and recovery while muting
part fills. In `crosscut`, emphasize part boundaries and board stack groups
while muting waste/recovery regions. Keep the geometry unchanged across phases.

- [ ] **Step 5: Add responsive and accessible behavior**

Use a three-column grid above 700 px and one column below it. Use semantic
buttons, visible focus behavior supplied by the host, SVG `role="img"`, and a
concise `aria-label` for each sheet containing orientation, stack, lane, part,
remainder, and recovery information. Use only host theme variables and
`--viz-series-1` through `--viz-series-4` for the four part families.

### Task 3: Verify runtime, layout, and fidelity

**Files:**
- Verify: `/Users/abcabinet/.codex/visualizations/2026/07/28/019faa08-615a-7ac0-a0ad-30cdee4f38c1/three-cut-algorithm-comparison.html`

**Interfaces:**
- Consumes: final fragment and Task 1 validation output.
- Produces: a runtime-clean, visually inspected inline comparison.

- [ ] **Step 1: Run backend compilation**

Run:

```bash
python3 -m compileall -q backend
```

Expected: exit 0 with no compiler errors.

- [ ] **Step 2: Read the fragment back and perform static checks**

Search for literal escaped markup (`\\"`, `\\n`), `fetch`, XHR, WebSocket,
`document.currentScript`, missing root selectors, and hardcoded light/dark
colors. Expected: none present.

- [ ] **Step 3: Render the fragment**

Run:

```bash
python3 /Users/abcabinet/.codex/plugins/cache/openai-bundled/visualize/1.0.15/skills/visualize/scripts/render.py \
  /Users/abcabinet/.codex/visualizations/2026/07/28/019faa08-615a-7ac0-a0ad-30cdee4f38c1/three-cut-algorithm-comparison.html \
  /private/tmp/three-cut-algorithm-comparison-preview.html
```

Expected: a standalone preview document is produced without renderer errors.

- [ ] **Step 4: Inspect desktop and narrow layouts**

Open the rendered preview, exercise all three phase buttons, inspect at roughly
736 px and 320 px, and verify that no labels overlap, no horizontal scrollbar
appears, all three algorithms remain visible, and the primary interaction
updates every facet.

- [ ] **Step 5: Cross-check visible values against reduced JSON**

Confirm physical sheet counts, template counts, strongest stacks, comparable
utilization, recovered quantities, orientation labels, and dedicated stretcher
sheets match the Task 1 payload exactly.
