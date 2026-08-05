#!/usr/bin/env python3
"""
Cabinet Panel Calculator v2 — Batch Order Processing

Reads an order Excel with columns:
  Cabinet No., ABC Item, W", H", D", Qty, Type,
  Adjustable Shelf Qty, Fixed Shelf Qty

Outputs a parts list (parts.xlsx) with every individual board piece
needed for all cabinets, ready for the cutting engine.

Units: Input is inches, all internal calculations and output are in mm.
Precision: 1 decimal place (× 25.4 conversion).

Cabinet Types:
  wall  — Wall cabinet  (吊柜): top+bottom, no stretchers
  base  — Base cabinet  (地柜): bottom only, 2 stretchers, no top
  tall  — Tall cabinet  (高柜): top+bottom, no stretchers

Construction (t = board thickness, 18mm by default but selectable per order
or per order row — drawers typically run 15mm):
  - Side panels wrap everything (outermost)
  - Back panel wraps top/bottom (sits behind them)
  - Back panel slides into 3mm grooves on each side panel → back panel width = W - 2t + 6
  - Top/bottom sit between side panels → width = W - 2t
  - Top/bottom depth = D - t (back panel thickness; same board as the carcass)
"""

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

import pandas as pd
import yaml

# ─── Constants (mm) ─────────────────────────────────────
DEFAULT_BOARD_THICKNESS = 18.0   # 板材厚度默认值 (柜体标准 18mm)
# 历史名字,保留给仍按模块常量读厚度的调用方。真正的厚度是每个零件自带的
# ``thickness`` 属性,由订单设置或订单行的厚度列决定 —— 抽屉 15mm 和柜体
# 18mm 可以在同一张订单里共存。
BOARD_THICKNESS = DEFAULT_BOARD_THICKNESS
MIN_BOARD_THICKNESS = 3.0
MAX_BOARD_THICKNESS = 50.0
GROOVE_DEPTH = 3.0           # 通槽深度 (each side)
SHELF_INSET = 20.0           # 活动层板前方内缩
# 活动层板裁切长度还要额外让 2mm，避免装配时卡住。
ADJUSTABLE_SHELF_SIDE_CLEARANCE = 2.0
STRETCHER_DEPTH = 100.6      # 拉条深度 (4" − 1mm 封边),同 608.6/303.8 的扣封边规则
# 踢脚线高度 4.5"。曾默认跟拉条同高 (100.6), 2026-08-03 由 C26224 裁决为 114.3:
# 地柜背板高实物 762.0 = 876.3 - 114.3 (出现 7 次); 按 100.6 会得到 775.7, 零出现。
# 拉条仍是 100.6 —— 两者本来就不是同一个尺寸。
DEFAULT_TOE_KICK_HEIGHT = 114.3
INCHES_TO_MM = 25.4
WALL_VERTICAL_CUT_REDUCTION = 2.0  # wall side/back panels are cut 2mm short in height
# Edge-banding allowance: loaded from config/board_config.json
from config.board_config_loader import BOARD_CFG
from cutting.grain import GRAIN_LG, GRAIN_NONE, GRAIN_SG
EDGE_BAND_THICKNESS = BOARD_CFG.EDGE_BAND_THICKNESS

# ─── Box Color (driven by Supabase box_colors table) ────
DEFAULT_BOX_COLOR = "WhiteBirch"
STANDALONE_BOARD_CAB_ID = "单独板子裁切"
STANDALONE_BOARD_COMPONENT = "Standalone Board"


def load_box_colors() -> dict:
    """
    Load valid box colors from Supabase. Returns a dict mapping multiple
    aliases (key, name_en, name_zh, name_es — all lowercased) → key.
    Falls back to a minimal default registry if Supabase is unreachable.
    """
    fallback = {
        "whitebirch": "WhiteBirch",
        "white birch plywood": "WhiteBirch",
        "white birch plywood 18mm": "WhiteBirch",
        "白桦木胶合板": "WhiteBirch",
        "contrachapado de abedul blanco": "WhiteBirch",
        "whitemelamine": "WhiteMelamine",
        "white melamine plywood": "WhiteMelamine",
        "white melamine plywood 18mm": "WhiteMelamine",
        "白色三聚氰胺板": "WhiteMelamine",
        "melamina blanca": "WhiteMelamine",
    }
    try:
        # Local import so this module can still be imported in tooling without supabase deps
        from config.supabase_client import supabase
        result = supabase.table("box_colors").select("*").eq("is_active", True).execute()
        if not result.data:
            return fallback
        alias_map: dict = {}
        for row in result.data:
            key = row["key"]
            for alias in (row.get("key"), row.get("name_en"), row.get("name_zh"), row.get("name_es")):
                if alias:
                    alias_map[str(alias).strip().lower()] = key
        return alias_map or fallback
    except Exception:
        return fallback


def load_box_grain_flags() -> dict[str, bool]:
    """Return ``box_color key -> has directional grain``.

    Custom colours default to directional grain when an older deployment does
    not expose the new column yet. This is the safe production behaviour: it
    prevents an optimizer from rotating an unknown woodgrain sheet freely.
    """
    fallback = {"WhiteBirch": False, "WhiteMelamine": False}
    try:
        from config.supabase_client import supabase
        result = (
            supabase.table("box_colors")
            .select("key,has_grain")
            .eq("is_active", True)
            .execute()
        )
        rows = result.data or []
        if not rows:
            return fallback
        return {
            str(row["key"]): bool(row.get("has_grain", True))
            for row in rows
            if row.get("key")
        }
    except Exception:
        return fallback


GRAIN_COMPONENT_ALIASES = {
    "side panel": "Side Panel",
    "side": "Side Panel",
    "侧板": "Side Panel",
    "back panel": "Back Panel",
    "backboard": "Back Panel",
    "back board": "Back Panel",
    "背板": "Back Panel",
    "top panel": "Top Panel",
    "top": "Top Panel",
    "顶板": "Top Panel",
    "bottom panel": "Bottom Panel",
    "bottom": "Bottom Panel",
    "底板": "Bottom Panel",
    "adjustable shelf": "Adjustable Shelf",
    "活动层板": "Adjustable Shelf",
    "fixed shelf": "Fixed Shelf",
    "固定层板": "Fixed Shelf",
    "shelf": "Adjustable Shelf",
    "stretcher": "Stretcher",
    "拉条": "Stretcher",
}


def parse_grain_direction(value, *, row: int, field: str, default: str | None = None) -> str:
    raw = "" if value is None or pd.isna(value) else str(value).strip().upper()
    if not raw or raw == "NAN":
        if default is not None:
            return default
        raise ValueError(f"Excel row {row}: {field} is required for directional woodgrain")
    if raw not in {GRAIN_LG, GRAIN_SG}:
        raise ValueError(f"Excel row {row}: {field} must be LG or SG, got {value!r}")
    return raw


def has_explicit_grain_direction(value) -> bool:
    """Return whether an Excel cell explicitly supplies LG/SG input.

    Grain intent belongs to the order row, not only to the Box Color registry.
    A shop may leave Box Color blank (therefore using the default material) but
    still require a directional cut for that row.
    """
    if value is None:
        return False
    try:
        if pd.isna(value):
            return False
    except (TypeError, ValueError):
        pass
    return str(value).strip().upper() not in {"", "NAN"}


def parse_grain_overrides(value, *, row: int) -> dict[str, str]:
    raw = "" if value is None or pd.isna(value) else str(value).strip()
    if not raw:
        return {}
    overrides: dict[str, str] = {}
    for entry in re.split(r"[;；,，]+", raw):
        entry = entry.strip()
        if not entry:
            continue
        pair = re.split(r"[=:：]", entry, maxsplit=1)
        if len(pair) != 2:
            raise ValueError(
                f"Excel row {row}: invalid Grain Overrides entry {entry!r}; use Component=LG/SG"
            )
        component_raw, direction_raw = pair
        component = GRAIN_COMPONENT_ALIASES.get(component_raw.strip().lower())
        if not component:
            raise ValueError(
                f"Excel row {row}: unknown Grain Overrides component {component_raw.strip()!r}"
            )
        overrides[component] = parse_grain_direction(
            direction_raw, row=row, field=f"Grain Overrides ({component})"
        )
    return overrides


