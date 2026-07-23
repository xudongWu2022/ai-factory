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

Construction:
  - Side panels wrap everything (outermost)
  - Back panel wraps top/bottom (sits behind them)
  - Back panel slides into 3mm grooves on each side panel → back panel width = W - 36 + 6 = W - 30
  - Top/bottom sit between side panels → width = W - 36
  - Top/bottom depth = D - 18 (back panel thickness)
"""

import os
import re
import pandas as pd
from typing import Literal

# ─── Constants (mm) ─────────────────────────────────────
BOARD_THICKNESS = 18.0       # 板材厚度
GROOVE_DEPTH = 3.0           # 通槽深度 (each side)
SHELF_INSET = 20.0           # 活动层板前方内缩
ADJUSTABLE_SHELF_SIDE_CLEARANCE = 2.0  # 活动层板左右合计安装余量
STRETCHER_DEPTH = 101.6      # 拉条深度 (4")
DEFAULT_TOE_KICK_HEIGHT = STRETCHER_DEPTH
INCHES_TO_MM = 25.4
WALL_VERTICAL_CUT_REDUCTION = 2.0  # wall side/back panels are cut 2mm short in height
DOOR_SIDE_REVEAL_MM = INCHES_TO_MM / 16.0
WALL_TOP_FILLER_DOOR_HEIGHT_REDUCTION = 3.0
DOOR_PANEL_COMPONENT = "Door Panel"
BCB_FRONT_FILLER_COMPONENT = "Front Filler Panel"
BCB_FRONT_FILLER_WIDTH = 657.4
# Edge-banding allowance: loaded from config/board_config.json
from config.board_config_loader import BOARD_CFG
EDGE_BAND_THICKNESS = BOARD_CFG.EDGE_BAND_THICKNESS

# ─── Box Color (driven by Supabase box_colors table) ────
DEFAULT_BOX_COLOR = "WhiteBirch"
STANDALONE_BOARD_CAB_ID = "单独板子裁切"
STANDALONE_BOARD_COMPONENT = "Standalone Board"
DIRECT_PANEL_PREFIXES = (
    "FLOATING-SHELF",
    "TP1275", "TP1296", "TP2572", "TP2584", "TP2590", "TP2594", "TP2596", "TP25108", "TP3296",
    "DWP", "RFP", "BF", "BP", "TF", "WF", "WP", "VP", "IP", "RT", "TK",
)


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

DEFAULT_CABINET_ITEM_RULES = [
    # Special wall cabinets.
    {"prefix": "WAC", "cab_type": "wall", "cab_shape": "special_diagonal_corner", "cut_policy": "skip", "skip_reason": "Wall diagonal/corner cabinet has irregular top, bottom, and adjustable shelf panels", "sort_order": 10},
    {"prefix": "WBC", "cab_type": "wall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 20},
    {"prefix": "WDC", "cab_type": "wall", "cab_shape": "special_diagonal_corner", "cut_policy": "skip", "skip_reason": "Wall diagonal/corner cabinet has irregular top, bottom, and adjustable shelf panels", "sort_order": 30},
    {"prefix": "WES", "cab_type": "wall", "cab_shape": "special_end_shelf", "cut_policy": "skip", "skip_reason": "Wall end shelf requires case-by-case BOM", "sort_order": 40},
    {"prefix": "WOS", "cab_type": "wall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 50},
    {"prefix": "WM", "cab_type": "wall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 60},
    {"prefix": "RFW", "cab_type": "wall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 100},
    {"prefix": "WSL", "cab_type": "wall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 110},
    {"prefix": "WBF", "cab_type": "wall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 120},
    {"prefix": "W", "cab_type": "wall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 1000},

    # Special base cabinets.
    {"prefix": "CSB", "cab_type": "base", "cab_shape": "special_corner_sink", "cut_policy": "skip", "skip_reason": "Corner sink base is not supported yet", "sort_order": 200},
    {"prefix": "BCB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 210},
    {"prefix": "LSCB", "cab_type": "base", "cab_shape": "special_lazy_susan", "cut_policy": "skip", "skip_reason": "Lazy Susan corner base needs custom top, bottom, and shelf panels", "sort_order": 220},
    {"prefix": "ESB", "cab_type": "base", "cab_shape": "special_end_shelf", "cut_policy": "skip", "skip_reason": "Base end shelf requires case-by-case BOM", "sort_order": 230},
    {"prefix": "OSB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 240},
    {"prefix": "MB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 250},
    {"prefix": "TCDRB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 300},
    {"prefix": "TCFDB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 310},
    {"prefix": "FDRSB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 320},
    {"prefix": "1DRSB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 330},
    {"prefix": "1DRB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 340},
    {"prefix": "2DRB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 350},
    {"prefix": "3DRB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 360},
    {"prefix": "4DB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 370},
    {"prefix": "2CDB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 380},
    {"prefix": "1CDB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 390},
    {"prefix": "FDB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 400},
    {"prefix": "SPB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 410},
    {"prefix": "VFB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 420},
    {"prefix": "VSB", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 430},
    {"prefix": "VF2D", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 440},
    {"prefix": "V2D", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 450},
    {"prefix": "V3D", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 460},
    {"prefix": "V4D", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 470},
    {"prefix": "VKD", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 480},
    {"prefix": "VF", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 490},
    {"prefix": "V", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 500},
    {"prefix": "B", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 1000},

    # Standard tall cabinets.
    {"prefix": "SO", "cab_type": "tall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 600},
    {"prefix": "DO", "cab_type": "tall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 610},
    {"prefix": "TP", "cab_type": "tall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 620},
    # Tall panel/filler items are temporarily cut as regular tall boxes unless
    # explicitly listed in the six unsupported special-corner prefixes.
    # These longer prefixes take priority over the generic "TP" rule above.
    {"prefix": "TP1275", "cab_type": "tall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 621},
    {"prefix": "TP1296", "cab_type": "tall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 622},
    {"prefix": "TP2572", "cab_type": "tall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 623},
    {"prefix": "TP2584", "cab_type": "tall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 624},
    {"prefix": "TP2590", "cab_type": "tall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 625},
    {"prefix": "TP2594", "cab_type": "tall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 626},
    {"prefix": "TP2596", "cab_type": "tall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 627},
    {"prefix": "TP25108", "cab_type": "tall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 628},
    {"prefix": "TP3296", "cab_type": "tall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 629},

    {"prefix": "FLOATING-SHELF", "cab_type": "wall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 700},
    {"prefix": "DWP", "cab_type": "wall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 710},
    {"prefix": "RFP", "cab_type": "tall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 720},
    {"prefix": "BF", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 730},
    {"prefix": "BP", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 740},
    {"prefix": "TF", "cab_type": "tall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 750},
    {"prefix": "WF", "cab_type": "wall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 760},
    {"prefix": "WP", "cab_type": "wall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 770},
    {"prefix": "VP", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 780},
    {"prefix": "IP", "cab_type": "wall", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 790},
    {"prefix": "RT", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 800},
    {"prefix": "TK", "cab_type": "base", "cab_shape": "standard", "cut_policy": "allow", "skip_reason": None, "sort_order": 810},
]


def _normalize_rule_prefix(value: str) -> str:
    return str(value or "").strip().upper()


def _is_direct_panel_item(item: str, matched_prefix: str | None = None) -> bool:
    normalized = _normalize_rule_prefix(item)
    prefix = _normalize_rule_prefix(matched_prefix)
    return any(
        normalized.startswith(direct_prefix) or prefix == direct_prefix
        for direct_prefix in DIRECT_PANEL_PREFIXES
    )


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
        elif include_match_columns and normalized in ("box color", "boxcolor", "color"):
            column_map["color"] = column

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

        specs.append({
            "row": int(index) + 2,
            "part_id": str(row.get(column_map.get("part_id", ""), "") or "").strip(),
            "cab_id": str(row.get(column_map.get("cab_id", ""), "") or "").strip(),
            "component": str(row.get(column_map.get("component", ""), "") or "").strip(),
            "cut_length": round(cut_length, 1),
            "cut_width": round(cut_width, 1),
            "qty": qty,
            "color": str(row.get(column_map.get("color", ""), "") or "").strip(),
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


def calculate_panels(
    width_mm: float,
    depth_mm: float,
    height_mm: float,
    cab_type: str,
    adj_shelf: int,
    fixed_shelf: int,
    cab_id: str = "",
    color: str = DEFAULT_BOX_COLOR,
    item: str = "",
    structure: CabinetStructure = "v2",
    toe_kick_height_mm: float = DEFAULT_TOE_KICK_HEIGHT,
) -> list[dict]:
    """
    Calculate all board pieces for a single cabinet.

    Returns a list of dicts, each representing one piece type:
      {part_id, component, length, width, qty, cab_type, cab_id}
    """
    W = width_mm
    D = depth_mm
    H = height_mm
    t = BOARD_THICKNESS
    g = GROOVE_DEPTH
    structure = normalize_cabinet_structure(structure)
    toe_kick_height_mm = normalize_toe_kick_height(toe_kick_height_mm)

    parts = []
    eb = EDGE_BAND_THICKNESS
    vertical_cut_reduction = WALL_VERTICAL_CUT_REDUCTION if cab_type == "wall" else 0.0

    # ── Side Panels (左右侧板) ── always 2; front edge banded
    side_depth = D - t if structure == "v1" else D
    side_height = H - toe_kick_height_mm if cab_type == "tall" else H
    parts.append({
        "component": "Side Panel",
        "length": r1(side_height),
        "width": r1(side_depth),
        "cut_length": r1(side_height - vertical_cut_reduction),
        "cut_width": r1(side_depth - eb),
        "qty": 2,
    })

    # ── Top Panel (顶板) ── wall & tall only; front edge banded
    if cab_type in ("wall", "tall"):
        parts.append({
            "component": "Top Panel",
            "length": r1(W - t * 2),           # W - 36
            "width": r1(D - t),                 # D - 18
            "cut_length": r1(W - t * 2),
            "cut_width": r1(D - t - eb),
            "qty": 1,
        })

    # ── Bottom Panel (底板) ── all types; front edge banded
    parts.append({
        "component": "Bottom Panel",
        "length": r1(W - t * 2),               # W - 36
        "width": r1(D - t),                     # D - 18
        "cut_length": r1(W - t * 2),
        "cut_width": r1(D - t - eb),
        "qty": 1,
    })

    # ── Back Panel (背板) ── all types, +6mm for grooves; no banding
    back_width = W if structure == "v1" else W - t * 2 + g * 2
    back_height = H - toe_kick_height_mm if cab_type in ("base", "tall") else H
    parts.append({
        "component": "Back Panel",
        "length": r1(back_height),
        "width": r1(back_width),
        "cut_length": r1(back_height - vertical_cut_reduction),
        "cut_width": r1(back_width),
        "qty": 1,
    })

    if cab_type == "base" and _normalize_rule_prefix(item).startswith("BCB"):
        parts.append({
            "component": BCB_FRONT_FILLER_COMPONENT,
            "length": r1(back_height - t * 2),
            "width": BCB_FRONT_FILLER_WIDTH,
            "cut_length": r1(back_height - t * 2),
            "cut_width": BCB_FRONT_FILLER_WIDTH,
            "qty": 1,
        })

    # ── Stretcher Rails (拉条) ── base only, × 2; no banding
    if cab_type == "base":
        parts.append({
            "component": "Stretcher",
            "length": r1(W - t * 2),           # W - 36
            "width": STRETCHER_DEPTH,            # 101.6
            "cut_length": r1(W - t * 2),
            "cut_width": STRETCHER_DEPTH,
            "qty": 2,
        })

    # ── Adjustable Shelves (活动层板) ── 20mm inset; all 4 edges banded; 2mm total side clearance
    if adj_shelf > 0:
        parts.append({
            "component": "Adjustable Shelf",
            "length": r1(W - t * 2),           # W - 36
            "width": r1(D - t - SHELF_INSET),   # D - 38
            "cut_length": r1(W - t * 2 - 2 * eb - ADJUSTABLE_SHELF_SIDE_CLEARANCE),
            "cut_width": r1(D - t - SHELF_INSET - 2 * eb),
            "qty": adj_shelf,
        })

    # ── Fixed Shelves (固定层板) ── no inset; front edge banded
    if fixed_shelf > 0:
        parts.append({
            "component": "Fixed Shelf",
            "length": r1(W - t * 2),           # W - 36
            "width": r1(D - t),                 # D - 18
            "cut_length": r1(W - t * 2),
            "cut_width": r1(D - t - eb),
            "qty": fixed_shelf,
        })

    # Tag each part with cabinet info
    for p in parts:
        p["cab_type"] = cab_type
        p["cab_id"] = cab_id
        p["color"] = color

    return parts


def _is_blank(value) -> bool:
    return value is None or pd.isna(value) or str(value).strip() == ""


def _normalized_column_key(column_name: str) -> str:
    return re.sub(r"[\s_\-./\\()]+", "", str(column_name).lower().replace('"', '').replace("'", ""))


def _is_door_qty_column(label: str, key: str) -> bool:
    if "drawer" in label or "抽屉" in label:
        return False
    aliases = {"doorqty", "doorquantity", "doorpanelqty", "doorpanelquantity", "doors", "doornumber", "doorcount", "门数", "门板数", "门板数量"}
    return key in aliases or ("door" in label and any(word in label for word in ("qty", "quantity", "count", "number")))


def _is_door_height_column(label: str, key: str) -> bool:
    if "area" in label or "color" in label or "edge" in label or "qty" in label:
        return False
    aliases = {
        "doorheight", "doorheightmm", "doorpanelheight", "doorpanelheightmm", "doorplankheight", "doorh", "doorhmm",
        "doorlength", "doorlengthmm", "doorpanellength", "doorpanellengthmm", "doorplanklength", "doorl", "doorlmm",
        "doorcutlength", "doorcutlengthmm", "门板高", "门板高度", "门板长", "门板长度",
    }
    return key in aliases or ("门板高" in label or "门板长" in label) or ("door" in label and ("height" in label or "length" in label))


def _is_door_width_column(label: str, key: str) -> bool:
    if "area" in label or "color" in label or "edge" in label or "qty" in label:
        return False
    aliases = {
        "doorwidth", "doorwidthmm", "doorpanelwidth", "doorpanelwidthmm", "doorplankwidth", "doorw", "doorwmm",
        "doorcutwidth", "doorcutwidthmm", "门板宽", "门板宽度",
    }
    return key in aliases or "门板宽" in label or ("door" in label and "width" in label)


def _is_top_filler_column(label: str, key: str) -> bool:
    aliases = {"topfiller", "walltopfiller", "topseal", "topsealpanel", "顶封板", "顶封", "上封板"}
    return key in aliases or (("top" in label and ("filler" in label or "seal" in label)) or "顶封" in label)


def _is_door_material_column(label: str, key: str) -> bool:
    if "door" in label and ("material" in label or "color" in label):
        return True
    aliases = {
        "doorcolor", "doorpanelcolor", "doorplankcolor",
        "doormaterial", "doormaterialcolor", "doorpanelmaterial", "doorpanelmaterialcolor",
        "doorplankmaterial", "doorplankmaterialcolor", "门板材料", "门板材质", "门板颜色",
    }
    return key in aliases or ("door" in label and "material" in label) or "门板材料" in label or "门板材质" in label


def _is_box_material_column(label: str, key: str) -> bool:
    if _is_door_material_column(label, key):
        return False
    aliases = {
        "material", "materialcolor", "boxmaterial", "boxmaterialcolor",
        "cabinetmaterial", "cabinetmaterialcolor", "carcasematerial", "carcasematerialcolor",
        "箱体材料", "箱体材质", "箱体颜色", "柜体材料", "柜体材质", "柜体颜色", "材质",
    }
    return (
        key in aliases
        or ("material" in label and "color" in label)
        or ("box" in label and "material" in label)
        or ("cabinet" in label and "material" in label)
    )


def _read_positive_int(value, default: int = 0) -> int:
    if _is_blank(value):
        return default
    try:
        if isinstance(value, str):
            parsed = parse_imperial(value)
        else:
            parsed = float(value)
        return max(int(parsed), 0)
    except (ValueError, TypeError):
        return default


def _read_boolish(value) -> bool:
    if _is_blank(value):
        return False
    if isinstance(value, (int, float)):
        return float(value) > 0
    s = str(value).strip().lower()
    if s in {"0", "n", "no", "false", "none", "null", "否", "无", "没有"}:
        return False
    return bool(s)


def _parse_dimension_mm(value, column_name: str = "") -> float:
    if _is_blank(value):
        return 0.0

    column_key = _normalized_column_key(column_name)
    force_mm = "mm" in column_key or "毫米" in column_key
    force_inches = "inch" in column_key or "in" in column_key

    if isinstance(value, str):
        s = value.strip()
        if re.search(r"\bmm\b|毫米", s, re.IGNORECASE):
            match = re.search(r"-?\d+(?:\.\d+)?", s)
            return r1(float(match.group(0))) if match else 0.0
        if re.search(r"\bin(?:ch(?:es)?)?\b|\"", s, re.IGNORECASE):
            return r1(parse_imperial(s.replace('"', '').replace("inches", "").replace("inch", "").replace("in", "")) * INCHES_TO_MM)

    try:
        numeric = float(value) if not isinstance(value, str) else parse_imperial(value)
    except (ValueError, TypeError):
        return 0.0

    if force_mm or (not force_inches and numeric > 120):
        return r1(numeric)
    return r1(numeric * INCHES_TO_MM)


def _item_prefix(item: str) -> str:
    return _normalize_rule_prefix(item)


def _open_cabinet_has_no_doors(item: str) -> bool:
    return _item_prefix(item).startswith(("WOS", "OSB"))


def _microwave_cabinet_auto_door_skipped(item: str) -> bool:
    return _item_prefix(item).startswith(("WM", "MB"))


def calculate_door_panels(
    *,
    cabinet_width_mm: float,
    cabinet_height_mm: float,
    cab_type: str,
    cab_id: str,
    color: str,
    item: str,
    door_qty: int,
    has_top_filler: bool,
    explicit_height_mm: float = 0.0,
    explicit_width_mm: float = 0.0,
) -> list[dict]:
    if _open_cabinet_has_no_doors(item):
        return []

    has_explicit_size = explicit_height_mm > 0 and explicit_width_mm > 0
    if not has_explicit_size and (_microwave_cabinet_auto_door_skipped(item) or door_qty <= 0):
        return []

    qty = door_qty if door_qty > 0 else 1
    if has_explicit_size:
        door_height = explicit_height_mm
        door_width = explicit_width_mm
    else:
        door_height = cabinet_height_mm
        if cab_type == "wall" and has_top_filler:
            door_height -= WALL_TOP_FILLER_DOOR_HEIGHT_REDUCTION
        door_width = cabinet_width_mm / qty - 2 * DOOR_SIDE_REVEAL_MM

    if door_height <= 0 or door_width <= 0:
        return []

    return [{
        "component": DOOR_PANEL_COMPONENT,
        "length": r1(door_height),
        "width": r1(door_width),
        "cut_length": r1(door_height),
        "cut_width": r1(door_width),
        "qty": qty,
        "cab_type": cab_type,
        "cab_id": cab_id,
        "color": color,
    }]


def calculate_dimensioned_door_panel(
    *,
    dimensions_mm: list[float],
    cab_type: str,
    cab_id: str,
    color: str,
) -> list[dict]:
    usable = sorted([r1(d) for d in dimensions_mm if d > 0], reverse=True)
    if len(usable) < 2:
        return []
    length, width = usable[0], usable[1]
    return [{
        "component": DOOR_PANEL_COMPONENT,
        "length": length,
        "width": width,
        "cut_length": length,
        "cut_width": width,
        "qty": 1,
        "cab_type": cab_type,
        "cab_id": cab_id,
        "color": color,
    }]


def process_order(
    order_path: str,
    output_path: str = None,
    include_skipped_items: bool = False,
    structure: CabinetStructure = "v2",
    toe_kick_height_mm: float = DEFAULT_TOE_KICK_HEIGHT,
):
    """
    Read an order Excel, calculate all panels for every cabinet,
    and output a flat parts list. An optional order column named ``CNC``,
    ``CNC Parts`` may contain semicolon-separated English component names
    (for example ``Back Panel; Bottom Panel; Side Panel``). Those pieces
    are removed from the saw-cut parts list and returned in ``cnc_parts``.

    Args:
        order_path: Path to the order .xlsx file.
        output_path: Where to save parts.xlsx. If None, saves next to order file.
        include_skipped_items: When True, also return skipped rows with unsupported cabinet types.

    Returns:
        Tuple of (DataFrame with all parts, cabinet_breakdown dict).
        When include_skipped_items=True, returns
        (DataFrame, cabinet_breakdown dict, skipped_items list).
        cabinet_breakdown maps cab_id -> {cab_type, count, parts:[{part_id,component,Height,Width}]}
    """
    structure = normalize_cabinet_structure(structure)
    toe_kick_height_mm = normalize_toe_kick_height(toe_kick_height_mm)
    df = pd.read_excel(order_path)
    pre_cut_specs, pre_cut_rejected = load_pre_cut_parts(order_path)
    standalone_specs, standalone_rejected = load_standalone_board_parts(order_path)

    # Normalize column names (strip whitespace and newlines)
    df.columns = [c.replace("\n", " ").strip() for c in df.columns]

    # Detect column names (flexible matching)
    col_map = {}
    box_color_cols: list[str] = []
    door_color_cols: list[str] = []
    for c in df.columns:
        cl = c.lower().replace('"', '').replace("'", "").strip()
        ck = _normalized_column_key(c)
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
            box_color_cols.append(c)
        elif cl in ("cnc", "cnc part", "cnc parts", "cnc component", "cnc components", "cnc部件", "cnc板件"):
            col_map["CNC"] = c
        elif _is_door_qty_column(cl, ck):
            col_map["DoorQty"] = c
        elif _is_door_height_column(cl, ck):
            col_map["DoorHeight"] = c
        elif _is_door_width_column(cl, ck):
            col_map["DoorWidth"] = c
        elif (("door" in cl and "color" in cl) or ck in {"门板颜色", "门板色号"}):
            col_map["DoorColor"] = c
            door_color_cols.append(c)
        elif _is_door_material_column(cl, ck):
            col_map["DoorColor"] = c
            door_color_cols.append(c)
        elif _is_box_material_column(cl, ck):
            col_map["BoxColor"] = c
            box_color_cols.append(c)
        elif _is_top_filler_column(cl, ck):
            col_map["TopFiller"] = c

    has_type_col = "Type" in col_map
    color_alias_map = load_box_colors()
    has_color_col = bool(box_color_cols)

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

    def _first_nonblank_cell(row, columns: list[str]):
        for column in columns:
            value = row.get(column, "")
            if not _is_blank(value):
                return value
        return ""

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
            "front filler panel": BCB_FRONT_FILLER_COMPONENT,
            "front filler": BCB_FRONT_FILLER_COMPONENT,
            "front panel": BCB_FRONT_FILLER_COMPONENT,
            "前封板": BCB_FRONT_FILLER_COMPONENT,
            "direct panel": DOOR_PANEL_COMPONENT,
            "single panel": DOOR_PANEL_COMPONENT,
            "panel": DOOR_PANEL_COMPONENT,
            "单片板": DOOR_PANEL_COMPONENT,
            "door panel": DOOR_PANEL_COMPONENT,
            "door": DOOR_PANEL_COMPONENT,
            "门板": DOOR_PANEL_COMPONENT,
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
        if item_rule:
            cab_type = item_rule["cab_type"]
            cab_shape = item_rule["cab_shape"]
            cut_policy = item_rule["cut_policy"]
            skip_reason = item_rule.get("skip_reason")
            matched_prefix = item_rule.get("prefix")
        elif has_type_col:
            cab_type = str(row[col_map["Type"]]).strip().lower()
        else:
            cab_type = detect_cabinet_type(item)

        if (
            cut_policy != "allow"
            or cab_shape != "standard"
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
        raw_color = _first_nonblank_cell(row, box_color_cols) if has_color_col else ""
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

        # ── Dimensions (inches → mm) ──
        W_in = parse_imperial(row.get(col_map.get("W", ""), 0))
        H_in = parse_imperial(row.get(col_map.get("H", ""), 0))
        D_in = parse_imperial(row.get(col_map.get("D", ""), 0))

        W_mm = r1(W_in * INCHES_TO_MM)
        H_mm = r1(H_in * INCHES_TO_MM)
        D_mm = r1(D_in * INCHES_TO_MM)
        is_direct_panel_item = _is_direct_panel_item(item, matched_prefix)

        # Apply defaults when D or H is 0 (常见于订单未填的情况)
        if not is_direct_panel_item and D_mm <= 0:
            if cab_type == "wall":
                D_mm = WALL_DEFAULT_DEPTH      # 304.8mm (12")
            elif cab_type == "base":
                D_mm = BASE_DEFAULT_DEPTH      # 609.6mm (24")
            elif cab_type == "tall":
                D_mm = TALL_DEFAULT_DEPTH      # 609.6mm (24")
            print(f"  ℹ️  {report_cab_id}: D=0 → 使用默认深度 {D_mm}mm ({cab_type})")

        if not is_direct_panel_item and H_mm <= 0:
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
        door_qty = _read_positive_int(row.get(col_map.get("DoorQty", ""), 0))
        explicit_door_height = _parse_dimension_mm(
            row.get(col_map.get("DoorHeight", ""), 0),
            col_map.get("DoorHeight", ""),
        )
        explicit_door_width = _parse_dimension_mm(
            row.get(col_map.get("DoorWidth", ""), 0),
            col_map.get("DoorWidth", ""),
        )
        has_top_filler = _read_boolish(row.get(col_map.get("TopFiller", ""), ""))
        door_color_key = ""
        if door_color_cols:
            raw_door_color = _first_nonblank_cell(row, door_color_cols)
            if not _is_blank(raw_door_color):
                normalized_door_color, _ = normalize_box_color(raw_door_color, color_alias_map)
                door_color_key = (
                    normalized_door_color
                    if normalized_door_color in set(color_alias_map.values())
                    else str(raw_door_color).strip()
                )
        door_panels_requested = (
            not _open_cabinet_has_no_doors(item)
            and (
                (explicit_door_height > 0 and explicit_door_width > 0)
                or (not _microwave_cabinet_auto_door_skipped(item) and door_qty > 0)
            )
        )
        cnc_components = _read_cnc_components(row)

        # ── Per-instance: distinct cab_id + its own panel set ──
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

            if is_direct_panel_item:
                if door_color_key:
                    panels = calculate_dimensioned_door_panel(
                        dimensions_mm=[W_mm, H_mm, D_mm],
                        cab_type=cab_type,
                        cab_id=inst_cab_id,
                        color=door_color_key,
                    )
                    if not panels:
                        skipped_items.append({
                            "cab_id": inst_cab_id,
                            "item": item,
                            "type": cab_type,
                            "row": int(idx) + 2,
                            "reason": "Door panel skipped: fewer than two positive dimensions",
                        })
                else:
                    panels = []
                    skipped_items.append({
                        "cab_id": inst_cab_id,
                        "item": item,
                        "type": cab_type,
                        "row": int(idx) + 2,
                        "reason": "Door panel skipped: missing Door Panel Color",
                    })
            else:
                panels = calculate_panels(
                    width_mm=W_mm,
                    depth_mm=D_mm,
                    height_mm=H_mm,
                    cab_type=cab_type,
                    adj_shelf=adj_shelf,
                    fixed_shelf=fixed_shelf,
                    cab_id=inst_cab_id,
                    color=color_key,
                    item=item,
                    structure=structure,
                    toe_kick_height_mm=toe_kick_height_mm,
                )
            if not is_direct_panel_item and door_panels_requested and door_color_key:
                panels.extend(calculate_door_panels(
                    cabinet_width_mm=W_mm,
                    cabinet_height_mm=H_mm,
                    cab_type=cab_type,
                    cab_id=inst_cab_id,
                    color=door_color_key,
                    item=item,
                    door_qty=door_qty,
                    has_top_filler=has_top_filler,
                    explicit_height_mm=explicit_door_height,
                    explicit_width_mm=explicit_door_width,
                ))
            elif not is_direct_panel_item and door_panels_requested:
                skipped_items.append({
                    "cab_id": inst_cab_id,
                    "item": item,
                    "type": cab_type,
                    "row": int(idx) + 2,
                    "reason": "Door panel skipped: missing Door Material / Door Color",
                })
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
            }
            records.append(rec)
            cb = cabinet_breakdown.setdefault(p["cab_id"], {
                "cab_type": p["cab_type"],
                "color": p.get("color", DEFAULT_BOX_COLOR),
                "count": 0,
                "parts": [],
                "cnc_parts": [],
            })
            cb["count"] += 1
            cb["parts"].append({
                "part_id": pid,
                "component": p["component"],
                "Height": p["length"],
                "Width": p["width"],
                "cut_length": p.get("cut_length", p["length"]),
                "cut_width": p.get("cut_width", p["width"]),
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
        if standalone_cabinet is None:
            standalone_cabinet = cabinet_breakdown.setdefault(STANDALONE_BOARD_CAB_ID, {
                "cab_type": "standalone",
                "color": DEFAULT_BOX_COLOR,
                "count": 0,
                "parts": [],
                "cnc_parts": [],
            })
        for _ in range(spec["qty"]):
            pid = f"SB{standalone_counter:04d}"
            record = {
                "part_id": pid,
                "cab_id": STANDALONE_BOARD_CAB_ID,
                "cab_type": "standalone",
                "component": STANDALONE_BOARD_COMPONENT,
                "Height": spec["cut_length"],
                "Width": spec["cut_width"],
                "cut_length": spec["cut_length"],
                "cut_width": spec["cut_width"],
                "qty": 1,
                "color": DEFAULT_BOX_COLOR,
                "source_row": spec["row"],
            }
            records.append(record)
            standalone_parts.append(record)
            standalone_cabinet["parts"].append({
                "part_id": pid,
                "component": STANDALONE_BOARD_COMPONENT,
                "Height": spec["cut_length"],
                "Width": spec["cut_width"],
                "cut_length": spec["cut_length"],
                "cut_width": spec["cut_width"],
            })
            standalone_counter += 1
    if standalone_cabinet is not None:
        standalone_cabinet["count"] = len(standalone_cabinet["parts"])

    for cnc_part in cnc_parts:
        cb = cabinet_breakdown.setdefault(cnc_part["cab_id"], {
            "cab_type": cnc_part["cab_type"],
            "color": cnc_part.get("color", DEFAULT_BOX_COLOR),
            "count": 0,
            "parts": [],
            "cnc_parts": [],
        })
        cb["cnc_parts"].append({k: cnc_part[k] for k in (
            "part_id", "component", "Height", "Width", "cut_length", "cut_width", "color"
        )})

    result_df = pd.DataFrame(records, columns=[
        "part_id", "cab_id", "cab_type", "component", "Height", "Width",
        "cut_length", "cut_width", "qty", "color",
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
    if pre_cut_parts:
        print(f"  Already cut / excluded: {len(pre_cut_parts)}")
    if pre_cut_unmatched or pre_cut_rejected:
        print(f"  ⚠️  Pre-cut rows not applied: {len(pre_cut_unmatched) + len(pre_cut_rejected)}")
    if standalone_parts:
        print(f"  Standalone boards added: {len(standalone_parts)}")
    if standalone_rejected:
        print(f"  ⚠️  Standalone board rows rejected: {len(standalone_rejected)}")
    print(f"{'─' * 60}")

    # Skipped-type summary
    if skipped_items:
        print(f"  SKIPPED: {len(skipped_items)} cabinet/item row(s)")
        for s in skipped_items:
            shape = f", shape='{s['shape']}'" if s.get("shape") else ""
            reason = f" — {s['reason']}" if s.get("reason") else ""
            print(f"    • row {s['row']} {s['cab_id']} (type='{s['type']}'{shape}){reason}")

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
