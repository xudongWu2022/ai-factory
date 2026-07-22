# Vertical Rip Stack Algorithm Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (- [ ]) syntax for tracking.

**Goal:** Add vertical_rip_stack as a third selectable cutting strategy that uses long-axis landscape lanes and produces matching Cutting Layout and Text Cut Plan views.

**Architecture:** A new backend module under backend/cutting/stack emits the established result contract with layout_orientation: "landscape_long_axis". The controller dispatches the third persisted key. The frontend uses that orientation in the shared T0 renderer; the layout and Text Cut Plan therefore use identical lane and part data rather than a display-only rotation.

**Tech Stack:** Python 3, pandas, Supabase SQL, Next.js 16.2.3, React 19, TypeScript, pytest, and Node source-regression scripts.

## Global Constraints

- Persist exactly "vertical_rip_stack"; preserve default "stack_efficiency" and current Efficient and Stack Efficiency behavior.
- Support both existing source modes: t0_start ignores T1 stock; inventory_first chooses compatible T1 stock before T0.
- Landscape geometry is fixed: X = 2438.4 mm and Y = 1219.2 mm. The first cut creates full-height vertical lanes; the second cut divides a lane along Y.
- Stack only equal ordered cross-cut patterns and split physical passes at four layers.
- The vertical-rip Text Cut Plan must not apply a CSS -rotate-90 workaround.
- Keep stack-cut code under backend/cutting/stack and localize all frontend strings through useLanguage().
- Do not stage or modify the pre-existing untracked outputs/stack_x4_text_cut_plan_demo.html.

---

## File Map

| File | Responsibility |
|---|---|
| backend/cutting/stack/vertical_rip.py | Pure lane construction, source selection, packing, contract generation, and JSON output. |
| backend/tests/test_vertical_rip_stack.py | Geometry, source choice, stack cap, and standard-result coverage. |
| backend/tests/test_cloud_controller_vertical_rip.py | Controller dispatch and persistence coverage. |
| backend/core/cloud_controller.py | Third-key dispatch and trim persistence. |
| backend/config/schema.sql | Third algorithm database constraint for new and deployed databases. |
| frontend/src/lib/order_actions.ts | Shared CutAlgorithm type. |
| frontend/src/features/orders/components/CutSettingsModal.tsx | Third upload choice and trim behavior. |
| frontend/src/app/orders/page.tsx | List label and icon. |
| frontend/src/features/orders/detail/OrderDetailPage.tsx | Detail label, icon, and sheet orientation forwarding. |
| frontend/src/features/orders/detail/components/types.ts | Third-key and orientation types. |
| frontend/src/features/orders/detail/components/T0SheetCard.tsx | Shared portrait/landscape T0 rendering. |
| frontend/src/features/orders/detail/components/CutPlanTable.tsx | Axis-aware Text Cut Plan content and card orientation. |
| frontend/src/lib/i18n.tsx | Three localized labels. |
| frontend/scripts/test-vertical-rip-settings.mjs | Regression check for selection and labels. |
| frontend/scripts/test-vertical-rip-layout.mjs | Regression check for landscape rendering and no rotation. |

### Task 1: Build the pure vertical-rip lane model

**Files:**
- Create: backend/cutting/stack/vertical_rip.py
- Create: backend/tests/test_vertical_rip_stack.py

**Interfaces:**
- Produces build_vertical_lanes(parts, color, trim_loss), allocate_vertical_lanes(lanes, inventory, force_t0_start), pack_vertical_t0_lanes(lanes, trim_loss), and stack_identical_vertical_sheets(sheets, max_stack).
- A lane contains lane_width, strip_width, parts, pattern_key, usable_cross_length, used_cross_length, source, source_board_type, and t0_strip_position.
- A T0 sheet contains layout_orientation: "landscape_long_axis", x_axis_mm: 2438.4, y_axis_mm: 1219.2, lanes, remaining_x, and t0_sheet_stack.

- [ ] **Step 1: Write the failing lane tests**

