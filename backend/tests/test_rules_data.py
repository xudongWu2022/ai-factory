"""规则数据守门 —— 从 module-2 迁入 (2026-08-03,module-2 已废弃)。

这些测试盯的是**规则是否准确**,不是代码是否跑通:
每一条都把一个常数或一条公式钉在它的出处上 (厂家目录 / C26224 实物 / 知识库裁决)。
改了 rules_data/*.yaml 里的数而没有新证据,这里会炸。
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from cabinet_calculator import DEFAULT_CABINET_ITEM_RULES, resolve_cabinet_item_rule
from rules.drawers import IN, SlideUndetermined, drawer_box, get_drawer_rules, select_slide
from rules.special import (
    SpecialNotReady,
    blind_reference_dimensions,
    decompose_diagonal_special,
    decompose_partial_special,
    decompose_special,
)
from rules.special import _doc as _rules_doc


def _families():
    return _rules_doc()["special_families"]

RULES = get_drawer_rules()


# ── 订单行分类表 ────────────────────────────────────────────────────────────


def test_item_rules_come_from_yaml_not_hardcode():
    """单一真相:表在 cabinets.yaml,不在 .py 里。三引擎常数漂移过一次,别再来。"""
    assert len(DEFAULT_CABINET_ITEM_RULES) == 62
    assert all(r.get("sort_order") is not None for r in DEFAULT_CABINET_ITEM_RULES)


@pytest.mark.parametrize("code,policy,carcass", [
    # 2026-08-03 逐条对过证据的码
    ("WM3030", "allow", "micro_wall"),    # 电器柜 E 族开闸 (面积核对 124/124)
    ("MB24", "allow", "micro_base"),
    # 水槽柜:42/42 面积核对 = 标准地柜(含底板),module-2 的「无底板」停用假设已撤回
    ("FDRSB24L", "allow", "base"),
    ("1DRSB36", "allow", "base"),
    ("VSB30", "allow", "base"),
])
def test_codes_resolved_by_evidence(code, policy, carcass):
    r = resolve_cabinet_item_rule(code)
    assert r["cut_policy"] == policy and r["carcass"] == carcass


def test_carcass_only_on_real_cabinets():
    """非柜体行 (filler / panel / accessory) 不该有 carcass。"""
    for r in DEFAULT_CABINET_ITEM_RULES:
        if r["cab_type"] == "skip":
            assert r.get("carcass") is None, r["prefix"]


def test_corner_cabinets_stay_blocked():
    """转角/斜角柜几何未定,不能按直线柜出料。

    一字盲柜(BCB/WBC)已于 2026-08-03 开闸 —— 它是直线矩形柜,不在此列。
    """
    for code in ("LSCB36", "WAC2430", "CSB36"):
        assert resolve_cabinet_item_rule(code)["cut_policy"] == "skip", code


# ── 抽屉盒 ─────────────────────────────────────────────────────────────────


def test_blum_deduction_table_reproduced():
    """Blum MOVENTO p4 四档扣减表。模型 外宽 = (开口−42) + 2×dt 必须逐档命中。"""
    for dt, deduct in {16.0: 10.0, 15.0: 12.0, 13.0: 16.0, 12.0: 18.0}.items():
        opening = 800.0
        inner = opening - RULES["slides"]["blum_movento"]["inner_clearance"]
        assert inner + 2 * dt == pytest.approx(opening - deduct)


def test_salice_deduction_table_reproduced():
    """Salice F70 目录 p24 五档表 (比 Blum 多一行 14→14)。15mm→12 正是工厂给的公式。"""
    for dt, deduct in {16: 10, 15: 12, 14: 14, 13: 16, 12: 18}.items():
        icw = 800.0
        inner = icw - RULES["slides"]["salice_f70"]["inner_clearance"]
        assert inner + 2 * dt == pytest.approx(icw - deduct)


def test_construction_is_front_through_per_production_ruling():
    """2026-08-03 产线裁决:前后板通长,侧板夹中间 —— 与四家厂家目录配图相反,以产线为准。

    C26224 实物 2DRB363518T:前后板 866.4 = OW,侧板 351.0 = 381 − 2×15。
    """
    assert RULES["box"]["construction"] == "front_through"
    box = drawer_box("salice_a7555", 15, 878.4, 15, "A")
    by = {p["part"]: p for p in box["parts"]}
    assert by["drawer_front"]["length"] == pytest.approx(866.4, abs=0.1)
    assert by["drawer_side"]["length"] == pytest.approx(351.0, abs=0.1)


def test_face_stacks_fill_the_30in_opening():
    """每种抽面配置之和 = 30" = 地柜 34.5" − 踢脚 4.5"。加新配置时这里守门。"""
    for name, stack in RULES["face_stacks"].items():
        assert sum(stack) == pytest.approx(30.0), name


