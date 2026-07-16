# Cabinet Structure v1/v2 Design

## Goal

Allow each uploaded order to choose a cabinet construction structure independently from the cut algorithm and cut-start setting. The selected structure changes only cabinet part decomposition; both existing cutting algorithms continue to consume the resulting parts.

## Structure rules

### v2 (current/default)

- Side panels are outermost and include 3mm grooves for the back panel.
- Top/bottom panels sit between side panels.
- Back panel sits behind top/bottom and enters both side-panel grooves.
- Nominal dimensions (18mm board): sides `H x D`; top/bottom `(W - 36) x (D - 18)`; back `H x (W - 30)`.

### v1 (new)

- Side panels have no grooves and wrap top/bottom panels.
- Back panel is the outermost rear panel and wraps the side, top, and bottom panels.
- Nominal dimensions: sides `H x (D - 18)`; top/bottom `(W - 36) x (D - 18)`; back `H x W`.

For both structures, existing cabinet-type rules remain unchanged: wall vertical panels are cut 2mm short, base cabinets keep two stretchers, and shelves keep their existing formulas. The configured 1mm edge-band allowance applies to the outward edge of side/top/bottom cut dimensions; back panels are not edge-banded.

## Data flow

1. Upload Settings adds a required structure choice, defaulting to v2 for backward compatibility.
2. `UploadSettings` and order submission payload carry `cabinetStructure`/`cabinet_structure`.
3. Backend order processing reads the setting and passes it to cabinet part expansion.
4. Cabinet calculation emits structure metadata with each result so order detail and future reprocessing remain explicit.
5. Efficient and stack-efficiency engines remain unchanged and operate on the emitted `cut_length`/`cut_width` values.

## Persistence and compatibility

- Add an orders column with a constrained value set (`v1`, `v2`) and default `v2`, plus the matching schema/setup migration.
- If the column is unavailable during rollout, retain the existing insert fallback behavior and process as v2.
- Existing orders without a value resolve to v2.

## UI

In the shared `CutSettingsModal`, add a segmented structure selector alongside Cut Algorithm and Cut Start. Labels should use i18n translations in English, Chinese, and Spanish, with concise descriptions distinguishing groove vs no-groove construction.

## Testing

- Unit tests cover v1/v2 part dimensions for wall, base, and tall cabinets, including edge-band and wall 2mm reduction behavior.
- Submission tests verify structure is serialized and defaults to v2.
- Regression tests verify both cutting algorithms accept either structure's parts and preserve existing v2 output.