Create backend/tests/test_vertical_rip_stack.py:

~~~
from cutting.stack.vertical_rip import (
    allocate_vertical_lanes,
    build_vertical_lanes,
    pack_vertical_t0_lanes,
    stack_identical_vertical_sheets,
)


def part(part_id: str, length: float, width: float) -> dict:
    return {
        "part_id": part_id,
        "component": "Adjustable Shelf",
        "cut_length": length,
        "cut_width": width,
        "Height": length,
        "Width": width,
        "color": "WhiteBirch",
    }


def test_vertical_lanes_use_length_on_the_landscape_x_axis():
    lanes, oversized = build_vertical_lanes([
        part("A", 722.0, 569.6),
        part("B", 722.0, 569.6),
        part("C", 573.6, 285.8),
    ], "WhiteBirch", trim_loss=0)

    assert oversized == []
    assert [(lane["lane_width"], [p["part_id"] for p in lane["parts"]]) for lane in lanes] == [
        (722.0, ["A", "B"]),
        (573.6, ["C"]),
    ]
    assert lanes[0]["used_cross_length"] == 1139.2
    assert lanes[0]["usable_cross_length"] == 1219.2


def test_inventory_first_uses_exact_t1_and_t0_start_skips_it():
    lanes, _ = build_vertical_lanes([part("A", 722.0, 569.6)], "WhiteBirch", trim_loss=0)
    inventory = {"T1-722x1219.2": {"Width": 722.0, "Height": 1219.2, "qty": 1}}

    inventory_lanes, t0_lanes, used = allocate_vertical_lanes(lanes, inventory, force_t0_start=False)
    assert [lane["source"] for lane in inventory_lanes] == ["inventory"]
    assert t0_lanes == []
    assert used == {"T1-722x1219.2": 1}

    inventory_lanes, t0_lanes, used = allocate_vertical_lanes(lanes, inventory, force_t0_start=True)
    assert inventory_lanes == []
    assert [lane["source"] for lane in t0_lanes] == ["T0"]
    assert used == {}


def test_identical_landscape_sheets_stack_in_passes_of_four():
    one_lane, _ = build_vertical_lanes([part("A", 1300.0, 569.6)], "WhiteBirch", trim_loss=0)
    sheets = pack_vertical_t0_lanes(one_lane * 5, trim_loss=0)
    stacked = stack_identical_vertical_sheets(sheets, max_stack=4)

    assert [sheet["t0_sheet_stack"] for sheet in stacked] == [4, 1]
    assert all(sheet["layout_orientation"] == "landscape_long_axis" for sheet in stacked)
~~~

- [ ] **Step 2: Run the tests and verify red**

Run: python3 -m pytest backend/tests/test_vertical_rip_stack.py -q

Expected: collection fails with ModuleNotFoundError for cutting.stack.vertical_rip.

- [ ] **Step 3: Implement the minimum lane model**

Create backend/cutting/stack/vertical_rip.py. Import BOARD_HEIGHT, T0_WIDTH, SAW_KERF, and MAX_STACK from .constants and _r1 from .primitives. Use this implementation structure:

~~~
LANDSCAPE_ORIENTATION = "landscape_long_axis"


def build_vertical_lanes(parts: list[dict], color: str, trim_loss: float) -> tuple[list[dict], list[dict]]:
    usable_cross_length = T0_WIDTH - 2 * trim_loss
    by_lane_width: dict[float, list[dict]] = defaultdict(list)
    oversized: list[dict] = []
    for part in parts:
        lane_width = _r1(part["cut_length"])
        cross_length = _r1(part["cut_width"])
        if lane_width > BOARD_HEIGHT or cross_length > usable_cross_length:
            oversized.append(part)
        else:
            by_lane_width[lane_width].append(part)

    lanes: list[dict] = []
    for lane_width in sorted(by_lane_width, reverse=True):
        current, used = [], 0.0
        for part in sorted(by_lane_width[lane_width], key=lambda item: (-_r1(item["cut_width"]), item["part_id"])):
            needed = _r1(part["cut_width"]) + (SAW_KERF if current else 0.0)
            if current and used + needed > usable_cross_length + 1e-6:
                lanes.append(_vertical_lane(lane_width, current, color, usable_cross_length))
                current, used, needed = [], 0.0, _r1(part["cut_width"])
            current.append(part)
            used += needed
        if current:
            lanes.append(_vertical_lane(lane_width, current, color, usable_cross_length))
    return lanes, oversized
