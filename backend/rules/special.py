"""特殊柜统一算法求值器 (待办清单 C1)。

cabinets.yaml 的 `special_families` 把六族收敛成一句话:

    特殊柜 = 标准箱体 + 至多三种修饰器
        box         箱体尺寸怎么取 (standard / l_shaped / pentagon)
        overrides   改板:去某块板 / 换公式
        extra_parts 加板:前封板、小背板 ...

本模块把这张表接进代码。**只对 `ready: true` 的族出料** —— 其余族的 `missing`
非空,出数就是编数,宁可拒绝。

用法::

    parts = decompose_special("WOS0930", W=762.0, D=304.8, H=762.0, adjustable_shelves=2)
"""

from functools import lru_cache
from pathlib import Path

import yaml

from rules.formula import evaluate

_RULES = Path(__file__).parent / "rules_data" / "cabinets.yaml"


class SpecialNotReady(Exception):
    """该族还有未决的 missing 项,不许出料。异常信息即差什么。"""


@lru_cache(maxsize=1)
def _doc() -> dict:
    with _RULES.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def family_for(code: str) -> tuple[str, dict] | tuple[None, None]:
    """按最长前缀把柜码归族。非特殊柜返回 (None, None)。"""
    code = (code or "").upper()
    best, best_fam, best_len = None, None, -1
    for name, fam in _doc()["special_families"].items():
        for prefix in fam["codes"]:
            if code.startswith(prefix) and len(prefix) > best_len:
                best, best_fam, best_len = name, fam, len(prefix)
    return (best, best_fam) if best else (None, None)


def blind_reference_dimensions(
    code: str,
    width_mm: float,
    depth_mm: float,
    height_mm: float,
    *,
    door_width_mm: float | None = None,
) -> dict:
    """Calculate the blind-cabinet door and front-filler reference sizes.

    Doors and fillers remain reference items rather than box parts, but the
    dimensions are evaluated here so the order summary can expose the same
    rules used for manual quoting.
    """
    name, fam = family_for(code)
    if name != "blind" or fam is None:
        raise SpecialNotReady(f"{code} has no blind-cabinet reference rule")

    constants = _doc()["constants"]
    formulas = fam["formulas"]
    ns = {
        "W": width_mm,
        "D": depth_mm,
        "H": height_mm,
        **constants,
    }
    calculated_door_width = evaluate(formulas["door_width"], ns)
    door_width = calculated_door_width if door_width_mm is None else float(door_width_mm)
    filler_ns = {**ns, "door_width": door_width}
    front_filler_width = evaluate(formulas["front_filler_width"], filler_ns)
    return {
        "door_width": round(door_width, 1),
        "front_filler_width": round(front_filler_width, 1),
        "door_width_formula": formulas["door_width"],
        "front_filler_width_formula": formulas["front_filler_width"],
    }


def _prefix_of(code: str, fam: dict) -> str:
    code = code.upper()
    return max((p for p in fam["codes"] if code.startswith(p)), key=len)


def decompose_special(
    code: str,
    width_mm: float,
    depth_mm: float,
    height_mm: float,
    adjustable_shelves: int | None = None,
    fixed_shelves: int | None = None,
) -> list[dict]:
    """一个特殊柜的板件表。尺寸 mm。

    Raises:
        SpecialNotReady: 该族 missing 非空 (缺规则),或该码不是特殊柜。
    """
    name, fam = family_for(code)
    if fam is None:
        raise SpecialNotReady(f"{code} 不在 special_families 里,不是特殊柜")
    if not fam.get("ready"):
        why = "；".join(fam["missing"]) or "未标记 ready"
        raise SpecialNotReady(f"{fam['label']}({name}) 规则未齐,不出料 —— 还差:{why}")
    # 同一族里可以只开一部分码 (开放柜:WOS/OSB 已开,ESB/WES 还缺端头斜切)
    ready_codes = fam.get("ready_codes")
    if ready_codes is not None and _prefix_of(code, fam) not in ready_codes:
        why = "；".join(fam["missing"])
        raise SpecialNotReady(f"{code} 属于 {fam['label']} 但尚未开闸 —— 还差:{why}")

    doc = _doc()
    carcass = fam["carcass"][_prefix_of(code, fam)]
    rule = doc["cabinets"][carcass]
    if fam["box"] != "standard":
        # l_shaped / pentagon 的箱体尺寸不是 W×D×H,得先有几何规则
        raise SpecialNotReady(f"{fam['label']} 的箱体 {fam['box']} 还没有几何规则")

    ns = {
        "W": width_mm, "D": depth_mm, "H": height_mm,
        "vr": rule["vr"], "tkr": rule.get("tkr", 0.0), **doc["constants"],
    }
    qty_fields = {"adjustable_shelves": adjustable_shelves, "fixed_shelves": fixed_shelves}
    dropped = _dropped_parts(fam.get("overrides", []))

    parts = []
    for tp in rule["parts"]:
        if tp["part"] in dropped:
            continue
        qty = tp["qty"] if isinstance(tp["qty"], int) else (
            qty_fields.get(tp["qty"]) if qty_fields.get(tp["qty"]) is not None
            else tp.get("default", 0)
        )
        if qty <= 0:
            continue
        geom = doc["part_catalog"][tp["part"]]
        parts.append({
            "part": tp["part"],
            "qty": qty,
            "length": round(evaluate(geom["length"], ns), 1),
            "width": round(evaluate(geom["width"], ns), 1),
            "cut_length": round(evaluate(geom["cut_length"], ns), 1),
            "cut_width": round(evaluate(geom["cut_width"], ns), 1),
            "edges": geom["edges"],
        })
    return parts