def normalize_box_color(value, alias_map: dict) -> tuple[str, bool]:
    """Normalize an Excel cell into a canonical box_color key.

    Returns (key, is_default). is_default=True means the cell was empty
    and we fell back to the default color.

    Matching strategy (first wins):
      1. Exact lowercase match against alias_map
      2. Strip trailing thickness suffixes (e.g. "18mm", '3/4"') and retry
      3. Substring match: check if any known alias is contained in the
         input or vice-versa
    """
    s = "" if value is None else str(value).strip()
    if not s or s.lower() == "nan":
        return DEFAULT_BOX_COLOR, True

    s_lower = s.lower()

    # 1. Direct match
    key = alias_map.get(s_lower)
    if key:
        return key, False

    # 2. Strip common trailing thickness / dimension suffixes and retry
    #    e.g. "White melamine plywood 18mm" → "White melamine plywood"
    cleaned = re.sub(
        r'[\s,\-]*\d+(\.\d+)?\s*(mm|cm|"|in|inch(es)?)\s*$',
        "", s, flags=re.IGNORECASE,
    ).strip()
    if cleaned and cleaned.lower() != s_lower:
        key = alias_map.get(cleaned.lower())
        if key:
            return key, False

    # 3. Substring fallback: any known alias wholly inside the input,
    #    or the input wholly inside a known alias
    for alias, k in alias_map.items():
        if alias in s_lower or s_lower in alias:
            return k, False

    return s, False  # caller validates against alias_map for unknowns

# ─── Default dimensions (mm) ────────────────────────────
WALL_DEFAULT_DEPTH = 304.8      # 12"
BASE_DEFAULT_DEPTH = 609.6      # 24"
BASE_DEFAULT_HEIGHT = 876.3     # 34.5"
TALL_DEFAULT_DEPTH = 609.6      # 24"
TALL_DEFAULT_HEIGHT = 2387.6    # 94"


def parse_imperial(val) -> float:
    """
    Parse an imperial dimension value that may be:
      - A plain number: 24, 12.5
      - A fractional string: '26 3/16', '34 1/2', '3/4'
      - NaN, None, 0, or empty string → 0.0
    Returns the value as a float (in inches).
    """
    if val is None:
        return 0.0
    if isinstance(val, (int, float)):
        import math
        return 0.0 if math.isnan(val) else float(val)

    s = str(val).strip()
    if not s or s.lower() == 'nan':
        return 0.0

    # Try direct float first (handles "24", "12.5", etc.)
    try:
        return float(s)
    except ValueError:
        pass

    # Handle fractional: "26 3/16" or "3/4"
    parts = s.split()
    total = 0.0
    for part in parts:
        if '/' in part:
            # fraction like "3/16"
            num, den = part.split('/', 1)
            total += float(num) / float(den)
        else:
            total += float(part)
    return total


def r1(val: float) -> float:
    """Round to 1 decimal place."""
    return round(val, 1)


VALID_CABINET_TYPES = ("wall", "base", "tall")
CUTTABLE_CABINET_TYPES = ("wall", "base", "tall")
CabinetStructure = Literal["v1", "v2"]


def normalize_cabinet_structure(value) -> CabinetStructure:
    """Normalize a structure selector; unknown or missing values use legacy v2."""
    return "v1" if str(value or "").strip() == "v1" else "v2"


def normalize_toe_kick_height(value) -> float:
    """Normalize the base-cabinet back-panel toe-kick reduction in mm."""
    try:
        height = float(value)
    except (TypeError, ValueError):
        return DEFAULT_TOE_KICK_HEIGHT
    return round(height, 1) if 0 <= height <= 300 else DEFAULT_TOE_KICK_HEIGHT


# Accepted spellings of the optional per-row thickness column, already
# lowercased and stripped of quotes by the callers.
# 订单备注列。备注里常写覆盖标准配置的指令,且全是中文自由文本 —— 见 has_blocking_note。
NOTE_COLUMN_ALIASES = frozenset({
    "备注", "备 注", "note", "notes", "remark", "remarks", "comment", "comments",
    "说明", "特殊说明", "特殊要求", "special", "special note", "special notes",
})


def has_blocking_note(value) -> str | None:
    """订单行有非空备注时返回原文,否则 None。

    为什么拦:C26061 那单的备注里藏着三类会让引擎**静默出错板**的指令 ——
      「有特殊五金不需要固定层板」 -> 层板数与目录不同
      「修改:29"W,42"H」        -> 柜码是 33x40,实做 29x42,按码查目录会错
      「底板开灯槽,距前沿 1 1/2",槽宽 19mm」 -> 引擎不知道的后道加工
    这些都不报错,只是默默出错的板。

    这里**不解析中文**(不可靠),只是拒绝静默通过:把原文抛给人看一眼。
    """
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    text = str(value).replace("\n", " ").strip()
    return text or None


THICKNESS_COLUMN_ALIASES = frozenset({
    "thickness", "thickness (mm)", "thickness mm", "board thickness",
    "板厚", "厚度", "板材厚度", "板件厚度",
})


def normalize_board_thickness(value, default: float | None = DEFAULT_BOARD_THICKNESS) -> float | None:
    """Normalize a board thickness (板材厚度) in mm; bad values fall back to ``default``.

    Thickness drives every derived carcass dimension (``W - t*2``, ``D - t``),
    so a silently wrong value would cut a whole order wrong. Anything outside
    3–50mm is treated as a typo rather than an intentional spec.
    """
    try:
        thickness = float(value)
    except (TypeError, ValueError):
        return default
    if not MIN_BOARD_THICKNESS <= thickness <= MAX_BOARD_THICKNESS:
        return default
    return round(thickness, 1)

# 订单行分类表 —— 单一真相在 rules/rules_data/cabinets.yaml 的 `item_rules`。
# 2026-08-03 从本文件的硬编码列表迁出:三个引擎各存一份常数已经漂移过一次
# (拉条深 76.2 vs 100.6),规则改成数据 + 测试守门,避免第二次。
_RULES_YAML = Path(__file__).parent / "rules" / "rules_data" / "cabinets.yaml"


@lru_cache(maxsize=1)
def _rules_document() -> dict:
    with _RULES_YAML.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _default_cabinet_item_rules() -> list[dict]:
    """YAML 的 item_rules 转成本模块历来的 dict 形状 (调用方无感)。"""
    return [
        {
            "prefix": r["prefix"],
            "cab_type": r["cab_type"],
            "cab_shape": r["cab_shape"],
            "cut_policy": r["cut_policy"],
            "skip_reason": r.get("skip_reason"),
            "sort_order": r["sort_order"],
            # carcass: 该码对应哪种箱体 (拆板规则见 cabinets.yaml 的 cabinets 段)。
            # 非柜体行 (filler/panel/accessory) 没有这个字段。
            "carcass": r.get("carcass"),
        }
        for r in _rules_document()["item_rules"]
    ]


DEFAULT_CABINET_ITEM_RULES = _default_cabinet_item_rules()


def _normalize_rule_prefix(value: str) -> str:
    return str(value or "").strip().upper()


def _sort_cabinet_item_rules(rules: list[dict]) -> list[dict]:
    return sorted(
        [r for r in rules if r.get("prefix")],
        key=lambda r: (len(_normalize_rule_prefix(r.get("prefix", ""))), -int(r.get("sort_order") or 0)),
        reverse=True,
    )


def load_cabinet_item_rules() -> list[dict]:
    """Load cabinet classification rules from Supabase, falling back to defaults."""
    try:
        from config.supabase_client import supabase
        result = (
            supabase.table("cabinet_item_rules")
            .select("prefix,cab_type,cab_shape,cut_policy,skip_reason,sort_order,is_active")
            .eq("is_active", True)
            .execute()
        )
        rows = result.data or []
        if rows:
            return _sort_cabinet_item_rules(DEFAULT_CABINET_ITEM_RULES + rows)
    except Exception:
        pass
    return _sort_cabinet_item_rules(DEFAULT_CABINET_ITEM_RULES)