~~~

Implement _vertical_lane with a pattern_key that includes lane_width and the ordered cut_width sequence. allocate_vertical_lanes must choose exact (Width == lane_width and Height >= 1219.2) T1 first, then the narrowest larger Width, stamping rip_from and rip_leftover for wider stock. pack_vertical_t0_lanes must consume lane_width + saw kerf across 2438.4, set t0_strip_position, and begin another sheet when necessary. stack_identical_vertical_sheets must use the ordered pattern_key list as its signature and chunk at max_stack.

- [ ] **Step 4: Run the tests and verify green**

Run: python3 -m pytest backend/tests/test_vertical_rip_stack.py -q

Expected: 3 passed.

- [ ] **Step 5: Commit the isolated lane model**

~~~
git add backend/cutting/stack/vertical_rip.py backend/tests/test_vertical_rip_stack.py
git commit -m "feat: add vertical rip lane planner"
~~~

### Task 2: Emit the standard result contract and dispatch the strategy

**Files:**
- Modify: backend/cutting/stack/vertical_rip.py
- Modify: backend/core/cloud_controller.py:335-401 and 449-456
- Modify: backend/config/schema.sql:84 and 120-129
- Modify: backend/tests/test_vertical_rip_stack.py
- Create: backend/tests/test_cloud_controller_vertical_rip.py

**Interfaces:**
- Adds run_engine(parts_path, inventory_path=None, output_path="output/cut_result.json", cabinet_breakdown=None, force_t0_start=False, trim_loss_mm=5).
- Returns the normal boards, summary, issues, t0_plan, inventory-use, and cabinet-breakdown keys; root and summary cut_algorithm are "vertical_rip_stack".
- Every T0 sheet and resulting board has layout_orientation: "landscape_long_axis".

- [ ] **Step 1: Add failing result-contract and controller tests**

Append to backend/tests/test_vertical_rip_stack.py:

~~~
def test_vertical_result_keeps_the_standard_sheet_and_board_contract(tmp_path, monkeypatch):
    import cutting.stack.vertical_rip as vertical_rip

    monkeypatch.setattr(vertical_rip, "load_parts", lambda _path: ([part("A", 722.0, 569.6)], []))
    monkeypatch.setattr(vertical_rip, "load_inventory", lambda _path: {
        "WhiteBirch": {"T0-1219.2x2438.4": {"Width": 1219.2, "Height": 2438.4, "qty": 5}}
    })

    result = vertical_rip.run_engine(
        str(tmp_path / "parts.xlsx"),
        output_path=str(tmp_path / "result.json"),
        force_t0_start=True,
    )

    assert result["cut_algorithm"] == "vertical_rip_stack"
    assert result["summary"]["cut_algorithm"] == "vertical_rip_stack"
    assert result["t0_plan"]["t0_sheets"][0]["layout_orientation"] == "landscape_long_axis"
    assert result["boards"][0]["layout_orientation"] == "landscape_long_axis"
~~~

Create backend/tests/test_cloud_controller_vertical_rip.py using the existing fake Supabase/query harness from test_cloud_controller_structure.py. Monkeypatch cutting.stack.vertical_rip.run_engine to record keyword arguments and return the minimum valid result. Process an order with cut_algorithm "vertical_rip_stack", cut_mode "inventory_first", and trim_loss_mm 5. Assert force_t0_start is False, trim_loss_mm is 5, and the completed order payload persists both values.

- [ ] **Step 2: Run the tests and verify red**

Run: python3 -m pytest backend/tests/test_vertical_rip_stack.py backend/tests/test_cloud_controller_vertical_rip.py -q

