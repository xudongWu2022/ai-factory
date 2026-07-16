# Task 1 Report

Status: complete

Commit: `fab57c60680a0c705b067a6e911421d5810f2ada`

Implemented `CabinetStructure` (`v1`/`v2`) and normalization in `backend/cabinet_calculator.py`. `calculate_panels` now accepts `structure="v2"` by default. v1 adjusts side depth to `D - 18` and back width to `W`; side/top/bottom cut widths apply the configured 1mm edge-band allowance, while shelves/stretchers remain unchanged and wall side/back cut lengths retain the 2mm reduction.

Tests added: `backend/tests/test_cabinet_structure.py`, covering wall/base/tall v1/v2 dimensions, cut widths, shelf invariance, wall reduction, and invalid/missing structure fallback.

Verification:

- `python3 -m compileall backend/cabinet_calculator.py backend/tests/test_cabinet_structure.py` passed.
- Manual Python assertions for v1/v2/fallback dimensions passed.
- Focused pytest command could not run because pytest is not installed in the environment (`No module named pytest`).

Concern: no pytest runner is available here; tests are ready to run once the project test dependency is installed.