def resolve_cabinet_item_rule(abc_item: str, rules: list[dict] | None = None) -> dict | None:
    s = _normalize_rule_prefix(abc_item)
    if not s:
        return None
    for rule in rules or load_cabinet_item_rules():
        prefix = _normalize_rule_prefix(rule.get("prefix", ""))
        if prefix and s.startswith(prefix):
            return {
                "prefix": prefix,
                "cab_type": str(rule.get("cab_type", "")).strip().lower(),
                "cab_shape": str(rule.get("cab_shape", "standard")).strip().lower(),
                "cut_policy": str(rule.get("cut_policy", "allow")).strip().lower(),
                "skip_reason": rule.get("skip_reason"),
                # 该码对应哪种箱体 (cabinets.yaml 的 cabinets 段)。非柜体行为 None。
                # Supabase 覆盖行没有这一列 -> 也是 None,与迁出前行为一致。
                "carcass": rule.get("carcass"),
            }
    return None


def detect_cabinet_type(abc_item: str) -> str:
    """
    Auto-detect cabinet type from ABC Item code prefix.
    W... = wall, B/SB/DB... = base, T/UT... = tall, default = wall.
    Only used as fallback when Type column is missing.
    """
    s = str(abc_item).strip().upper()
    if s.startswith(("B", "SB", "DB", "?")):
        return "base"
    if s.startswith(("T", "UT")):
        return "tall"
    # W, WAC, RFW, etc. → default to wall
    return "wall"


def _normalized_sheet_name(name: str) -> str:
    return re.sub(r"[\s_-]+", "", str(name)).lower()


def _find_optional_sheet(workbook: pd.ExcelFile, aliases: set[str]) -> str | None:
    normalized_aliases = {_normalized_sheet_name(alias) for alias in aliases}
    return next(
        (name for name in workbook.sheet_names if _normalized_sheet_name(name) in normalized_aliases),
        None,
    )


def _load_cut_dimension_rows(
    order_path: str,
    sheet_aliases: set[str],
    *,
    include_match_columns: bool = False,
) -> tuple[list[dict], list[dict]]:
    try:
        workbook = pd.ExcelFile(order_path)
    except Exception:
        return [], []

    sheet_name = _find_optional_sheet(workbook, sheet_aliases)
    if not sheet_name:
        return [], []

    df = pd.read_excel(workbook, sheet_name=sheet_name)
    df.columns = [str(c).replace("\n", " ").strip() for c in df.columns]
    column_map = {}
    for column in df.columns:
        normalized = column.lower().replace('"', "").replace("'", "").strip()
        if include_match_columns and normalized in ("part id", "part_id"):
            column_map["part_id"] = column
        elif include_match_columns and normalized in ("cab id", "cabinet id", "cab_id", "cabinet"):
            column_map["cab_id"] = column
        elif include_match_columns and normalized in ("component", "part", "part name"):
            column_map["component"] = column
        elif normalized in ("cut length (mm)", "cut length", "cut_length"):
            column_map["cut_length"] = column
        elif normalized in ("cut width (mm)", "cut width", "cut_width"):
            column_map["cut_width"] = column
        elif normalized in ("qty", "quantity"):
            column_map["qty"] = column
        elif normalized in THICKNESS_COLUMN_ALIASES:
            column_map["thickness"] = column
        elif normalized in ("box color", "boxcolor", "color", "颜色", "颜 色"):
            column_map["color"] = column
        elif normalized in ("grain direction", "graindirection", "grain_direction", "纹路方向", "木纹方向"):
            column_map["grain_direction"] = column

    specs: list[dict] = []
    rejected: list[dict] = []
    for index, row in df.iterrows():
        raw_length = row.get(column_map.get("cut_length", ""), "")
        raw_width = row.get(column_map.get("cut_width", ""), "")
        raw_qty = row.get(column_map.get("qty", ""), "")
        if all(pd.isna(value) or str(value).strip() == "" for value in (raw_length, raw_width, raw_qty)):
            continue
        try:
            cut_length = float(row[column_map["cut_length"]])
            cut_width = float(row[column_map["cut_width"]])
            qty = int(row.get(column_map.get("qty", ""), 1) or 1)
            if cut_length <= 0 or cut_width <= 0 or qty <= 0:
                raise ValueError("Cut Length, Cut Width, and Qty must be positive")
        except (KeyError, TypeError, ValueError) as exc:
            rejected.append({"row": int(index) + 2, "reason": str(exc)})
            continue

        # Thickness is optional on both sheets. ``None`` means "not stated",
        # which the caller resolves to the order-level default; on the pre-cut
        # sheet it also means "match any thickness".
        raw_thickness = row.get(column_map.get("thickness", ""), None)
        thickness = (
            None if raw_thickness is None or pd.isna(raw_thickness) or str(raw_thickness).strip() == ""
            else normalize_board_thickness(raw_thickness, default=None)
        )

        specs.append({
            "row": int(index) + 2,
            "part_id": str(row.get(column_map.get("part_id", ""), "") or "").strip(),
            "cab_id": str(row.get(column_map.get("cab_id", ""), "") or "").strip(),
            "component": str(row.get(column_map.get("component", ""), "") or "").strip(),
            "cut_length": round(cut_length, 1),
            "cut_width": round(cut_width, 1),
            "qty": qty,
            "thickness": thickness,
            "color": str(row.get(column_map.get("color", ""), "") or "").strip(),
            "grain_direction": str(
                row.get(column_map.get("grain_direction", ""), "") or ""
            ).strip(),
        })
    return specs, rejected


def load_pre_cut_parts(order_path: str) -> tuple[list[dict], list[dict]]:
    """Load optional pre-cut boards from the ``Pre-Cut Parts`` worksheet.

    Dimensions must be the final saw-cut dimensions in millimetres. Cabinet ID,
    component, and colour are optional match refinements; cut length, cut width,
    and quantity are required.
    """
    return _load_cut_dimension_rows(
        order_path,
        {"Pre-Cut Parts", "precutparts"},
        include_match_columns=True,
    )


def is_stretcher_dimension(value) -> bool:
    """拉条宽度判定 (100.6mm ±0.1)。"""
    try:
        return abs(float(value) - STRETCHER_DEPTH) <= 0.1
    except (TypeError, ValueError):
        return False


def classify_standalone_board(cut_length: float, cut_width: float) -> tuple[str, float, float]:
    """单独板子裁切行 → (部件名, 裁切长, 裁切宽)。

    这张表只有长/宽/数量三列,没有部件列,所以拉条只能按尺寸认:两个尺寸里
    任意一个是 100.6 就是拉条。三个算法都靠 ``cut_width`` 认拉条
    (``_is_stretcher_width``),所以 100.6 落在长度列时要转到宽度方向,
    否则拉条会被当成普通板混进主排版。
    """
    if not (is_stretcher_dimension(cut_length) or is_stretcher_dimension(cut_width)):
        return STANDALONE_BOARD_COMPONENT, cut_length, cut_width
    if not is_stretcher_dimension(cut_width):
        cut_length, cut_width = cut_width, cut_length
    return "Stretcher", cut_length, cut_width


def load_standalone_board_parts(order_path: str) -> tuple[list[dict], list[dict]]:
    """Load extra boards that should be added directly to the saw-cut plan."""
    return _load_cut_dimension_rows(
        order_path,
        {
            "单独板子裁切",
            "单独板材裁切",
            "Standalone Board Cutting",
            "Standalone Boards",
            "Single Board Cutting",
            "Single Boards",
            "Individual Board Cutting",
        },
    )