Expected: run_engine is missing and the controller falls into the existing Efficient branch.

- [ ] **Step 3: Implement the result generator, dispatch, and schema migration**

Implement run_engine by using load_parts, load_inventory, _validate_cut_result, and the established summary field names from backend/cutting/stack/engine.py. Convert every lane into a normal board with board_id, board, board_type, board_size, strip_width, parts, trim_loss, saw_kerf, usable_length, waste, parts_total_area, board_area, source, t0_sheet_id, t0_strip_position, stack_group_id, stack_size, stack_layer, and layout_orientation.

Each T0 plan sheet must include:

~~~
{
    "sheet_id": sheet_id,
    "color": color,
    "t0_size": f"{BOARD_HEIGHT} × {T0_WIDTH}",
    "layout_orientation": LANDSCAPE_ORIENTATION,
    "x_axis_mm": BOARD_HEIGHT,
    "y_axis_mm": T0_WIDTH,
    "t0_sheet_stack": stack_count,
    "trim_loss": trim_loss,
    "lanes": sheet["lanes"],
    "strips": sheet["lanes"],
    "remaining_width": sheet["remaining_x"],
    "waste_width": sheet["remaining_x"],
    "recovered_strips": [],
}
~~~

Call _validate_cut_result before writing JSON. Oversize parts go to issues["oversized_parts"] and count toward total_parts_unmatched.

In cloud_controller.py insert this explicit branch before the current stack branch:

~~~
elif cut_algorithm == "vertical_rip_stack":
    print(f"  🟪 Algorithm: Vertical Rip Stack (trim={trim_loss_mm:g}mm)")
    from cutting.stack.vertical_rip import run_engine as run_vertical_rip_engine
    result = run_vertical_rip_engine(
        parts_path=parts_path,
        output_path=cut_result_path,
        cabinet_breakdown=cabinet_breakdown,
        force_t0_start=force_t0_start,
        trim_loss_mm=trim_loss_mm,
    )
~~~

Replace both stack-only trim checks with membership in {"stack_efficiency", "vertical_rip_stack"}.

In schema.sql allow all three values in the CREATE TABLE check. Replace the current conditional creation of orders_cut_algorithm_check with this safe deployed-schema migration:

~~~
ALTER TABLE orders DROP CONSTRAINT IF EXISTS orders_cut_algorithm_check;
ALTER TABLE orders
  ADD CONSTRAINT orders_cut_algorithm_check
  CHECK (cut_algorithm IN ('efficient', 'stack_efficiency', 'vertical_rip_stack'));
~~~

- [ ] **Step 4: Run backend verification**

Run: python3 -m pytest backend/tests/test_vertical_rip_stack.py backend/tests/test_cloud_controller_vertical_rip.py backend/tests/test_cloud_controller_structure.py -q && python3 -m compileall backend

Expected: all selected pytest cases pass and compileall exits 0.

- [ ] **Step 5: Commit backend integration**

~~~
git add backend/cutting/stack/vertical_rip.py backend/core/cloud_controller.py backend/config/schema.sql backend/tests/test_vertical_rip_stack.py backend/tests/test_cloud_controller_vertical_rip.py
git commit -m "feat: dispatch vertical rip stack cutting"
~~~

### Task 3: Add the upload choice, persisted type support, and labels

**Files:**
- Modify: frontend/src/lib/order_actions.ts:14-32
- Modify: frontend/src/features/orders/components/CutSettingsModal.tsx:4,40-45,118-145,190-200
- Modify: frontend/src/app/orders/page.tsx:3,27-42,418-420
- Modify: frontend/src/features/orders/detail/OrderDetailPage.tsx:3,30-43,83-85
- Modify: frontend/src/features/orders/detail/components/types.ts:1-260
- Modify: frontend/src/lib/i18n.tsx:48-50,266-268,484-486
- Create: frontend/scripts/test-vertical-rip-settings.mjs