def test_slide_selection_table():
    """《五金_滑轨选型规则》「已确认的普通柜组合」。"""
    for w, hinge, slide in [(36, "salice", "salice_f70"), (36, "sh", "salice_f70"),
                            (30, "salice", "salice_a7555"), (24, "sh", "sh_standard")]:
        assert select_slide(w, hinge)[0] == slide, (w, hinge)


def test_corner_cabinets_refuse_linear_slide():
    for code in ("BCB36R", "LSCB36", "WAC2430"):
        with pytest.raises(SlideUndetermined):
            select_slide(36, "salice", cabinet_code=code)


def test_bottom_is_grooved_and_flagged_provisional():
    """底板必须嵌槽 (四家托底轨都要 10–13mm 离底空间给挂钩);
    槽深/板厚是暂定值 —— 件表带 provisional,拿到工厂确认前不许当准数用。"""
    b = RULES["bottom"]
    assert b["joinery"] == "grooved" and b["provisional"] is True
    bottom = next(p for p in drawer_box("salice_a7555", 18, 564, 10, "A")["parts"]
                  if p["part"] == "drawer_bottom")
    assert bottom["provisional"] is True


def test_sh_cabinet_depth_window():
    """星徽 N3F1Y 规格表 5 行 Min/Max LT 全部 = 标称+19 / 标称+55。"""
    lo, hi = RULES["slides"]["sh_standard"]["cabinet_depth_offset"]
    for skl, (mn, mx) in {305: (324, 360), 381: (400, 436), 457: (476, 512),
                          533: (552, 588), 610: (629, 665)}.items():
        assert skl + lo == mn and skl + hi == mx, skl


# ── 特殊柜求值器 (C1) ──────────────────────────────────────────────────────


def test_open_shelf_two_questions_answered_by_catalog():
    """开放柜的两个是非题由工厂目录反查结清,YAML 必须记着结论。

    背板留不留 -> 留 (138/138 areas.box = 含背板)
    封几边     -> 只封前沿 (138/138 edgeBand.box = 标准柜口径 2H+NW)
    """
    fam = _families()["open"]
    assert fam["ready"] is True and fam["ready_codes"] == ["WOS", "OSB"]
    parts = decompose_special("WOS0930", 762.0, 304.8, 762.0, adjustable_shelves=2)
    by = {p["part"]: p for p in parts}
    assert "back" in by, "开放柜必须有背板"
    assert by["side"]["edges"] == "front", "侧板只封前沿,不是四边"


def test_open_shelf_matches_standard_carcass_exactly():
    """开放柜 = 标准箱体去掉门。门是引用件 -> 件表应与同规格标准柜逐块相同。"""
    wos = decompose_special("WOS0930", 762.0, 304.8, 762.0, adjustable_shelves=2)
    assert {p["part"] for p in wos} == {"side", "top", "bottom", "back", "adjustable_shelf"}
    osb = decompose_special("OSB18", 457.2, 609.6, 876.3, adjustable_shelves=1)
    assert {p["part"] for p in osb} == {"side", "bottom", "back", "stretcher",
                                        "adjustable_shelf"}


@pytest.mark.parametrize("code,why", [
    ("ESB18", "端头斜切"),          # 同族但未开闸
    ("WES1230", "端头斜切"),
    ("LSCB36", "件表"),
    ("W3012L", "不是特殊柜"),
])
def test_unready_codes_refuse_to_produce_parts(code, why):
    """规则没齐就出数等于编数 —— 必须抛异常,且异常信息说清差什么。"""
    with pytest.raises(SpecialNotReady) as ex:
        decompose_special(code, 762.0, 304.8, 762.0)
    assert why in str(ex.value)


def test_unknown_override_refuses_rather_than_ignores():
    """求值器不认识的修饰器要炸,不能静默当没有 —— 静默会出错板。"""
    from rules.special import _dropped_parts
    with pytest.raises(SpecialNotReady):
        _dropped_parts(["no_such_modifier"])


def test_wbc_opened_door_height_turned_out_irrelevant():
    """WBC 开闸依据:前封板不在本柜生产范围,门板高对下料无影响。

    60/60 的 areas.box **与** edgeBand.box 都等于标准吊柜箱体 —— 前封板
    既不在面积也不在封边里。原来卡在「门板高度未定义」是把参考量当成了件表。
    """
    fam = _families()["blind"]
    assert fam["ready"] is True and set(fam["ready_codes"]) == {"WBC", "BCB"}
    parts = decompose_special("WBC2430L", 609.6, 304.8, 762.0, adjustable_shelves=1)
    assert {p["part"] for p in parts} == {"side", "top", "bottom", "back",
                                          "adjustable_shelf"}
    assert not any("filler" in p["part"] for p in parts), "前封板不该进件表"


