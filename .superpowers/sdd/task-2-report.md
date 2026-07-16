# Task 2 Report: Persist cabinet structure on orders

## Implemented

- Added `orders.cabinet_structure` with `v1`/`v2` validation and a `v2` default, including upgrade-safe ALTER statements for existing deployments.
- Extended `cabinet_calculator.process_order` to accept and normalize the structure and pass it to every cabinet panel calculation.
- Updated `cloud_controller.process_order` to resolve the order setting (order column first, upload settings second, default `v2`), pass it to the calculator, and include it in result metadata and `upload_settings`.
- Added legacy Supabase fallback handling so `cabinet_structure` is removed from the update payload only when the REST schema reports missing order settings columns.
- Added focused tests covering v1 calculator propagation and missing-column fallback detection.

## Verification

- `python3 -m compileall backend scripts/setup_schema.py` — passed.
- `PYTHONPATH=backend python3` manual Excel calculation — passed; v1 RFW3921 side width was 591.6mm and back width 990.6mm.
- `pytest` / `python3 -m pytest` — unavailable because pytest is not installed in the environment.

## Commit

`04b08dc feat: persist cabinet structure on orders`

## Concerns

- `scripts/setup_schema.py` only points operators to the SQL file; no separate migration list was present, so no script change was required.

## Review Fix

- Tightened `_is_missing_order_settings_column` to require explicit PostgREST/undefined-column signals (`PGRST204`, `column-not-found`, schema-cache absence wording, or narrow `column ... does not exist/not found` wording). A constraint or value error that merely mentions `cabinet_structure` is no longer treated as a missing schema column.
- Added a regression test covering a `cabinet_structure` check-constraint error and confirming no fallback is triggered.

## Review-Fix Verification

- `python3 -m compileall backend/core/cloud_controller.py backend/tests/test_cloud_controller_structure.py` — passed.
- Manual detector assertions for PGRST204, undefined-column, constraint, and value-error messages — passed.
- `pytest` remains unavailable because pytest is not installed in the environment.

## Re-review Test Gap

- Added controller-level mocked pipeline tests proving an order-level `v1` value is passed as `structure="v1"` to `cabinet_calculator.process_order` and persisted in the final update payload.
- Added coverage for both missing and invalid order structure values resolving to `v2` before calculator invocation.
- `python3 -m compileall backend/tests/test_cloud_controller_structure.py backend/core/cloud_controller.py` — passed.
- `python3 -m pytest backend/tests/test_cloud_controller_structure.py -q` — unavailable because pytest is not installed in the environment.