def decompose_partial_special(
    code: str,
    width_mm: float,
    depth_mm: float,
    height_mm: float,
    *,
    structure: str = "v2",
) -> dict:
    """Return the geometries that are known for an unfinished special family.

    This is intentionally different from :func:`decompose_special`: unresolved
    L-shaped panels are not emitted as rectangular saw parts.  The caller can
    still cut the confirmed side/back panels and surface the unresolved work.
    """
    name, fam = family_for(code)
    if name != "l_corner" or fam is None:
        raise SpecialNotReady(f"{code} has no partial special-cabinet rule")

    doc = _doc()
    prefix = _prefix_of(code, fam)
    carcass_name = fam["carcass"][prefix]
    rule = doc["cabinets"][carcass_name]
    constants = doc["constants"]
    t = float(constants["t"])
    eb = float(constants["eb"])
    vr = float(rule.get("vr", 0.0))
    tkr = float(rule.get("tkr", 0.0))
    short_leg = float(fam["formulas"]["leg_short"][prefix])
    long_leg = evaluate(fam["formulas"]["leg_long"], {
        "W": width_mm,
        "D": depth_mm,
        "H": height_mm,
        "t": t,
        "fixed_leg": short_leg,
        "sqrt2": float(constants["sqrt2"]),
    })
    lower_notch_width = evaluate(fam["formulas"]["lower_notch"], {
        "W": width_mm,
        "D": depth_mm,
        "H": height_mm,
        "t": t,
    })
    side_depth = depth_mm - t if structure == "v1" else depth_mm
    short_back_height = height_mm
    long_back_height = height_mm - tkr

    parts = [
        {
            "part": "side",
            "component": "Side Panel",
            "qty": 2,
            "length": round(height_mm, 1),
            "width": round(side_depth, 1),
            "cut_length": round(height_mm - vr, 1),
            "cut_width": round(side_depth - eb, 1),
            "edges": "front",
        },
        {
            "part": "back_short",
            "component": "Back Panel - Short",
            "qty": 1,
            "length": round(short_back_height, 1),
            "width": round(short_leg, 1),
            "cut_length": round(short_back_height - vr, 1),
            "cut_width": round(short_leg, 1),
            "edges": "none",
        },
        {
            "part": "back_long",
            "component": "Back Panel - Long",
            "qty": 1,
            "length": round(long_back_height, 1),
            "width": round(long_leg, 1),
            "cut_length": round(long_back_height - vr, 1),
            "cut_width": round(long_leg, 1),
            "edges": "none",
        },
    ]
    return {
        "family": name,
        "prefix": prefix,
        "carcass": carcass_name,
        "parts": parts,
        "references": {
            "lower_notch_width": round(lower_notch_width, 1),
            "lower_notch_formula": fam["formulas"]["lower_notch"],
        },
        "unresolved": [
            "L-shaped top and bottom panel geometry is not resolved; do not cut as rectangles",
            "Adjustable shelf / turntable geometry and the lower-right cut remain unresolved; use lower_notch_width as the measurement reference",
        ],
    }


