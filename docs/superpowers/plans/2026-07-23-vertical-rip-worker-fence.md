# Vertical Rip Worker Fence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ensure only the current controller can claim Vertical Rip Stack orders, reject invalid vertical-rip engine output, and restore the physical-coordinate regression check.

**Architecture:** New Vertical Rip orders enter the existing `processing` state with a JSON queue protocol that legacy workers do not query. The current controller atomically changes that ready protocol to claimed before processing. The vertical-rip engine emits a stable fingerprint and per-sheet orientation metadata; the controller validates that contract before it persists a completed result.

**Tech Stack:** Supabase JSONB filters, Python 3 controller and pytest, Next.js/TypeScript source regression scripts.

## Global Constraints

- Preserve normal `pending` queue behavior for Efficient and Stack orders.
- Use only existing `orders.status` values; do not require a database migration to fence legacy workers.
- A vertical result may contain portrait dedicated-stretcher sheets, but every T0 sheet must declare an orientation.
- Preserve existing user changes except for the requested restoration of `T0SheetCard` physical strip placement.

---

### Task 1: Fence Vertical Rip queue claims and validate result provenance

**Files:**
- Modify: `backend/core/cloud_controller.py`
- Modify: `backend/cutting/stack/vertical_rip.py`
- Modify: `backend/tests/test_cloud_controller_vertical_rip.py`
- Modify: `backend/tests/test_vertical_rip_stack.py`

- [ ] **Step 1: Write failing tests**

Add a controller test proving a `processing` order with `worker_protocol: vertical-rip-v1-ready` is atomically changed to `vertical-rip-v1-claimed`, while a normal `processing` order is not claimable. Add a result test requiring `engine_fingerprint: vertical-rip-stack/v1` in both the root and summary plus `layout_orientation` on every T0 sheet.

- [ ] **Step 2: Verify red**

Run:

```bash
python3 -m pytest backend/tests/test_cloud_controller_vertical_rip.py backend/tests/test_vertical_rip_stack.py -q
```

Expected: failures for the missing queue protocol constants/claim handling and missing engine fingerprint.

- [ ] **Step 3: Implement minimal controller and engine changes**

Define ready and claimed protocol constants in `cloud_controller.py`. Fetch normal `pending` orders plus ready vertical `processing` orders. Claim ready vertical orders with a JSONB containment filter, preserving upload settings and recording the claimed protocol. Add `engine_fingerprint = "vertical-rip-stack/v1"` to the vertical engine root and summary, and have the controller reject a selected vertical result that lacks its fingerprint or per-sheet orientation.

- [ ] **Step 4: Verify green**

Run the Step 2 command and `python3 -m compileall backend`.

### Task 2: Route new Vertical Rip uploads through the fenced queue

**Files:**
- Modify: `frontend/src/lib/order_actions.ts`
- Modify: `frontend/scripts/test-vertical-rip-settings.mjs`

- [ ] **Step 1: Write failing source regression assertion**

Require the upload path to create `vertical-rip-v1-ready` metadata and to set Vertical Rip orders to `processing`, while retaining `pending` for every other algorithm.

- [ ] **Step 2: Verify red**

Run:

```bash
node frontend/scripts/test-vertical-rip-settings.mjs
```

Expected: failure because the upload path has no queue protocol.

- [ ] **Step 3: Implement minimal upload metadata**

Create a `verticalRipQueuePayload` helper that returns `status: "processing"` and a `cut_result_json` object holding both `upload_settings` and `worker_protocol` for Vertical Rip. Use the ordinary `pending` order payload for all other algorithms and retain the legacy missing-column fallback.

- [ ] **Step 4: Verify green**

Run the Step 2 command.

### Task 3: Restore physical coordinates and reprocess the two invalid orders

**Files:**
- Modify: `frontend/src/features/orders/detail/components/T0SheetCard.tsx`
- Modify: `frontend/scripts/test-vertical-rip-layout.mjs`

- [ ] **Step 1: Restore the failing regression assertion**

Require the renderer to read `safeNum(board.t0_strip_position)` directly and explicitly reject cumulative display-order positioning.

- [ ] **Step 2: Verify red**

Run:

```bash
node frontend/scripts/test-vertical-rip-layout.mjs
```

Expected: failure because the current renderer recomputes `stripX` when stacks are prioritized.

- [ ] **Step 3: Restore the backend physical coordinate as the renderer source**

Keep stack collapsing only for representative selection; use each selected strip's backend `t0_strip_position` without reflowing it.

- [ ] **Step 4: Verify green and perform the authorized recovery**

Run all frontend regression scripts, restart the local controller, set only `2026-07-23_103050_dl5m` and `2026-07-23_103145_runp` to the ready vertical queue protocol, and verify their replacement results include the engine fingerprint and orientations.
