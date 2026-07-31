"""Material-optimized Full Sheet Stack strategy.

This is the opt-in Vertical Rip variant proven on the C26341-0730 order.  It
keeps the Vertical Rip lane, stack, stretcher, validation, and machine-output
contracts, while enabling family rotation and mixed-length residual filling
only when those choices reduce the physical T0 count.

It intentionally has no dependency on ``cutting.efficient``.
"""

from __future__ import annotations

from .vertical_rip import run_engine as run_vertical_rip_engine


ENGINE_FINGERPRINT = "full-sheet-stack/vertical-rip-v1"


def run_engine(
    parts_path: str,
    inventory_path: str | None = None,
    output_path: str = "output/cut_result.json",
    cabinet_breakdown: dict | None = None,
    force_t0_start: bool = False,
    trim_loss_mm: float = 5,
):
    """Run Full Sheet Stack through the material-optimized Vertical Rip path."""
    return run_vertical_rip_engine(
        parts_path=parts_path,
        inventory_path=inventory_path,
        output_path=output_path,
        cabinet_breakdown=cabinet_breakdown,
        force_t0_start=force_t0_start,
        trim_loss_mm=trim_loss_mm,
        enable_material_optimization=True,
        algorithm_name="full_sheet_stack",
        engine_fingerprint=ENGINE_FINGERPRINT,
    )