**Interfaces:**
- CutAlgorithm is "efficient" | "stack_efficiency" | "vertical_rip_stack".
- Orders list and detail resolve the value from result root, result summary, upload settings, and order root.
- The new strategy has the same trim setting behavior as stack_efficiency.

- [ ] **Step 1: Write the failing frontend selection regression script**

Create frontend/scripts/test-vertical-rip-settings.mjs:

~~~
import assert from "node:assert/strict";
import fs from "node:fs";

const root = new URL("../src/", import.meta.url);
const read = (path) => fs.readFileSync(new URL(path, root), "utf8");
const actions = read("lib/order_actions.ts");
const modal = read("features/orders/components/CutSettingsModal.tsx");
const orders = read("app/orders/page.tsx");
const detail = read("features/orders/detail/OrderDetailPage.tsx");
const types = read("features/orders/detail/components/types.ts");
const i18n = read("lib/i18n.tsx");

assert.ok(actions.includes("\"vertical_rip_stack\""));
assert.ok(modal.includes("setAlgorithm(\"vertical_rip_stack\")"));
assert.ok(modal.includes("orders.algorithm.verticalRipStack"));
assert.ok(orders.includes("raw === \"vertical_rip_stack\""));
assert.ok(detail.includes("raw === \"vertical_rip_stack\""));
assert.ok(types.includes("\"vertical_rip_stack\""));
for (const label of [
  "Vertical Rip Stack Algorithm",
  "纵切叠切算法",
  "Algoritmo de corte longitudinal apilado",
]) assert.ok(i18n.includes(label));

console.log("Vertical rip selection: enabled");
~~~

- [ ] **Step 2: Run the script and verify red**

Run: node frontend/scripts/test-vertical-rip-settings.mjs

Expected: assertion failure because no source file contains vertical_rip_stack.

- [ ] **Step 3: Add the third choice everywhere**

Set the shared type in order_actions.ts:

~~~
export type CutAlgorithm = "efficient" | "stack_efficiency" | "vertical_rip_stack";
~~~

Use the same union for every cut_algorithm field in types.ts. Add layout_orientation?: "portrait_width_axis" | "landscape_long_axis" to Board and to a named T0 sheet interface used by CutResult.

In CutSettingsModal.tsx import Columns3, switch the algorithm segment to three columns, and insert:

~~~
<button
  type="button"
  aria-pressed={settings.cutAlgorithm === "vertical_rip_stack"}
  onClick={() => setAlgorithm("vertical_rip_stack")}
  className={settings.cutAlgorithm === "vertical_rip_stack"
    ? "inline-flex min-w-0 items-center justify-center gap-1.5 rounded-full bg-white px-3 py-2 text-[13px] font-semibold text-foreground shadow-sm"
    : "inline-flex min-w-0 items-center justify-center gap-1.5 rounded-full px-3 py-2 text-[13px] font-semibold text-apple-gray hover:text-foreground"}
>
  <Columns3 size={14} className="shrink-0" />
  <span className="truncate">{t("orders.algorithm.verticalRipStack")}</span>
</button>
~~~

Derive isStackBased from cutAlgorithm !== "efficient"; use it to keep trim editable for both stack strategies.

Add the label key to each locale:

~~~
"orders.algorithm.verticalRipStack": "Vertical Rip Stack Algorithm",
"orders.algorithm.verticalRipStack": "纵切叠切算法",
"orders.algorithm.verticalRipStack": "Algoritmo de corte longitudinal apilado",
~~~

In orders/page.tsx and OrderDetailPage.tsx, accept raw === "vertical_rip_stack", map it to orders.algorithm.verticalRipStack, and render Columns3. Keep Layers for normal stack and Zap for Efficient.

- [ ] **Step 4: Run frontend selection tests**

Run: node frontend/scripts/test-vertical-rip-settings.mjs && node frontend/scripts/test-cabinet-structure-settings.mjs

Expected: both scripts print their success messages.

- [ ] **Step 5: Commit selection UI**

