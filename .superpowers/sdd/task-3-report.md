# Task 3 report

Status: complete

Implemented the shared upload setting and serialization:

- Added `CabinetStructure` (`v1`/`v2`) with normalization defaulting missing/invalid values to `v2`.
- Added `cabinet_structure` to the Supabase order payload and legacy JSON fallback; the fallback now also recognizes a missing `cabinet_structure` column.
- Added an accessible segmented v1/v2 selector and translated labels/descriptions in English, Chinese, and Spanish.
- Added `frontend/scripts/test-cabinet-structure-settings.mjs` regression checks.

Verification:

- `node frontend/scripts/test-cabinet-structure-settings.mjs` — passed.
- `npm run build` — passed.
- `npm run lint` — existing repository errors remain in unrelated files (8 errors, 26 warnings); no new errors were reported for the changed files.

Commit: `82ed5fe feat: add cabinet structure upload setting`

Concerns: Existing callers that construct `UploadSettings` dynamically should include `cabinetStructure`; the shared modal normalizes legacy/missing initial values to v2.

Review follow-up (on top of 82ed5fe):

- Replaced the source-string regression check with runtime execution of the browser-safe `src/lib/cabinet_structure_settings.mjs` helper. The test now exercises missing/invalid normalization, v1 preservation, and complete payload serialization while retaining cut algorithm and trim values.
- Wrapped the structure selector in an explicit `fieldset`/`legend` group for accessible labeling.
- Clarified Spanish v1 copy to identify the outer back as `panel trasero`.
- `node frontend/scripts/test-cabinet-structure-settings.mjs` — passed.
- `npm run build` — passed.
- Targeted ESLint for changed TypeScript/TSX files — passed. Full repository lint still reports the pre-existing unrelated errors/warnings documented above.