def test_bcb_opened_by_per_panel_bom():
    """BCB 2026-08-03 开闸:C26224-S 物料清单有逐块板面积,14/14 吻合标准地柜。

    一字盲柜是直线矩形柜(盲区靠相邻柜遮住,柜体本身不异形),名义面积 = 实际。
    遗留:封边比标准地柜多一条 W 长的边,是哪块未知 —— 封边不改裁切尺寸,不阻塞。
    """
    parts = decompose_special("BCB45L", 1143.0, 609.6, 876.3, adjustable_shelves=1)
    assert {p["part"] for p in parts} == {"side", "bottom", "back", "stretcher",
                                          "adjustable_shelf"}


@pytest.mark.parametrize("code,why", [
    # 逐块面积拿到了,但都不足以出料 —— 理由各不相同,写在 missing 里
    ("LSCB33R", "L 形"),      # L 板整块切还是拼两块,面积说不出
    ("WAC2440R", "L 形"),
    ("CSB36", "切角"),
])
def test_corner_families_stay_blocked_despite_having_areas(code, why):
    """有逐块面积 ≠ 能出料:非矩形柜的名义面积是外接矩形或形状不定,照它出料会装不上。"""
    with pytest.raises(SpecialNotReady, match=why):
        decompose_special(code, 838.2, 609.6, 876.3)


def test_reference_formulas_are_evaluated_but_not_cut_list():
    """door_width / front_filler_width are exposed as references, not box parts."""
    fam = _families()["blind"]
    assert "door_width" in fam["formulas"]
    refs = blind_reference_dimensions("WBC2942R", 736.6, 304.8, 1066.8)
    assert refs["door_width"] == 378.0
    assert refs["front_filler_width"] == 352.6
    parts = decompose_special("WBC2430L", 609.6, 304.8, 762.0)
    assert all(p["part"] in {"side", "top", "bottom", "back",
                             "adjustable_shelf", "fixed_shelf"} for p in parts)


# ── C3 全抽柜 + 主链路接通 ──────────────────────────────────────────────────


def test_drawer_base_has_only_sides_and_back():
    """C26224 实物:2DRB303518T / 2DRB363518T 各自只出 SL/SR(侧板) + B(背板)。
    底板/拉条/层板零出现 —— 抽屉盒本身承担了这些结构。"""
    from cabinet_calculator import calculate_panels
    parts = calculate_panels(914.4, 609.6, 876.3, "base", adj_shelf=2, fixed_shelf=1,
                             carcass="drawer_base")
    assert {p["component"] for p in parts} == {"Side Panel", "Back Panel"}


def test_drawer_base_differs_from_plain_base_by_four_components():
    """同尺寸普通地柜会多出底板/拉条/层板 —— 这正是修复前每个全抽柜多出的板。"""
    from cabinet_calculator import calculate_panels
    kw = dict(width_mm=914.4, depth_mm=609.6, height_mm=876.3, cab_type="base",
              adj_shelf=1, fixed_shelf=0)
    plain = {p["component"] for p in calculate_panels(**kw, carcass="base")}
    drawer = {p["component"] for p in calculate_panels(**kw, carcass="drawer_base")}
    assert plain - drawer == {"Bottom Panel", "Stretcher", "Adjustable Shelf"}


def test_unknown_carcass_keeps_legacy_behaviour():
    """未知/缺省 carcass 不改变行为 —— 老调用方无感。"""
    from cabinet_calculator import calculate_panels, carcass_components
    assert carcass_components(None) is None and carcass_components("nope") is None
    kw = dict(width_mm=914.4, depth_mm=609.6, height_mm=876.3, cab_type="base",
              adj_shelf=1, fixed_shelf=0)
    assert calculate_panels(**kw) == calculate_panels(**kw, carcass="nope")


@pytest.mark.parametrize("code,carcass", [
    ("WOS3030", "wall"), ("OSB18", "base"),        # 开放柜
    ("WBC2430L", "wall"), ("BCB42L", "base"),      # 一字盲柜
    ("3DRB36T", "drawer_base"),                    # 全抽柜
])
def test_opened_codes_reach_the_main_path(code, carcass):
    """开闸不能只写在 special_families 里 —— 主链路的 item_rules 必须同步放行。

    坑:原来的跳过条件带 `cab_shape != "standard"`,会把 special_* 外形挡掉,
    即使 cut_policy 已是 allow。cut_policy 才是放行开关,shape 只描述外形。
    """
    r = resolve_cabinet_item_rule(code)
    assert r["cut_policy"] == "allow" and r["carcass"] == carcass