~~~
git add frontend/src/lib/order_actions.ts frontend/src/features/orders/components/CutSettingsModal.tsx frontend/src/app/orders/page.tsx frontend/src/features/orders/detail/OrderDetailPage.tsx frontend/src/features/orders/detail/components/types.ts frontend/src/lib/i18n.tsx frontend/scripts/test-vertical-rip-settings.mjs
git commit -m "feat: add vertical rip stack selection"
~~~

### Task 4: Render the same landscape plan in both views

**Files:**
- Modify: frontend/src/features/orders/detail/components/T0SheetCard.tsx:26-260
- Modify: frontend/src/features/orders/detail/components/CutPlanTable.tsx:715-716,1497-1660,2211-2330,2758-2785
- Modify: frontend/src/features/orders/detail/OrderDetailPage.tsx at every T0SheetCard call site
- Create: frontend/scripts/test-vertical-rip-layout.mjs

**Interfaces:**
- T0SheetCard accepts layoutOrientation?: "portrait_width_axis" | "landscape_long_axis".
- In landscape mode horizontal coordinates use 2438.4, vertical coordinates use 1219.2, and a part consumes cut_width down its lane.
- CutPlanTable uses isVerticalRipResult and sends the same orientation to the renderer.

- [ ] **Step 1: Write the failing layout regression script**

Create frontend/scripts/test-vertical-rip-layout.mjs:

~~~
import assert from "node:assert/strict";
import fs from "node:fs";

const card = fs.readFileSync(new URL("../src/features/orders/detail/components/T0SheetCard.tsx", import.meta.url), "utf8");
const table = fs.readFileSync(new URL("../src/features/orders/detail/components/CutPlanTable.tsx", import.meta.url), "utf8");
const detail = fs.readFileSync(new URL("../src/features/orders/detail/OrderDetailPage.tsx", import.meta.url), "utf8");

assert.ok(card.includes("layoutOrientation"));
assert.ok(card.includes("isLandscape ? T0_BOARD_HEIGHT : T0_FULL_WIDTH"));
assert.ok(card.includes("isLandscape ? partWidth : partLen"));
assert.ok(table.includes("function isVerticalRipResult"));
assert.ok(table.includes("isVerticalRip ? \"landscape_long_axis\""));
assert.ok(table.includes("isVerticalRip ? \"\" : \"-rotate-90 origin-center\""));
assert.ok(detail.includes("layout_orientation"));

console.log("Vertical rip landscape layout: enabled");
~~~

- [ ] **Step 2: Run the script and verify red**

Run: node frontend/scripts/test-vertical-rip-layout.mjs

Expected: assertion failure for layoutOrientation.

- [ ] **Step 3: Implement shared orientation-aware geometry**

Add layoutOrientation to T0SheetCard. At the beginning of the component, create the one geometry switch used by all measurements:

~~~
const isLandscape = layoutOrientation === "landscape_long_axis";
const horizontalAxisMm = isLandscape ? T0_BOARD_HEIGHT : T0_FULL_WIDTH;
const verticalAxisMm = isLandscape ? T0_FULL_WIDTH : T0_BOARD_HEIGHT;
const sheetAspect = isLandscape ? "2438.4/1219.2" : "1219.2/2438.4";
~~~

Use horizontalAxisMm for every lane left and width percentage. Use verticalAxisMm for every Y position, part height, and lower waste region. In the part loop preserve the current portrait values but transpose the landscape values exactly:

~~~
const partLen = safeNum(part.cut_length) || safeNum(part.Height);
const partWidth = safeNum(part.cut_width) || safeNum(part.Width);
const crossCutLength = isLandscape ? partWidth : partLen;
const laneFillLength = isLandscape ? partLen : partWidth;
const topPct = clamp((y / verticalAxisMm) * 100, 0, 100);
const heightPct = clamp((crossCutLength / verticalAxisMm) * 100, 0, 100);
const partWidthPct = ripW > 0 ? clamp((laneFillLength / ripW) * 100, 0, 100) : 100;
y += crossCutLength + safeNum(board.saw_kerf);
~~~

