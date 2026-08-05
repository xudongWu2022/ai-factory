"""
Guillotine cutting engine — efficient (FFD + T0 mixed-pack) strategy.

Public API:
  - run_engine(...)      main pipeline entry point
  - load_parts(path)     parts loader (re-exported for stack engine reuse)
  - load_inventory(...)  inventory loader (re-exported)
  - DEFAULT_BOX_COLOR    default color constant
  - DEFAULT_BOARD_THICKNESS  default board thickness (18mm)
  - normalize_thickness  thickness coercion shared by both engines
  - rebalance_for_cross_cut_stacks shared 2–4 layer pattern optimizer
  - _validate_cut_result integrity validator (re-exported for stack engine)
"""

from .constants import DEFAULT_BOARD_THICKNESS, DEFAULT_BOX_COLOR
from .engine import run_engine
from .loaders import load_inventory, load_parts, normalize_thickness
from .packing import rebalance_for_cross_cut_stacks
from .validator import _validate_cut_result

__all__ = [
    "run_engine",
    "load_parts",
    "load_inventory",
    "normalize_thickness",
    "DEFAULT_BOX_COLOR",
    "DEFAULT_BOARD_THICKNESS",
    "rebalance_for_cross_cut_stacks",
    "_validate_cut_result",
]