@pytest.mark.parametrize("code", ["CSB36", "ESB18"])
def test_unopened_codes_still_skip_in_main_path(code):
    assert resolve_cabinet_item_rule(code)["cut_policy"] == "skip"


@pytest.mark.parametrize("code,carcass", [("WAC2440R", "wall"), ("LSCB33R", "base")])
def test_l_corner_codes_allow_partial_output(code, carcass):
    rule = resolve_cabinet_item_rule(code)
    assert rule["cut_policy"] == "allow"
    assert rule["carcass"] is None


def test_l_corner_partial_output_keeps_confirmed_panels_only():
    result = decompose_partial_special("WAC2430", 609.6, 304.8, 762.0, structure="v1")
    assert [p["component"] for p in result["parts"]] == [
        "Side Panel", "Back Panel - Short", "Back Panel - Long"
    ]
    assert result["parts"][1]["width"] == 83.0
    assert result["parts"][2]["width"] == 532.9
    assert result["unresolved"]


def test_lscb_long_back_uses_fixed_leg_projection_and_small_back_keeps_full_height():
    result = decompose_partial_special(
        "LSCB36L", 914.4, 609.6, 876.3, structure="v1"
    )
    short_back = result["parts"][1]
    long_back = result["parts"][2]
    assert short_back["length"] == 876.3
    assert short_back["cut_length"] == 876.3
    assert long_back["length"] == 762.0
    assert long_back["cut_length"] == 762.0
    assert long_back["width"] == 737.3


def test_l_corner_exposes_lower_notch_measurement_reference():
    result = decompose_partial_special(
        "LSCB33R", 838.2, 609.6, 876.3, structure="v1"
    )
    assert result["references"] == {
        "lower_notch_width": 210.6,
        "lower_notch_formula": "W - D - t",
    }


def test_wdc2430_uses_configured_diagonal_formulas():
    result = decompose_diagonal_special(
        "WDC2430R", 609.6, 609.6, 762.0, adjustable_shelves=1
    )
    assert result["parts"][0]["cut_width"] == 285.8
    assert result["parts"][2]["width"] == 532.9
    assert result["parts"][4]["width"] == 83.0
    assert result["references"]["diagonal_cut_edge"] == 431.1
    assert result["references"]["top_bottom_blank"] == {
        "length": 573.6,
        "width": 573.6,
        "shape": "45-degree pentagon",
        "qty": 2,
    }
    assert [p["component"] for p in result["cnc_parts"]] == [
        "Top Panel", "Bottom Panel", "Adjustable Shelf"
    ]


# ── 订单备注防线 ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("note,blocked", [
    ("有特殊五金不需要固定层板", True),      # C26061 实例:层板数与目录不同
    ('修改：29"W，42"H', True),              # 柜码 33x40 实做 29x42
    ("底板开灯槽，槽宽19mm", True),          # 引擎不知道的后道加工
    ("", False), ("   ", False), (None, False),
])
def test_order_note_gate(note, blocked):
    """有备注就不自动出料。不解析中文(不可靠),只是拒绝静默通过。"""
    from cabinet_calculator import has_blocking_note
    assert (has_blocking_note(note) is not None) is blocked


def test_note_gate_blocks_row_end_to_end(tmp_path):
    """整链路:带备注的行进 skipped 且原文可见,无备注的行照常出料。"""
    import pandas as pd
    from cabinet_calculator import process_order

    def row(no, item, w, h, d, note):
        return {"Cabinet No.": no, "ABC Item": item, 'W"': w, 'H"': h, 'D"': d,
                "Qty": 1, "Adjustable Shelf Qty": 1, "Fixed Shelf Qty": 0, "备注": note}

    src = tmp_path / "order.xlsx"
    pd.DataFrame([
        row(1, "BCB42L", 42, 34.5, 24, "有特殊五金不需要固定层板"),
        row(2, "WBC3340R", 33, 40, 12, ""),
    ]).to_excel(src, index=False)
    # process_order(include_skipped_items=True) -> (df, breakdown, skipped, cnc, extras)
    parts_df, _breakdown, skipped, *_ = process_order(
        str(src), str(tmp_path / "parts.xlsx"), include_skipped_items=True
    )

    blocked = [s for s in skipped if s["cut_policy"] == "note"]
    assert len(blocked) == 1 and blocked[0]["item"] == "BCB42L"
    assert "不需要固定层板" in blocked[0]["reason"], "备注原文必须可见"
    assert set(parts_df["cab_id"]) == {"WBC3340R"}, "无备注的行应照常出料"