Set the sheet aspect to sheetAspect and label its horizontal and vertical rulers from horizontalAxisMm and verticalAxisMm.

In OrderDetailPage.tsx derive each T0 card orientation from the matching selected T0 sheet and pass it to T0SheetCard. In CutPlanTable.tsx add:

~~~
function isVerticalRipResult(cutResult?: CutResult | null) {
  return (cutResult?.cut_algorithm || cutResult?.summary?.cut_algorithm) === "vertical_rip_stack";
}
~~~

For a vertical-rip result, pass layoutOrientation={isVerticalRip ? "landscape_long_axis" : "portrait_width_axis"} and make the wrapper class conditional:

~~~
const layoutClass = isVerticalRip ? "" : "-rotate-90 origin-center";
~~~

Use layoutClass in the Text Cut Plan card wrapper. For vertical-rip rows, label step 1 with lc.cutLength and step 2 with lc.cutWidth. Add rowsForCutWidths as the counterpart to rowsForCutLengths; it must group part.cut_width and retain the current rowsForCutLengths path for existing algorithms.

- [ ] **Step 4: Run the orientation and print regressions**

Run: node frontend/scripts/test-vertical-rip-layout.mjs && node frontend/scripts/test-text-cut-plan-print.mjs

Expected: both scripts print their success messages.

- [ ] **Step 5: Commit the shared renderer**

~~~
git add frontend/src/features/orders/detail/components/T0SheetCard.tsx frontend/src/features/orders/detail/components/CutPlanTable.tsx frontend/src/features/orders/detail/OrderDetailPage.tsx frontend/scripts/test-vertical-rip-layout.mjs
git commit -m "feat: render vertical rip landscape plans"
~~~

### Task 5: Verify the integrated feature and preserve user work

**Files:**
- Modify: only a file from Tasks 1-4 if verification reveals a specific defect
- Test: backend/tests/test_vertical_rip_stack.py, backend/tests/test_cloud_controller_vertical_rip.py, backend/tests/test_cabinet_structure.py, backend/tests/test_cloud_controller_structure.py, and frontend scripts

**Interfaces:**
- Consumes the completed backend, controller, and frontend tasks.
- Produces clean backend checks, relevant frontend checks, lint, and production build.

- [ ] **Step 1: Run the full backend verification set**

Run: python3 -m pytest backend/tests -q && python3 -m compileall backend scripts/setup_schema.py

Expected: pytest passes and compilation exits 0.

- [ ] **Step 2: Run relevant frontend tests and lint**

Run: node frontend/scripts/test-cabinet-structure-settings.mjs && node frontend/scripts/test-vertical-rip-settings.mjs && node frontend/scripts/test-vertical-rip-layout.mjs && node frontend/scripts/test-text-cut-plan-print.mjs && (cd frontend && npm run lint)

Expected: every source test prints its success message and lint exits 0.

- [ ] **Step 3: Build the production frontend**

Run: (cd frontend && npm run build)

Expected: the Next.js production build exits 0.

- [ ] **Step 4: Inspect final scope**

Run: git status --short && git diff --check && git log --oneline -5

Expected: no whitespace errors; outputs/stack_x4_text_cut_plan_demo.html remains untracked and absent from every commit.

- [ ] **Step 5: Route a verification correction to its owning task**

If a command in Steps 1-3 finds a defect, return to the task that owns the affected file, add a focused regression assertion first, apply the smallest fix, re-run that task's command, and commit the exact file set listed by that task. Do not use a broad git add command and do not stage outputs/stack_x4_text_cut_plan_demo.html.

## Plan Self-Review

- Tasks 1-2 cover strategy identity, geometry, both material-source modes, stack limits, result shape, controller dispatch, database migration, and legacy fallback.
- Tasks 3-4 cover the third choice, three locales, order summaries, same-source rendering, and the Text Cut Plan without rotation.
- All named functions are created before their consumers, and every production task begins with a test that must fail for the missing behavior.
- The plan contains no unrelated refactor and protects the pre-existing untracked demo output.
