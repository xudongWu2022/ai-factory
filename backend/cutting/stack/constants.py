"""
Module constants for the stack-efficiency cutting engine.
"""

from config.board_config_loader import BOARD_CFG

T0_WIDTH = 1219.2
BOARD_HEIGHT = 2438.4
SAW_KERF = float(BOARD_CFG.SAW_KERF)
STANDARD_NARROW = 303.8
STANDARD_WIDE = 608.6
STANDARD_WIDTHS = (STANDARD_NARROW, STANDARD_WIDE)
# 拉条 4" − 1mm 封边,与 608.6 = 24"−1mm、303.8 = 12"−1mm 同一套扣减规则。
# 必须和 cabinet_calculator.STRETCHER_DEPTH 保持一致。
STRETCHER_WIDTH = 100.6
MAX_STACK = 4
STACK_PREFERENCE = (4, 3, 2, 1)
# Stack field contract (engines → cut_result_json → Text Cut Plan):
#   stack_layers  = machine 叠切 pile height, always 1..MAX_STACK
#   stack_gang    = side-by-side lanes in one layer
#   stack_size    = total members in the group (layers × gang when uniform)
#   t0_sheet_stack = physical T0 sheets stacked for one rip pass (≤ MAX_STACK)
# Frontend 叠切 badges / Text Cut Plan MUST use stack_layers (or t0_sheet_stack),
# never raw stack_size, because stack_size can exceed MAX_STACK when gang > 1.
# 回收开关 (stack_efficiency + vertical_rip_stack)。False = 叠切策略不出回收
# 板材,大板剖完剩下的宽度一律算废料。车间要的是「切完就走」:多剖一刀 608.6
# 要多一个机器输入值,剖出来的条还得贴标签、入库、占位置,而下一单未必用得上
# 这个宽度。想恢复回收把这里改回 True 即可,余量重新按 RECOVERY_WIDTHS 剖条。
# 注意 efficient 策略走的是 cutting.t0.recover_leftover(),不受这个开关影响。
WIDTH_RESIDUAL_RECOVERY = False
# Widths ripped from post-stack T0 width residuals, largest-first.
# 608.6 = 24" - 1mm edge band, 303.8 = 12" - 1mm — the two shop-standard strips.
RECOVERY_WIDTHS = (STANDARD_WIDE, STANDARD_NARROW)
# Cross-cut stacking only cares about cut POSITIONS, not strip width: strips
# with the same length sequence (and same trim) stack together at the fence
# even when their widths differ. Set False to require identical widths again.
CROSS_WIDTH_STACKING = True
# Secondary stacking (次级叠切): let same-cut-signature T1 strips from
# DIFFERENT sheet groups share one cross-cut stack (e.g. a ×1 sheet's strip
# joins a ×2 sheet's pair → one ×3 machine-input sequence). Opportunistic —
# strips are collected after ripping; every keyed-in cut value costs time,
# so fewer, taller stacks win. Set False to keep stacks within one rip batch.
CROSS_BATCH_STACKING = True

FALLBACK_T0 = "T0-1219.2x2438.4"
FALLBACK_T1_BY_WIDTH = {
    STANDARD_NARROW: "T1-303.8x2438.4",
    STANDARD_WIDE: "T1-608.6x2438.4",
}
