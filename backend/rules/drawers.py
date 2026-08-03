"""抽屉盒拆解 (rules_data/drawers.yaml 的求值器)。

独立于箱体引擎,只回答「给定 柜内净宽 / 滑轨 / 抽面配置,抽屉盒各板多大」。

scope (2026-08-03 按产线裁决):抽屉盒**本厂自产** —— C26224 的封边 .ban 里
就有 DF/DH/DL/DR (15mm PLY,走了封边机),§17.1「只引用不生产」按用户裁决作废。
但接进 engineer() 输出还缺订单侧输入 (铰链品牌、抽面配置),暂仍独立调用。
"""

from functools import lru_cache
from pathlib import Path

import yaml

from rules.formula import evaluate

_RULES_PATH = Path(__file__).parent / "rules_data" / "drawers.yaml"

IN = 25.4


@lru_cache
def get_drawer_rules() -> dict:
    with _RULES_PATH.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


class SlideUndetermined(Exception):
    """选不出滑轨,或选出的轨没有可用的空隙常数 —— 不许拿别的轨的数顶替。"""


def select_slide(
    width_in: float,
    hinge: str,
    project_override: str | None = None,
    cabinet_code: str = "",
) -> tuple[str, str, str]:
    """按《五金_滑轨选型规则》选轨,返回 (滑轨, 孔位, 依据)。

    只管普通直线柜。转角/盲柜用成套机构,直接拒绝。
    """
    sel = get_drawer_rules()["selection"]
    code = (cabinet_code or "").upper()
    for prefix in sel["corner_blocked"]["codes"]:
        if code.startswith(prefix):
            raise SlideUndetermined(
                f"{code} 是转角/盲柜,用成套机构不是一对直线滑轨。"
                f"{sel['corner_blocked']['note'].strip()}"
            )
    if project_override:
        return project_override, "", f"项目指定 {project_override},覆盖默认规则"
    if width_in > 30:
        return "salice_f70", "front", '柜体外宽 > 30" 默认重型轨'
    if hinge == "salice":
        return "salice_a7555", "front", "萨里奇铰链 → 前孔位方案"
    if hinge == "sh":
        return "sh_standard", "rear", "星徽铰链 → 后孔位方案"
    raise SlideUndetermined(f"未知铰链品牌 {hinge!r};选型必须先定铰链")


def drawer_box(
    slide: str,
    nominal_length_in: float,
    inner_cabinet_width_mm: float,
    face_height_in: float,
    face_table: str = "A",
) -> dict:
    """一个抽屉盒的三块板 (底板缺规则,见 YAML missing)。尺寸 mm。"""
    rules = get_drawer_rules()
    sl = rules["slides"][slide]
    if sl["inner_clearance"] is None or not sl["side_thickness"]:
        raise SlideUndetermined(
            f"{sl['label']} 缺空隙常数/抽帮厚,算不出抽屉盒。"
            f"{str(sl.get('source', '')).strip()}"
        )
    dt = max(sl["side_thickness"])                    # 无订单字段时取该轨设计厚
    inner_w = inner_cabinet_width_mm - sl["inner_clearance"]
    outer_w = inner_w + 2 * dt
    heights = rules["side_height_by_face"][face_table]
    if face_height_in not in heights:
        raise KeyError(
            f"face height {face_height_in}\" not in table {face_table}: "
            f"{sorted(heights)}"
        )
    dh = heights[face_height_in] * IN
    nl = nominal_length_in * IN
    # 前后板通长 (C26224 产线裁决,见 YAML box 段):前后板 = 外宽 OW 跑满,
    # 侧板夹在中间,长 = NL − 2×抽帮厚,与滑轨品牌无关。外长恒等于标称 NL。
    side_len = nl - 2 * dt
    bot = rules["bottom"]
    ns = {
        "NL": nl, "dt": dt, "SL": side_len, "IW": inner_w, "OW": outer_w, "dh": dh,
        "gd": bot["groove_depth"],        # 槽深 —— 底板两个方向各加 2×gd
    }
    # thickness: 缺省 = 抽帮厚;写 `bottom` 则取底板厚 (与抽帮不同料)
    thick = {"bottom": bot["panel_thickness"]}
    parts = [
        {
            "part": p["part"],
            "qty": p["qty"],
            "length": round(evaluate(p["length"], ns), 1),
            "width": round(evaluate(p["width"], ns), 1),
            "thickness": thick.get(p.get("thickness"), dt),
            **({"provisional": True} if p["part"] == "drawer_bottom"
               and bot.get("provisional") else {}),
        }
        for p in rules["box"]["parts"]
    ]
    return {
        "slide": slide,
        "inner_width": round(inner_w, 1),
        "outer_width": round(outer_w, 1),
        "side_length": round(side_len, 1),
        "side_height": round(dh, 1),
        "parts": parts,
    }
