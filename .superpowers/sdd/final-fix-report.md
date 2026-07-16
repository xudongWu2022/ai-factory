# Final Fix Report: Narrow upload-settings fallback detection

## Changes

- Added a shared runtime-safe `isMissingOrderSettingsColumn` helper.
- `submitOrder` now falls back only for explicit PostgREST/schema-cache or
  narrow undefined-column errors (`PGRST204`, `column-not-found`, or matching
  column absence wording).
- Constraint and value errors that mention `cabinet_structure` or
  `trim_loss_mm` are propagated instead of causing a second insert.
- Added Node regression cases for a schema-cache missing-column error and
  negative constraint/value errors.

## Verification

- `node frontend/scripts/test-cabinet-structure-settings.mjs` — passed.
- `npm run build` — passed.
- `npm run lint` — existing repository errors remain in unrelated files
  (`colors/page.tsx`, `cut-stats/page.tsx`, `inventory/page.tsx`, `page.tsx`,
  `CabinetViewer.tsx`, `Topbar.tsx`, and `material_options.ts`).