def decompose_diagonal_special(
    code: str,
    width_mm: float,
    depth_mm: float,
    height_mm: float,
    *,
    adjustable_shelves: int = 0,
) -> dict:
    """Return confirmed WDC panels and shaped-blank references.

    The factory-confirmed WDC size is 24 x 30 x 24.  Top, bottom, and
    adjustable shelves are reported as pentagon blanks rather than ordinary
    rectangular saw parts because their 45-degree cut is a shaped operation.
    """
    name, fam = family_for(code)
    if name != "diagonal" or fam is None or _prefix_of(code, fam) != "WDC":
        raise SpecialNotReady(f"{code} has no confirmed WDC diagonal rule")

    doc = _doc()
    prefix = _prefix_of(code, fam)
    supported = fam.get("supported_dimensions", {}).get(prefix)
    if supported:
        actual = {"W": width_mm, "H": height_mm, "D": depth_mm}
        if any(abs(actual[key] - float(supported[key])) > 0.1 for key in actual):
            raise SpecialNotReady(
                f"{code} dimensions are outside the confirmed WDC size; use CAD or measurement"
            )

    rule = doc["cabinets"][fam["carcass"][prefix]]
    ns = {
        "W": width_mm,
        "D": depth_mm,
        "H": height_mm,
        "vr": rule["vr"],
        **doc["constants"],
    }
    formulas = fam["formulas"]

    def value(key: str) -> float:
        return round(evaluate(formulas[key], ns), 1)

    side_length = value("side_length")
    side_width = value("side_width")
    side_cut_length = value("side_cut_length")
    side_cut_width = value("side_cut_width")
    back_length = value("back_length")
    back_cut_length = value("back_cut_length")
    back_width = value("back_width")
    small_back_length = value("small_back_length")
    small_back_cut_length = value("small_back_cut_length")
    small_back_width = value("small_back_width")

    parts = []
    for part, component in (("side_left", "Side Panel - Left"), ("side_right", "Side Panel - Right")):
        parts.append({
            "part": part,
            "component": component,
            "qty": 1,
            "length": side_length,
            "width": side_width,
            "cut_length": side_cut_length,
            "cut_width": side_cut_width,
            "edges": "front",
        })
    for part, component in (("back_left", "Back Panel - Left"), ("back_right", "Back Panel - Right")):
        parts.append({
            "part": part,
            "component": component,
            "qty": 1,
            "length": back_length,
            "width": back_width,
            "cut_length": back_cut_length,
            "cut_width": back_width,
            "edges": "none",
        })
    parts.append({
        "part": "back_small",
        "component": "Back Panel - Small",
        "qty": 1,
        "length": small_back_length,
        "width": small_back_width,
        "cut_length": small_back_cut_length,
        "cut_width": small_back_width,
        "edges": "none",
    })

    blank_length = value("top_bottom_length")
    blank_width = value("top_bottom_width")
    diagonal_cut_leg = round(float(doc["constants"]["wall_diagonal_cut"]), 1)
    diagonal_cut_edge = value("diagonal_cut_edge")
    cnc_parts = []
    for component, qty in (
        ("Top Panel", 1),
        ("Bottom Panel", 1),
        ("Adjustable Shelf", max(int(adjustable_shelves), 0)),
    ):
        if qty <= 0:
            continue
        cnc_parts.append({
            "component": component,
            "qty": qty,
            "length": blank_length,
            "width": blank_width,
            "cut_length": blank_length,
            "cut_width": blank_width,
            "shape": "45-degree pentagon",
            "diagonal_cut_leg": diagonal_cut_leg,
            "diagonal_cut_edge": diagonal_cut_edge,
        })
    return {
        "family": name,
        "prefix": prefix,
        "carcass": fam["carcass"][prefix],
        "parts": parts,
        "cnc_parts": cnc_parts,
        "references": {
            "diagonal_cut_leg": diagonal_cut_leg,
            "diagonal_cut_edge": diagonal_cut_edge,
            "top_bottom_blank": {
                "length": blank_length,
                "width": blank_width,
                "shape": "45-degree pentagon",
                "qty": 2,
            },
            "adjustable_shelf_blank": {
                "length": blank_length,
                "width": blank_width,
                "shape": "45-degree pentagon",
                "qty": adjustable_shelves,
            },
            "door_reference_width": value("diagonal_cut_edge"),
        },
        "unresolved": [
            "Top/bottom and adjustable shelf need the 45-degree cut, not rectangular saw placement",
            "Other WDC sizes require CAD or field measurement confirmation",
        ],
    }


def _dropped_parts(overrides: list[str]) -> set[str]:
    """修饰器 -> 要去掉的板。门本来就不在箱体件表里,no_door 不去任何板。"""
    table = {
        "no_door": set(),      # 门是引用件,箱体件表本来就没有 -> 无需去板
        "no_back": {"back"},
        "no_bottom": {"bottom"},
    }
    dropped: set[str] = set()
    for o in overrides:
        if o not in table:
            raise SpecialNotReady(f"未知修饰器 {o!r},求值器不认识就不许出料")
        dropped |= table[o]
    return dropped
