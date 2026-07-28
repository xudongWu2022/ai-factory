"""
T0 unified mixed-strip optimization.

T0 raw sheet: 1219.2 × 2438.4 mm (48″ × 96″)
默认沿 1219.2mm 宽度方向切条；方向感知调用方也可沿 2438.4mm 长轴排条。

⚠️ 命名规则:
  - T0 板统一叫 T0-RAW (不允许 CUSTOM-xxx-T0)
  - 回收的条料使用库存命名:
    - T1-608.6-INV  (回收的宽条料, 24″-1mm封边)
    - T1-303.8-INV  (回收的窄条料, 12″-1mm封边)
    - STRIP-RECOVERED (拉条回收)
"""

from .packer import optimize_t0_from_strips
from .recovery import recover_leftover, _best_recovery_combo, _legacy_recover
from .planner import compute_t0_plan, optimize_t0_cutting
from .rip_stack import (
    MAX_T0_RIP_STACK,
    default_rip_stack_compatibility,
    plan_shared_rip_stacks,
    sheet_pile_height,
)

__all__ = [
    "optimize_t0_from_strips",
    "recover_leftover",
    "compute_t0_plan",
    "optimize_t0_cutting",
    "plan_shared_rip_stacks",
    "default_rip_stack_compatibility",
    "sheet_pile_height",
    "MAX_T0_RIP_STACK",
    "_best_recovery_combo",
    "_legacy_recover",
]