def apply_pre_cut_parts(records: list[dict], specs: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """Remove pre-cut records using exact final-cut dimensions (±0.1mm)."""
    removed_ids: set[str] = set()
    matched: list[dict] = []
    unmatched: list[dict] = []

    def matches(spec: dict, record: dict) -> bool:
        if spec["part_id"] and spec["part_id"].casefold() != str(record.get("part_id", "")).casefold():
            return False
        if spec["cab_id"] and spec["cab_id"].casefold() != str(record.get("cab_id", "")).casefold():
            return False
        if spec["component"] and spec["component"].casefold() != str(record.get("component", "")).casefold():
            return False
        if spec["color"] and spec["color"].casefold() != str(record.get("color", "")).casefold():
            return False
        if spec.get("thickness") is not None:
            record_thickness = record.get("thickness")
            if record_thickness is None or abs(float(record_thickness) - spec["thickness"]) > 0.05:
                return False
        length = float(record.get("cut_length", record["Height"]))
        width = float(record.get("cut_width", record["Width"]))
        direct = abs(length - spec["cut_length"]) <= 0.1 and abs(width - spec["cut_width"]) <= 0.1
        rotated = abs(length - spec["cut_width"]) <= 0.1 and abs(width - spec["cut_length"]) <= 0.1
        return direct or rotated

    for spec in specs:
        candidates = [record for record in records if record["part_id"] not in removed_ids and matches(spec, record)]
        take = min(spec["qty"], len(candidates))
        for record in candidates[:take]:
            removed_ids.add(record["part_id"])
            matched.append({
                **record,
                "source_row": spec["row"],
                "reason": "Already cut; excluded from this cutting plan",
            })
        if take < spec["qty"]:
            unmatched.append({
                **spec,
                "matched_qty": take,
                "unmatched_qty": spec["qty"] - take,
                "reason": "No matching decomposed part available to exclude",
            })

    return [record for record in records if record["part_id"] not in removed_ids], matched, unmatched



# YAML 件表的 part 名 -> 本模块的 component 名
_PART_TO_COMPONENT = {
    "side": "Side Panel", "top": "Top Panel", "bottom": "Bottom Panel",
    "back": "Back Panel", "stretcher": "Stretcher",
    "adjustable_shelf": "Adjustable Shelf", "fixed_shelf": "Fixed Shelf",
}


@lru_cache(maxsize=None)
def carcass_components(carcass: str | None) -> frozenset[str] | None:
    """该箱体该出哪些板。None = 沿用按 cab_type 的老逻辑(未知箱体不改变行为)。

    全抽柜就是靠这个闸门去掉底板/拉条/层板的:C26224 实物里 2DRB 只有侧板+背板。
    """
    if not carcass:
        return None
    rule = _rules_document()["cabinets"].get(carcass)
    if rule is None:
        return None
    return frozenset(_PART_TO_COMPONENT[p["part"]] for p in rule["parts"])


def calculate_panels(
    width_mm: float,
    depth_mm: float,
    height_mm: float,
    cab_type: str,
    adj_shelf: int,
    fixed_shelf: int,
    cab_id: str = "",
    color: str = DEFAULT_BOX_COLOR,
    structure: CabinetStructure = "v2",
    toe_kick_height_mm: float = DEFAULT_TOE_KICK_HEIGHT,
    board_thickness_mm: float = DEFAULT_BOARD_THICKNESS,
    has_grain: bool = False,
    grain_direction: str = GRAIN_LG,
    grain_overrides: dict[str, str] | None = None,
    carcass: str | None = None,
    front_filler_present: bool = False,
) -> list[dict]:
    """
    Calculate all board pieces for a single cabinet.

    ``board_thickness_mm`` applies to the whole carcass, back panel included,
    and is stamped onto every returned piece so the cutting engines can keep
    different thicknesses on separate sheets.

    Returns a list of dicts, each representing one piece type:
      {part_id, component, length, width, qty, cab_type, cab_id, thickness}
    """
    W = width_mm
    D = depth_mm
    H = height_mm
    t = normalize_board_thickness(board_thickness_mm)
    g = GROOVE_DEPTH
    structure = normalize_cabinet_structure(structure)
    toe_kick_height_mm = normalize_toe_kick_height(toe_kick_height_mm)
    grain_overrides = grain_overrides or {}
    # 箱体件表闸门(rules_data/cabinets.yaml)。None -> 沿用按 cab_type 的老逻辑。
    allowed = carcass_components(carcass)
    def wants(component: str) -> bool:
        return allowed is None or component in allowed

    parts = []
    eb = EDGE_BAND_THICKNESS
    front_filler_thickness = t if front_filler_present else 0.0
    vertical_cut_reduction = WALL_VERTICAL_CUT_REDUCTION if cab_type == "wall" else 0.0

    # ── Side Panels (左右侧板) ── always 2; front edge banded
    side_depth = D - t if structure == "v1" else D
    # 2026-08-03 C26224 裁决: 高柜侧板实物 1828.8 = 全高 (TP307218T, 72"),
    # 不扣踢脚 —— 踢脚是侧板下部开缺口, 不缩板高。原「tall 扣踢脚」零实物出现。
    side_height = H
    parts.append({
        "component": "Side Panel",
        "length": r1(side_height),
        "width": r1(side_depth),
        "cut_length": r1(side_height - vertical_cut_reduction),
        "cut_width": r1(side_depth - eb),
        "qty": 2,
    })

    # ── Top Panel (顶板) ── wall & tall only; front edge banded
    if cab_type in ("wall", "tall") and wants("Top Panel"):
        parts.append({
            "component": "Top Panel",
            "length": r1(W - t * 2),           # W - 2t
            "width": r1(D - t),                 # D - t
            "cut_length": r1(W - t * 2),
            "cut_width": r1(D - t - eb),
            "qty": 1,
        })

    # ── Bottom Panel (底板) ── all types; front edge banded
    if wants("Bottom Panel"):
        parts.append({
            "component": "Bottom Panel",
            "length": r1(W - t * 2),           # W - 2t
            "width": r1(D - t),                 # D - t
            "cut_length": r1(W - t * 2),
            "cut_width": r1(D - t - eb),
            "qty": 1,
        })

    # ── Back Panel (背板) ── all types, +6mm for grooves; no banding
    back_width = W if structure == "v1" else W - t * 2 + g * 2
    # 2026-08-03 C26224 裁决: 只有 base 背板止于踢脚上沿 (762.0 = 876.3 - 114.3);
    # tall 背板实物 1828.8 = 全高。原「base/tall 都扣」中 tall 那半零实物出现。
    back_height = H - toe_kick_height_mm if cab_type == "base" else H
    parts.append({
        "component": "Back Panel",
        "length": r1(back_height),
        "width": r1(back_width),
        "cut_length": r1(back_height - vertical_cut_reduction),
        "cut_width": r1(back_width),
        "qty": 1,
    })

    # ── Stretcher Rails (拉条) ── base only, × 2; no banding
    if cab_type == "base" and wants("Stretcher"):
        parts.append({
            "component": "Stretcher",
            "length": r1(W - t * 2),           # W - 2t
            "width": STRETCHER_DEPTH,            # 100.6
            "cut_length": r1(W - t * 2),
            "cut_width": STRETCHER_DEPTH,
            "qty": 2,
        })

    # ── Adjustable Shelves (活动层板) ── 20mm inset; front closure consumes one t; all 4 edges banded; 2mm total side clearance
    if adj_shelf > 0 and wants("Adjustable Shelf"):
        parts.append({
            "component": "Adjustable Shelf",
            "length": r1(W - t * 2 - ADJUSTABLE_SHELF_SIDE_CLEARANCE), # W - 2t - 2mm clearance
            "width": r1(D - t - SHELF_INSET - front_filler_thickness),
            "cut_length": r1(W - t * 2 - 2 * eb - ADJUSTABLE_SHELF_SIDE_CLEARANCE),
            "cut_width": r1(D - t - SHELF_INSET - front_filler_thickness - 2 * eb),
            "qty": adj_shelf,
        })

    # ── Fixed Shelves (固定层板) ── no inset; front edge banded
    if fixed_shelf > 0 and wants("Fixed Shelf"):
        parts.append({
            "component": "Fixed Shelf",
            "length": r1(W - t * 2),           # W - 2t
            "width": r1(D - t - front_filler_thickness),
            "cut_length": r1(W - t * 2),
            "cut_width": r1(D - t - front_filler_thickness - eb),
            "qty": fixed_shelf,
        })

    # Tag each part with cabinet info
    for p in parts:
        p["cab_type"] = cab_type
        p["cab_id"] = cab_id
        p["color"] = color
        p["thickness"] = t
        if has_grain:
            # Side/back follow the cabinet row. Horizontal carcass pieces use
            # LG by default and can be overridden component by component.
            base_direction = (
                grain_direction
                if p["component"] in {"Side Panel", "Back Panel"}
                else GRAIN_LG
            )
            resolved_direction = grain_overrides.get(p["component"], base_direction)
            p.update({
                "has_grain": True,
                "grain_direction": resolved_direction,
                "grain_axis": "length" if resolved_direction == GRAIN_LG else "width",
                "grain_locked": True,
                "grain_rotated": False,
            })
        else:
            p.update({
                "has_grain": False,
                "grain_direction": GRAIN_NONE,
                "grain_axis": "none",
                "grain_locked": False,
                "grain_rotated": False,
            })

    return parts


def process_order(
    order_path: str,
    output_path: str = None,
    include_skipped_items: bool = False,
    structure: CabinetStructure = "v2",
    toe_kick_height_mm: float = DEFAULT_TOE_KICK_HEIGHT,
    board_thickness_mm: float = DEFAULT_BOARD_THICKNESS,
):
    """
    Read an order Excel, calculate all panels for every cabinet,
    and output a flat parts list. An optional order column named ``CNC``,
    ``CNC Parts`` may contain semicolon-separated English component names
    (for example ``Back Panel; Bottom Panel; Side Panel``). Those pieces
    are removed from the saw-cut parts list and returned in ``cnc_parts``.

    Thickness resolves per row: an optional ``Thickness`` / ``板厚`` column
    wins, otherwise ``board_thickness_mm`` applies. One order can therefore
    mix 18mm carcasses with 15mm drawer boxes; the cutting engines keep the
    two on separate sheets.

    Args:
        order_path: Path to the order .xlsx file.
        output_path: Where to save parts.xlsx. If None, saves next to order file.
        include_skipped_items: When True, also return skipped rows with unsupported cabinet types.
        board_thickness_mm: Order-level default board thickness in mm.

    Returns:
        Tuple of (DataFrame with all parts, cabinet_breakdown dict).
        When include_skipped_items=True, returns
        (DataFrame, cabinet_breakdown dict, skipped_items list).
        cabinet_breakdown maps cab_id -> {cab_type, count, parts:[{part_id,component,Height,Width}]}
    """
    structure = normalize_cabinet_structure(structure)
    toe_kick_height_mm = normalize_toe_kick_height(toe_kick_height_mm)
    default_thickness = normalize_board_thickness(board_thickness_mm)
    df = pd.read_excel(order_path)
    pre_cut_specs, pre_cut_rejected = load_pre_cut_parts(order_path)
    standalone_specs, standalone_rejected = load_standalone_board_parts(order_path)

    # Normalize column names (strip whitespace and newlines)
    df.columns = [c.replace("\n", " ").strip() for c in df.columns]

    # Detect column names (flexible matching)
    col_map = {}
    for c in df.columns:
        cl = c.lower().replace('"', '').replace("'", "").strip()
        if cl in ("w", "w\""):
            col_map["W"] = c
        elif cl in ("h", "h\""):
            col_map["H"] = c
        elif cl in ("d", "d\""):
            col_map["D"] = c
        elif cl in ("qty",):
            col_map["Qty"] = c
        elif "adjustable" in cl and "shelf" in cl:
            col_map["AdjShelf"] = c
        elif "fixed" in cl and "shelf" in cl:
            col_map["FixedShelf"] = c
        elif cl == "type":
            col_map["Type"] = c
        elif cl in ("cabinet no.", "cabinet no", "no.", "no"):
            col_map["CabNo"] = c
        elif cl in ("abc item", "item"):
            col_map["Item"] = c
        elif ("box" in cl and "color" in cl) or cl in ("color", "颜色", "颜 色"):
            col_map["BoxColor"] = c
        elif cl in ("grain direction", "graindirection", "grain_direction", "纹路方向", "木纹方向"):
            col_map["GrainDirection"] = c
        elif cl in ("grain overrides", "grain override", "grainoverrides", "grain_overrides", "纹路覆盖", "木纹覆盖"):
            col_map["GrainOverrides"] = c
        elif cl in ("cnc", "cnc part", "cnc parts", "cnc component", "cnc components", "cnc部件", "cnc板件"):
            col_map["CNC"] = c
        elif cl in THICKNESS_COLUMN_ALIASES:
            col_map["Thickness"] = c
        elif cl in NOTE_COLUMN_ALIASES:
            col_map["Note"] = c

    has_type_col = "Type" in col_map
    color_alias_map = load_box_colors()
    color_grain_flags = load_box_grain_flags()
    has_color_col = "BoxColor" in col_map

    all_parts = []
    cnc_parts: list[dict] = []
    skipped_items: list[dict] = []
    cabinet_item_rules = load_cabinet_item_rules()

    def _read_qty(row) -> int:
        try:
            q = int(row.get(col_map.get("Qty", ""), 1) or 1)
        except (ValueError, TypeError):
            q = 1
        return max(q, 1)

    def _read_thickness(row) -> float:
        """Per-row board thickness, falling back to the order-level default."""
        col = col_map.get("Thickness")
        if not col:
            return default_thickness
        raw = row.get(col, None)
        if raw is None or pd.isna(raw) or str(raw).strip() == "":
            return default_thickness
        return normalize_board_thickness(raw, default=default_thickness)

    def _read_cnc_components(row) -> set[str]:
        """Read optional per-order-line CNC component names."""
        cnc_col = col_map.get("CNC")
        if not cnc_col:
            return set()
        raw = row.get(cnc_col, "")
        if pd.isna(raw):
            return set()
        aliases = {
            "back panel": "Back Panel",
            "backboard": "Back Panel",
            "back board": "Back Panel",
            "背板": "Back Panel",
            "side panel": "Side Panel",
            "侧板": "Side Panel",
            "top panel": "Top Panel",
            "顶板": "Top Panel",
            "bottom panel": "Bottom Panel",
            "底板": "Bottom Panel",
            "stretcher": "Stretcher",
            "拉条": "Stretcher",
            "adjustable shelf": "Adjustable Shelf",
            "活动层板": "Adjustable Shelf",
            "fixed shelf": "Fixed Shelf",
            "固定层板": "Fixed Shelf",
        }
        values = re.split(r"[,;，；|/\\]+", str(raw))
        components = set()
        for value in values:
            key = value.strip().lower()
            if not key or key in {"no", "none", "否", "无"}:
                continue
            components.add(aliases.get(key, value.strip()))
        return components

    # Pre-scan: count total cabinet INSTANCES per ABC Item code (sum of Qty),
    # so we only add a disambiguating suffix when more than one instance exists.
    item_counts: dict[str, int] = {}
    for _, row in df.iterrows():
        item_val = str(row.get(col_map.get("Item", ""), "")).strip()
        if not item_val:
            continue
        item_counts[item_val] = item_counts.get(item_val, 0) + _read_qty(row)
    # Running counters: increment per cabinet instance, not per row
    item_seen: dict[str, int] = {}

    for idx, row in df.iterrows():
        # ── Cabinet identification (per-row constants) ──
        cab_no = row.get(col_map.get("CabNo", ""), idx + 1)
        item = str(row.get(col_map.get("Item", ""), "")).strip()
        # Used only for skipped-row reporting before the per-instance loop kicks in
        report_cab_id = item if item else f"C{cab_no}"

        # ── Cabinet Type / Shape / Cut Policy ──
        # ABC Item rules are intentionally higher priority than the Excel Type
        # column so special cabinets cannot be forced into standard production.
        item_rule = resolve_cabinet_item_rule(item, cabinet_item_rules)
        cab_shape = "standard"
        cut_policy = "allow"
        skip_reason = None
        matched_prefix = None
        carcass = None
        if item_rule:
            cab_type = item_rule["cab_type"]
            cab_shape = item_rule["cab_shape"]
            cut_policy = item_rule["cut_policy"]
            skip_reason = item_rule.get("skip_reason")
            matched_prefix = item_rule.get("prefix")
            carcass = item_rule.get("carcass")
        elif has_type_col:
            cab_type = str(row[col_map["Type"]]).strip().lower()
        else:
            cab_type = detect_cabinet_type(item)

        # ── 订单备注拦截 ── 有备注就不自动出料,把原文交给人判断。
        note = has_blocking_note(row.get(col_map.get("Note", ""), "")) if "Note" in col_map else None
        if note:
            skipped_items.append({
                "cab_id": report_cab_id,
                "item": item,
                "type": cab_type or "(blank)",
                "shape": cab_shape,
                "cut_policy": "note",
                "matched_prefix": matched_prefix,
                "row": int(idx) + 2,
                "reason": f"订单备注需人工确认(备注会改层板数/尺寸/后道加工,引擎无法判断):{note}",
            })
            continue

        # cut_policy 才是放行开关;cab_shape 只描述外形。
        # 2026-08-03:部分 special_* 外形(开放柜、一字盲柜)已用实物证据确认
        # 箱体就是标准件表,它们在 item_rules 里是 allow,不能再被 shape 挡掉。
        if (
            cut_policy != "allow"
            or cab_type not in CUTTABLE_CABINET_TYPES
        ):
            skipped_items.append({
                "cab_id": report_cab_id,
                "item": item,
                "type": cab_type or "(blank)",
                "shape": cab_shape,
                "cut_policy": cut_policy,
                "matched_prefix": matched_prefix,
                "row": int(idx) + 2,
                "reason": skip_reason or "Cabinet item is not supported by standard box cutting rules",
            })
            continue

        # ── Box Color ──
        raw_color = row.get(col_map.get("BoxColor", ""), "") if has_color_col else ""
        color_key, is_default = normalize_box_color(raw_color, color_alias_map)
        if color_key not in set(color_alias_map.values()):
            skipped_items.append({
                "cab_id": report_cab_id,
                "item": item,
                "type": cab_type,
                "row": int(idx) + 2,
                "reason": f"unknown Box Color '{raw_color}'",
            })
            continue
        if is_default and has_color_col:
            print(f"  ℹ️  {report_cab_id}: Box Color 空 → 使用默认 {DEFAULT_BOX_COLOR}")

        # Non-empty grain fields are strict even for non-directional colours,
        # so spreadsheet typos never pass silently. Directional standard
        # cabinet rows default to LG when the field is blank.
        excel_row = int(idx) + 2
        raw_grain_direction = row.get(col_map.get("GrainDirection", ""), "")
        row_grain_direction = parse_grain_direction(
            raw_grain_direction,
            row=excel_row,
            field="Grain Direction",
            default=GRAIN_LG,
        )
        grain_overrides = parse_grain_overrides(
            row.get(col_map.get("GrainOverrides", ""), ""), row=excel_row
        )
        # An explicit row direction overrides the material registry's
        # non-directional default. This is especially important when Box Color
        # is blank and normalize_box_color() falls back to WhiteBirch.
        has_grain = (
            has_explicit_grain_direction(raw_grain_direction)
            or color_grain_flags.get(color_key, True)
        )

        # ── Dimensions (inches → mm) ──
        W_in = parse_imperial(row.get(col_map.get("W", ""), 0))
        H_in = parse_imperial(row.get(col_map.get("H", ""), 0))
        D_in = parse_imperial(row.get(col_map.get("D", ""), 0))

        W_mm = r1(W_in * INCHES_TO_MM)
        H_mm = r1(H_in * INCHES_TO_MM)
        D_mm = r1(D_in * INCHES_TO_MM)

        # Apply defaults when D or H is 0 (常见于订单未填的情况)
        if D_mm <= 0:
            if cab_type == "wall":
                D_mm = WALL_DEFAULT_DEPTH      # 304.8mm (12")
            elif cab_type == "base":
                D_mm = BASE_DEFAULT_DEPTH      # 609.6mm (24")
            elif cab_type == "tall":
                D_mm = TALL_DEFAULT_DEPTH      # 609.6mm (24")
            print(f"  ℹ️  {report_cab_id}: D=0 → 使用默认深度 {D_mm}mm ({cab_type})")

        if H_mm <= 0:
            if cab_type == "base":
                H_mm = BASE_DEFAULT_HEIGHT     # 876.3mm (34.5")
            elif cab_type == "tall":
                H_mm = TALL_DEFAULT_HEIGHT     # 2387.6mm (94")
            if H_mm > 0:
                print(f"  ℹ️  {report_cab_id}: H=0 → 使用默认高度 {H_mm}mm ({cab_type})")

        # ── Shelf counts ──
        qty = _read_qty(row)
        adj_shelf = int(row.get(col_map.get("AdjShelf", ""), 0))
        fixed_shelf = int(row.get(col_map.get("FixedShelf", ""), 0))
        cnc_components = _read_cnc_components(row)
        row_thickness = _read_thickness(row)

        # L-shaped special cabinets: emit confirmed side/back panels and keep
        # unresolved L-shaped panels visible instead of silently dropping the row.
        partial_special = None
        blind_references = None
        if matched_prefix in {"WBC", "BCB"}:
            from rules.special import blind_reference_dimensions
            blind_references = blind_reference_dimensions(
                item,
                W_mm,
                D_mm,
                H_mm,
            )
        if matched_prefix in {"WAC", "LSCB"}:
            from rules.special import decompose_partial_special
            partial_special = decompose_partial_special(
                item,
                W_mm,
                D_mm,
                H_mm,
                structure=structure,
            )
        if matched_prefix == "WDC":
            from rules.special import SpecialNotReady, decompose_diagonal_special
            try:
                partial_special = decompose_diagonal_special(
                    item,
                    W_mm,
                    D_mm,
                    H_mm,
                    adjustable_shelves=adj_shelf,
                )
            except SpecialNotReady as exc:
                skipped_items.append({
                    "cab_id": report_cab_id,
                    "item": item,
                    "type": cab_type,
                    "shape": cab_shape,
                    "cut_policy": "skip",
                    "row": int(idx) + 2,
                    "reason": str(exc),
                })
                continue

        # ── Per-instance: distinct cab_id + its own panel set ──
        partial_notice_added = False
        for q_idx in range(qty):
            if item:
                item_seen[item] = item_seen.get(item, 0) + 1
                seen_idx = item_seen[item]
                if item_counts.get(item, 1) > 1:
                    inst_cab_id = f"{item}({seen_idx})" if seen_idx > 1 else item
                else:
                    inst_cab_id = item
            else:
                inst_cab_id = f"C{cab_no}({q_idx + 1})" if qty > 1 else f"C{cab_no}"

            if partial_special is not None:
                if not partial_notice_added:
                    skipped_items.append({
                        "cab_id": report_cab_id,
                        "item": item,
                        "type": cab_type,
                        "shape": cab_shape,
                        "cut_policy": "partial",
                        "status": "partial",
                        "matched_prefix": matched_prefix,
                        "row": int(idx) + 2,
                        "reason": "；".join(partial_special["unresolved"]),
                    })
                    partial_notice_added = True
                for special_panel in partial_special["parts"]:
                    component = special_panel["component"]
                    panel = {
                        "component": component,
                        "length": special_panel["length"],
                        "width": special_panel["width"],
                        "cut_length": special_panel["cut_length"],
                        "cut_width": special_panel["cut_width"],
                        "qty": special_panel["qty"],
                        "cab_type": cab_type,
                        "cab_id": inst_cab_id,
                        "color": color_key,
                        "thickness": row_thickness,
                    }
                    panel["special_references"] = partial_special["references"]
                    if has_grain:
                        is_vertical = component == "Side Panel" or component.startswith("Back Panel")
                        resolved_direction = (
                            grain_overrides.get("Back Panel", row_grain_direction)
                            if component.startswith("Back Panel")
                            else grain_overrides.get(component, row_grain_direction if is_vertical else GRAIN_LG)
                        )
                        panel.update({
                            "has_grain": True,
                            "grain_direction": resolved_direction,
                            "grain_axis": "length" if resolved_direction == GRAIN_LG else "width",
                            "grain_locked": True,
                            "grain_rotated": False,
                        })
                    else:
                        panel.update({
                            "has_grain": False,
                            "grain_direction": GRAIN_NONE,
                            "grain_axis": "none",
                            "grain_locked": False,
                            "grain_rotated": False,
                        })
                    if (
                        component in cnc_components
                        or (component.startswith("Back Panel") and "Back Panel" in cnc_components)
                    ):
                        for _ in range(panel["qty"]):
                            cnc_parts.append({
                                "part_id": f"CNC{len(cnc_parts) + 1:04d}",
                                "cab_id": inst_cab_id,
                                "cab_type": cab_type,
                                "component": component,
                                "Height": panel["length"],
                                "Width": panel["width"],
                                "cut_length": panel["cut_length"],
                                "cut_width": panel["cut_width"],
                                "color": color_key,
                                "thickness": row_thickness,
                                "has_grain": panel["has_grain"],
                                "grain_direction": panel["grain_direction"],
                                "grain_axis": panel["grain_axis"],
                                "grain_locked": panel["grain_locked"],
                                "grain_rotated": panel["grain_rotated"],
                                "reason": "Special-cabinet confirmed panel excluded from saw-cut plan",
                            })
                    else:
                        all_parts.append(panel)
                for special_cnc in partial_special.get("cnc_parts", []):
                    for _ in range(special_cnc["qty"]):
                        cnc_parts.append({
                            "part_id": f"CNC{len(cnc_parts) + 1:04d}",
                            "cab_id": inst_cab_id,
                            "cab_type": cab_type,
                            "component": special_cnc["component"],
                            "Height": special_cnc["length"],
                            "Width": special_cnc["width"],
                            "cut_length": special_cnc["cut_length"],
                            "cut_width": special_cnc["cut_width"],
                            "color": color_key,
                            "thickness": row_thickness,
                            "has_grain": has_grain,
                            "grain_direction": row_grain_direction if has_grain else GRAIN_NONE,
                            "grain_axis": "length" if has_grain else "none",
                            "grain_locked": has_grain,
                            "grain_rotated": False,
                            "shape": special_cnc["shape"],
                            "diagonal_cut_leg": special_cnc["diagonal_cut_leg"],
                            "diagonal_cut_edge": special_cnc["diagonal_cut_edge"],
                            "reason": "WDC shaped panel routed by CNC; excluded from saw-cut plan",
                        })
                continue

            panels = calculate_panels(
                width_mm=W_mm,
                depth_mm=D_mm,
                height_mm=H_mm,
                cab_type=cab_type,
                adj_shelf=adj_shelf,
                fixed_shelf=fixed_shelf,
                cab_id=inst_cab_id,
                color=color_key,
                structure=structure,
                toe_kick_height_mm=toe_kick_height_mm,
                board_thickness_mm=row_thickness,
                has_grain=has_grain,
                grain_direction=row_grain_direction,
                grain_overrides=grain_overrides,
                carcass=carcass,
                front_filler_present=matched_prefix in {"BCB", "WBC"},
            )
            if blind_references is not None:
                for panel in panels:
                    panel["special_references"] = blind_references
            for panel in panels:
                if panel["component"] in cnc_components:
                    for _ in range(panel["qty"]):
                        cnc_parts.append({
                            "part_id": f"CNC{len(cnc_parts) + 1:04d}",
                            "cab_id": inst_cab_id,
                            "cab_type": cab_type,
                            "component": panel["component"],
                            "Height": panel["length"],
                            "Width": panel["width"],
                            "cut_length": panel.get("cut_length", panel["length"]),
                            "cut_width": panel.get("cut_width", panel["width"]),
                            "color": panel.get("color", DEFAULT_BOX_COLOR),
                            "thickness": panel.get("thickness", default_thickness),
                            "has_grain": panel.get("has_grain", False),
                            "grain_direction": panel.get("grain_direction", GRAIN_NONE),
                            "grain_axis": panel.get("grain_axis", "none"),
                            "grain_locked": panel.get("grain_locked", False),
                            "grain_rotated": panel.get("grain_rotated", False),
                            "reason": "CNC component excluded from saw-cut plan",
                        })
                else:
                    all_parts.append(panel)

    # ── Build output DataFrame ──
    records = []
    cabinet_breakdown: dict = {}
    part_counter = 1
    for p in all_parts:
        for _ in range(p["qty"]):
            pid = f"P{part_counter:04d}"
            rec = {
                "part_id": pid,
                "cab_id": p["cab_id"],
                "cab_type": p["cab_type"],
                "component": p["component"],
                "Height": p["length"],    # Length direction (along board)
                "Width": p["width"],      # Width direction
                "cut_length": p.get("cut_length", p["length"]),
                "cut_width": p.get("cut_width", p["width"]),
                "qty": 1,
                "color": p.get("color", DEFAULT_BOX_COLOR),
                "thickness": p.get("thickness", default_thickness),
                "has_grain": p.get("has_grain", False),
                "grain_direction": p.get("grain_direction", GRAIN_NONE),
                "grain_axis": p.get("grain_axis", "none"),
                "grain_locked": p.get("grain_locked", False),
                "grain_rotated": p.get("grain_rotated", False),
            }
            records.append(rec)
            cb = cabinet_breakdown.setdefault(p["cab_id"], {
                "cab_type": p["cab_type"],
                "color": p.get("color", DEFAULT_BOX_COLOR),
                "thickness": p.get("thickness", default_thickness),
                "count": 0,
                "parts": [],
                "cnc_parts": [],
            })
            if p.get("special_references") is not None:
                cb["special_references"] = p["special_references"]
            cb["count"] += 1
            cb["parts"].append({
                "part_id": pid,
                "component": p["component"],
                "Height": p["length"],
                "Width": p["width"],
                "cut_length": p.get("cut_length", p["length"]),
                "cut_width": p.get("cut_width", p["width"]),
                "thickness": p.get("thickness", default_thickness),
                "has_grain": p.get("has_grain", False),
                "grain_direction": p.get("grain_direction", GRAIN_NONE),
                "grain_axis": p.get("grain_axis", "none"),
                "grain_locked": p.get("grain_locked", False),
                "grain_rotated": p.get("grain_rotated", False),
            })
            part_counter += 1

    remaining_records, pre_cut_parts, pre_cut_unmatched = apply_pre_cut_parts(records, pre_cut_specs)
    records = remaining_records

    removed_by_cabinet: dict[str, set[str]] = {}
    for pre_cut_part in pre_cut_parts:
        removed_by_cabinet.setdefault(pre_cut_part["cab_id"], set()).add(pre_cut_part["part_id"])
    for cab_id, removed_ids in removed_by_cabinet.items():
        cabinet = cabinet_breakdown.get(cab_id)
        if not cabinet:
            continue
        cabinet["parts"] = [part for part in cabinet["parts"] if part["part_id"] not in removed_ids]
        cabinet["count"] = len(cabinet["parts"])
        cabinet["pre_cut_parts"] = [
            part for part in pre_cut_parts if part["cab_id"] == cab_id
        ]

    standalone_parts: list[dict] = []
    standalone_counter = 1
    standalone_cabinet = None
    for spec in standalone_specs:
        raw_color = spec.get("color", "")
        color_key, _ = normalize_box_color(raw_color, color_alias_map)
        if color_key not in set(color_alias_map.values()):
            raise ValueError(
                f"Excel row {spec['row']}: unknown Box Color {raw_color!r} in 单独板子裁切"
            )
        raw_grain = spec.get("grain_direction", "")
        has_grain = (
            has_explicit_grain_direction(raw_grain)
            or color_grain_flags.get(color_key, True)
        )
        if has_grain:
            standalone_direction = parse_grain_direction(
                raw_grain,
                row=spec["row"],
                field="Grain Direction in 单独板子裁切",
            )
        else:
            # A value is optional for non-directional sheets, but if present it
            # must still be one of the two supported codes.
            if str(raw_grain).strip() and str(raw_grain).strip().upper() != "NAN":
                parse_grain_direction(
                    raw_grain,
                    row=spec["row"],
                    field="Grain Direction in 单独板子裁切",
                )
            standalone_direction = GRAIN_NONE

        if standalone_cabinet is None:
            standalone_cabinet = cabinet_breakdown.setdefault(STANDALONE_BOARD_CAB_ID, {
                "cab_type": "standalone",
                "color": color_key,
                "count": 0,
                "parts": [],
                "cnc_parts": [],
            })
        elif standalone_cabinet["color"] != color_key:
            standalone_cabinet["color"] = "Mixed"
        classification_swapped_axes = (
            is_stretcher_dimension(spec["cut_length"])
            and not is_stretcher_dimension(spec["cut_width"])
        )
        component, cut_length, cut_width = classify_standalone_board(
            spec["cut_length"], spec["cut_width"]
        )
        grain_axis = "none"
        if has_grain:
            grain_axis = "length" if standalone_direction == GRAIN_LG else "width"
            if classification_swapped_axes:
                grain_axis = "width" if grain_axis == "length" else "length"
        # Drawer boards typically arrive through this sheet, so an explicit
        # per-row thickness here is the main way to mix 15mm into an 18mm order.
        spec_thickness = spec.get("thickness")
        board_thickness = default_thickness if spec_thickness is None else spec_thickness
        for _ in range(spec["qty"]):
            pid = f"SB{standalone_counter:04d}"
            record = {
                "part_id": pid,
                "cab_id": STANDALONE_BOARD_CAB_ID,
                "cab_type": "standalone",
                "component": component,
                "Height": cut_length,
                "Width": cut_width,
                "cut_length": cut_length,
                "cut_width": cut_width,
                "qty": 1,
                "color": color_key,
                "thickness": board_thickness,
                "source_row": spec["row"],
                "has_grain": has_grain,
                "grain_direction": standalone_direction,
                "grain_axis": grain_axis,
                "grain_locked": has_grain,
                "grain_rotated": False,
            }
            records.append(record)
            standalone_parts.append(record)
            standalone_cabinet["parts"].append({
                "part_id": pid,
                "component": component,
                "Height": cut_length,
                "Width": cut_width,
                "cut_length": cut_length,
                "cut_width": cut_width,
                "thickness": board_thickness,
                "color": color_key,
                "has_grain": has_grain,
                "grain_direction": standalone_direction,
                "grain_axis": grain_axis,
                "grain_locked": has_grain,
                "grain_rotated": False,
            })
            standalone_counter += 1
    if standalone_cabinet is not None:
        standalone_cabinet["count"] = len(standalone_cabinet["parts"])

    for cnc_part in cnc_parts:
        cb = cabinet_breakdown.setdefault(cnc_part["cab_id"], {
            "cab_type": cnc_part["cab_type"],
            "color": cnc_part.get("color", DEFAULT_BOX_COLOR),
            "thickness": cnc_part.get("thickness", default_thickness),
            "count": 0,
            "parts": [],
            "cnc_parts": [],
        })
        base_fields = (
            "part_id", "component", "Height", "Width", "cut_length", "cut_width", "color", "thickness",
            "has_grain", "grain_direction", "grain_axis", "grain_locked", "grain_rotated"
        )
        optional_fields = ("shape", "diagonal_cut_leg", "diagonal_cut_edge", "reason")
        cb["cnc_parts"].append({
            **{k: cnc_part[k] for k in base_fields},
            **{k: cnc_part[k] for k in optional_fields if k in cnc_part},
        })

    result_df = pd.DataFrame(records, columns=[
        "part_id", "cab_id", "cab_type", "component", "Height", "Width",
        "cut_length", "cut_width", "qty", "color", "thickness", "has_grain",
        "grain_direction", "grain_axis", "grain_locked", "grain_rotated",
    ])

    # ── Save output ──
    if output_path is None:
        base = os.path.splitext(order_path)[0]
        output_path = f"{base}_parts.xlsx"

    result_df.to_excel(output_path, index=False)

    # ── Summary ──
    print(f"\n{'═' * 60}")
    print(f"  🏭 Cabinet Calculator v2 — Order Processed")
    print(f"{'═' * 60}")
    print(f"  Input:  {order_path}")
    print(f"  Output: {output_path}")
    print(f"{'─' * 60}")
    print(f"  Cabinets: {len(df)} types")
    print(f"  Total parts generated: {len(result_df)}")
    if not result_df.empty:
        thickness_counts = result_df["thickness"].value_counts().sort_index()
        if len(thickness_counts) > 1:
            mix = ", ".join(f"{t}mm×{n}" for t, n in thickness_counts.items())
            print(f"  ⚠️  混合板厚: {mix} — 不同厚度不会共用同一张大板")
        else:
            print(f"  Board thickness: {thickness_counts.index[0]}mm")
    if pre_cut_parts:
        print(f"  Already cut / excluded: {len(pre_cut_parts)}")
    if pre_cut_unmatched or pre_cut_rejected:
        print(f"  ⚠️  Pre-cut rows not applied: {len(pre_cut_unmatched) + len(pre_cut_rejected)}")
    if standalone_parts:
        print(f"  Standalone boards added: {len(standalone_parts)}")
        standalone_stretchers = sum(1 for p in standalone_parts if p["component"] == "Stretcher")
        if standalone_stretchers:
            print(f"    ↳ auto-detected as 拉条 ({STRETCHER_DEPTH}mm): {standalone_stretchers}")
    if standalone_rejected:
        print(f"  ⚠️  Standalone board rows rejected: {len(standalone_rejected)}")
    print(f"{'─' * 60}")

    # Partial and skipped row summary
    partial_items = [s for s in skipped_items if s.get("status") == "partial"]
    hard_skipped_items = [s for s in skipped_items if s.get("status") != "partial"]
    if partial_items:
        print(f"  PARTIAL: {len(partial_items)} cabinet/item row(s)")
    if hard_skipped_items:
        print(f"  SKIPPED: {len(hard_skipped_items)} cabinet/item row(s)")
    for s in skipped_items:
        shape = f", shape='{s['shape']}'" if s.get("shape") else ""
        reason = f" — {s['reason']}" if s.get("reason") else ""
        label = "PARTIAL" if s.get("status") == "partial" else "SKIPPED"
        print(f"    • {label} row {s['row']} {s['cab_id']} (type='{s['type']}'{shape}){reason}")

    # Per-type summary
    for ctype in ("wall", "base", "tall"):
        count = len(df[df[col_map.get("Type", "___")].astype(str).str.lower() == ctype]) if has_type_col else 0
        if count > 0 or not has_type_col:
            type_parts = result_df[result_df["cab_type"] == ctype]
            if len(type_parts) > 0:
                print(f"  {ctype.upper():5s}: {len(type_parts)} pieces")

    # Component breakdown
    print(f"{'─' * 60}")
    for comp, group in result_df.groupby("component"):
        print(f"  {comp:20s}: {len(group):4d} pcs")

    print(f"{'═' * 60}\n")

    if include_skipped_items:
        return result_df, cabinet_breakdown, skipped_items, cnc_parts, {
            "matched": pre_cut_parts,
            "unmatched": pre_cut_unmatched,
            "rejected": pre_cut_rejected,
            "standalone_boards": standalone_parts,
            "standalone_rejected": standalone_rejected,
        }

    return result_df, cabinet_breakdown


# ─── CLI Entry Point ────────────────────────────────────
if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        order_file = sys.argv[1]
    else:
        order_file = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "test_order.xlsx"
        )

    if len(sys.argv) > 2:
        out_file = sys.argv[2]
    else:
        out_file = None

    process_order(order_file, out_file)
