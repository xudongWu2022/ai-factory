"""
Cloud Workflow Controller — Supabase-powered Order Pipeline

Polls Supabase for pending orders, downloads the Excel,
runs cabinet_calculator + selected cutting strategy, then pushes results back.

Usage:
  python3 -m backend.core.cloud_controller          # Run once
  python3 -m backend.core.cloud_controller --poll   # Poll continuously
"""

import os
import sys
import json
import re
import time
import inspect
import traceback
import tempfile
from datetime import datetime

# Add backend to path (both backend/ and backend/core/ callers)
backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from config.supabase_client import supabase


POLL_INTERVAL = int(os.environ.get("POLL_INTERVAL_SECONDS", "30"))
VERTICAL_RIP_QUEUE_PROTOCOL = "vertical-rip-v1-ready"
VERTICAL_RIP_CLAIMED_PROTOCOL = "vertical-rip-v1-claimed"
VERTICAL_RIP_ENGINE_FINGERPRINT = "vertical-rip-stack/v7"
FULL_SHEET_STACK_ENGINE_FINGERPRINT = "full-sheet-stack/vertical-rip-v1"
VERTICAL_RIP_LAYOUT_ORIENTATIONS = {"landscape_long_axis", "portrait_width_axis"}


def _shape_check_cut_result(result: dict) -> list:
    """
    Lightweight schema/invariant check before writing to Supabase.
    Returns a list of error message strings. Empty list = OK.
    """
    errs = []
    if not isinstance(result, dict):
        return ["result is not a dict"]

    boards = result.get("boards")
    if not isinstance(boards, list):
        errs.append("boards is missing or not a list")
        boards = []

    summary = result.get("summary")
    if not isinstance(summary, dict):
        errs.append("summary is missing or not a dict")
        summary = {}

    for key in ("boards_used", "overall_utilization", "total_parts_placed"):
        v = summary.get(key)
        if not isinstance(v, (int, float)):
            errs.append(f"summary.{key} missing or not numeric (got {type(v).__name__})")

    ou = summary.get("overall_utilization")
    if isinstance(ou, (int, float)) and not (0 <= ou <= 1.0001):
        errs.append(f"summary.overall_utilization out of [0,1]: {ou}")

    if isinstance(summary.get("boards_used"), int) and summary["boards_used"] != len(boards):
        errs.append(f"summary.boards_used ({summary['boards_used']}) != len(boards) ({len(boards)})")

    for i, b in enumerate(boards):
        if not isinstance(b, dict):
            errs.append(f"boards[{i}] not a dict")
            continue
        for k in ("board_id", "board", "board_size"):
            if not isinstance(b.get(k), str):
                errs.append(f"boards[{i}].{k} missing or not a string")
        if not isinstance(b.get("parts"), list):
            errs.append(f"boards[{i}].parts missing or not a list")
        for k in ("strip_width", "trim_loss", "saw_kerf"):
            if not isinstance(b.get(k), (int, float)):
                errs.append(f"boards[{i}].{k} missing or not numeric")
        util = b.get("utilization")
        if not isinstance(util, (int, float)) or not (0 <= util <= 1.0001):
            errs.append(f"boards[{i}].utilization out of [0,1] or missing")

        for j, p in enumerate(b.get("parts") or []):
            if not isinstance(p, dict):
                errs.append(f"boards[{i}].parts[{j}] not a dict")
                continue
            if not isinstance(p.get("part_id"), str):
                errs.append(f"boards[{i}].parts[{j}].part_id missing/not str")
            h, w = p.get("Height"), p.get("Width")
            if not isinstance(h, (int, float)) or h <= 0:
                errs.append(f"boards[{i}].parts[{j}].Height invalid: {h}")
            if not isinstance(w, (int, float)) or w <= 0:
                errs.append(f"boards[{i}].parts[{j}].Width invalid: {w}")

    return errs


def _summarize_box_colors(cabinet_breakdown: dict | None) -> str:
    """Build a compact cabinet color distribution from cabinet_breakdown."""
    if not cabinet_breakdown:
        return ""
    counts: dict[str, int] = {}
    for cb in cabinet_breakdown.values():
        color = cb.get("color") or "WhiteBirch"
        counts[color] = counts.get(color, 0) + 1
    if not counts:
        return ""
    return " + ".join(f"{count}×{color}" for color, count in sorted(counts.items()))


def _upload_settings(order: dict) -> dict:
    """Read upload settings from dedicated columns or legacy-compatible JSON."""
    payload = order.get("cut_result_json")
    if isinstance(payload, dict):
        settings = payload.get("upload_settings")
        if isinstance(settings, dict):
            return settings
    return {}


def _worker_protocol(order: dict) -> str | None:
    payload = order.get("cut_result_json")
    return payload.get("worker_protocol") if isinstance(payload, dict) else None


def _is_ready_vertical_rip_order(order: dict) -> bool:
    return (
        order.get("status") == "processing"
        and _worker_protocol(order) == VERTICAL_RIP_QUEUE_PROTOCOL
    )


def _order_setting(order: dict, upload_settings: dict, key: str, default=None):
    """Resolve an order setting, preferring explicit upload JSON over DB defaults."""
    if key in upload_settings and upload_settings.get(key) is not None:
        return upload_settings[key]
    value = order.get(key)
    return default if value is None else value


def _is_missing_order_settings_column(exc: Exception) -> bool:
    """Return True only for an error indicating an absent REST column.

    Supabase/PostgREST value and constraint errors can mention a column name
    (notably ``cabinet_structure``) without indicating that the schema is
    stale.  Those errors must be propagated instead of silently dropping
    settings from the update payload.
    """
    text = str(exc).lower()

    # PostgREST's canonical response for a column absent from the schema
    # cache, plus the common PostgreSQL/REST equivalent token.
    if "pgrst204" in text or "column-not-found" in text:
        return True

    # Typical PostgREST wording: "could not find the 'foo' column ... in the
    # schema cache".  Require both the cache context and explicit absence
    # wording; a constraint/value error mentioning the column is not enough.
    if "schema cache" in text and "column" in text:
        return any(phrase in text for phrase in ("could not find", "not found", "does not exist"))

    # PostgreSQL undefined-column wording when the schema-cache context is
    # omitted.  Keep this deliberately narrow to avoid matching arbitrary
    # messages containing a settings column name.
    return bool(re.search(r"\bcolumn\b[^\n]*(?:does not exist|not found)", text))


def _progress_payload(order: dict, pct: int, msg: str) -> dict:
    payload = {"progress": pct, "message": msg}
    settings = _upload_settings(order)
    if settings:
        payload["upload_settings"] = settings
    protocol = _worker_protocol(order)
    if protocol in {VERTICAL_RIP_QUEUE_PROTOCOL, VERTICAL_RIP_CLAIMED_PROTOCOL}:
        payload["worker_protocol"] = VERTICAL_RIP_CLAIMED_PROTOCOL
    return payload


def fetch_pending_orders():
    """Get standard pending orders plus explicitly fenced Vertical Rip jobs."""
    pending = supabase.table("orders").select("*").eq("status", "pending").order("created_at").execute()
    vertical_ready = (
        supabase.table("orders")
        .select("*")
        .eq("status", "processing")
        .contains("cut_result_json", {"worker_protocol": VERTICAL_RIP_QUEUE_PROTOCOL})
        .order("created_at")
        .execute()
    )
    return (pending.data or []) + (vertical_ready.data or [])


def claim_order(order: dict) -> bool:
    """Atomically claim a normal pending or explicitly-ready Vertical Rip order."""
    expected_status = "processing" if _is_ready_vertical_rip_order(order) else "pending"
    query = (
        supabase.table("orders")
        .update({
            "status": "processing",
            "cut_result_json": _progress_payload(order, 5, "开始处理订单..."),
        })
        .eq("id", order["id"])
        .eq("status", expected_status)
    )
    if expected_status == "processing":
        query = query.contains(
            "cut_result_json", {"worker_protocol": VERTICAL_RIP_QUEUE_PROTOCOL}
        )
    result = query.execute()
    if result.data:
        return True
    print(f"  ↪️  Order {order['job_id']} was already claimed by another worker; skipping")
    return False


def _vertical_rip_contract_errors(
    result: dict,
    expected_fingerprint: str = VERTICAL_RIP_ENGINE_FINGERPRINT,
) -> list[str]:
    """Return errors when a vertical result was produced by the wrong engine."""
    errors: list[str] = []
    if result.get("engine_fingerprint") != expected_fingerprint:
        errors.append("missing or invalid engine fingerprint")

    summary = result.get("summary")
    if not isinstance(summary, dict) or summary.get("engine_fingerprint") != expected_fingerprint:
        errors.append("summary is missing the engine fingerprint")

    t0_plan = result.get("t0_plan")
    sheets = t0_plan.get("t0_sheets") if isinstance(t0_plan, dict) else None
    if not isinstance(sheets, list):
        errors.append("missing T0 sheet direction metadata")
    else:
        for index, sheet in enumerate(sheets, start=1):
            if sheet.get("layout_orientation") not in VERTICAL_RIP_LAYOUT_ORIENTATIONS:
                errors.append(f"T0 sheet {index} is missing a valid layout orientation")
    return errors


def download_order_file(order: dict) -> str | None:
    """Download the order Excel from Supabase Storage to a temp file."""
    file_url = order.get("file_url")
    if not file_url:
        print(f"  ⚠️  No file_url for order {order['job_id']}")
        return None

    try:
        # Extract storage path from the public URL
        # URL format: https://xxx.supabase.co/storage/v1/object/public/order-files/orders/...
        storage_path = file_url.split("/order-files/")[-1]

        response = supabase.storage.from_("order-files").download(storage_path)

        tmp_path = os.path.join(tempfile.gettempdir(), f"{order['job_id']}_order.xlsx")
        with open(tmp_path, "wb") as f:
            f.write(response)

        print(f"  📥 Downloaded: {tmp_path}")
        return tmp_path

    except Exception as e:
        print(f"  ❌ Download failed: {e}")
        return None


def process_order(order: dict):
    """Run the full pipeline for a single order."""
    job_id = order["job_id"]
    print(f"\n{'═' * 55}")
    print(f"  🔄 Processing Order: {job_id}")
    print(f"{'═' * 55}")

    def update_progress(pct: int, msg: str):
        supabase.table("orders").update({
            "status": "processing",
            "cut_result_json": _progress_payload(order, pct, msg)
        }).eq("id", order["id"]).execute()

    if (
        order.get("status") == "pending" or _is_ready_vertical_rip_order(order)
    ) and not claim_order(order):
        return

    try:
        update_progress(10, "正在下载订单文件...")
        # 1. Download the order file
        order_path = download_order_file(order)
        if not order_path:
            # If no file to download, check if there's a local file
            # Try common locations
            for candidate in [
                f"test_order.xlsx",
                os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "..", "test_order.xlsx"),
            ]:
                if os.path.exists(candidate):
                    order_path = candidate
                    print(f"  📂 Using local file: {order_path}")
                    break

            if not order_path:
                raise FileNotFoundError("No order file available (no file_url and no local file)")

        # 2. Run Cabinet Calculator
        update_progress(30, "正在拆解柜体零件...")
        print(f"\n  Step 1: Cabinet Calculator")
        # Ensure backend root is importable
        import importlib.util
        calc_path = os.path.join(backend_dir, "cabinet_calculator.py")
        spec = importlib.util.spec_from_file_location("cabinet_calculator", calc_path)
        cab_mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cab_mod)
        calc_order = cab_mod.process_order

        # Structure is an order-level setting, with legacy v2 as the default.
        # Keep normalization in the calculator module so all callers share the
        # same accepted values and fallback behavior.
        upload_settings = _upload_settings(order)
        raw_structure = _order_setting(order, upload_settings, "cabinet_structure")
        normalize_structure = getattr(cab_mod, "normalize_cabinet_structure", lambda value: "v1" if str(value or "").strip() == "v1" else "v2")
        cabinet_structure = normalize_structure(raw_structure)
        normalize_toe_kick = getattr(cab_mod, "normalize_toe_kick_height", lambda value: 100.6)
        raw_toe_kick = _order_setting(order, upload_settings, "toe_kick_height_mm")
        toe_kick_height_mm = normalize_toe_kick(raw_toe_kick)
        # Order-level default board thickness. Individual order rows may override
        # it with a Thickness column, so one order can mix 18mm carcasses and
        # 15mm drawer boxes; the cutting engines keep those on separate sheets.
        normalize_thickness = getattr(cab_mod, "normalize_board_thickness", lambda value, default=18.0: 18.0)
        raw_thickness = _order_setting(order, upload_settings, "board_thickness_mm")
        board_thickness_mm = normalize_thickness(raw_thickness)

        parts_path = os.path.join(tempfile.gettempdir(), f"{job_id}_parts.xlsx")
        calc_kwargs = {}
        if "include_skipped_items" in inspect.signature(calc_order).parameters:
            calc_kwargs["include_skipped_items"] = True
        if "structure" in inspect.signature(calc_order).parameters:
            calc_kwargs["structure"] = cabinet_structure
        if "toe_kick_height_mm" in inspect.signature(calc_order).parameters:
            calc_kwargs["toe_kick_height_mm"] = toe_kick_height_mm
        if "board_thickness_mm" in inspect.signature(calc_order).parameters:
            calc_kwargs["board_thickness_mm"] = board_thickness_mm

        calc_result = calc_order(order_path, parts_path, **calc_kwargs)
        cnc_parts = []
        pre_cut_result = {"matched": [], "unmatched": [], "rejected": []}
        if len(calc_result) == 5:
            parts_df, cabinet_breakdown, skipped_items, cnc_parts, pre_cut_result = calc_result
        elif len(calc_result) == 4:
            parts_df, cabinet_breakdown, skipped_items, cnc_parts = calc_result
        elif len(calc_result) == 3:
            parts_df, cabinet_breakdown, skipped_items = calc_result
        elif len(calc_result) == 2:
            parts_df, cabinet_breakdown = calc_result
            skipped_items = []
        else:
            raise ValueError(
                f"Unexpected cabinet_calculator.process_order return shape: {len(calc_result)} values"
            )

        unknown_color_rows = [
            s for s in skipped_items
            if "unknown Box Color" in str(s.get("reason", ""))
        ]
        if unknown_color_rows:
            details = "; ".join(
                f"row {s.get('row')} {s.get('cab_id')}: {s.get('reason')}"
                for s in unknown_color_rows
            )
            raise ValueError(f"Unknown Box Color in order: {details}")

        # Count cabinet types for summary
        import pandas as pd
        order_df = pd.read_excel(order_path)
        order_df.columns = [c.replace("\n", " ").strip() for c in order_df.columns]
        type_col = None
        for c in order_df.columns:
            if c.lower().strip() == "type":
                type_col = c
                break

        cab_summary = f"{len(order_df)} cabinets"
        if type_col:
            counts = order_df[type_col].str.lower().value_counts()
            parts_list = []
            for t in ["wall", "base", "tall"]:
                if t in counts.index:
                    parts_list.append(f"{counts[t]}{t[0].upper()}")
            if parts_list:
                cab_summary = f"{len(order_df)} ({'/'.join(parts_list)})"
        partial_items = [s for s in skipped_items if s.get("status") == "partial"]
        hard_skipped_items = [s for s in skipped_items if s.get("status") != "partial"]
        if partial_items:
            cab_summary = f"{cab_summary} + {len(partial_items)} partial"
        if hard_skipped_items:
            cab_summary = f"{cab_summary} + {len(hard_skipped_items)} skipped"
        color_summary = _summarize_box_colors(cabinet_breakdown)
        if color_summary:
            cab_summary = f"{cab_summary} | {color_summary}"

        # 3. Run Cutting Engine
        update_progress(60, "正在进行 AI 智能排版裁切计算...")
        print(f"\n  Step 2: Cutting Engine")

        cut_result_path = os.path.join(tempfile.gettempdir(), f"{job_id}_cut_result.json")
        upload_settings = dict(_upload_settings(order))
        upload_settings["cabinet_structure"] = cabinet_structure
        upload_settings["toe_kick_height_mm"] = toe_kick_height_mm
        upload_settings["board_thickness_mm"] = board_thickness_mm
        cut_mode = _order_setting(order, upload_settings, "cut_mode", "t0_start")
        force_t0_start = cut_mode == "t0_start" or bool(order.get("force_t0_start"))
        cut_algorithm = _order_setting(order, upload_settings, "cut_algorithm", "efficient")
        # stack_stretcher = stack_efficiency + 拉条专用大板，共用同一个引擎和设置项。
        # vertical_rip_stack 也是带修边配置的叠切策略，但使用独立的纵切引擎。
        is_stack = cut_algorithm in (
            "full_sheet_stack",
            "stack_efficiency",
            "stack_stretcher",
            "vertical_rip_stack",
        )
        raw_trim_loss = _order_setting(order, upload_settings, "trim_loss_mm")
        trim_loss_mm = float(5 if raw_trim_loss is None else raw_trim_loss)
        if force_t0_start:
            print("  🟧 Production mode: T0 Start (ignore T1 inventory)")
        if parts_df.empty:
            print("  ℹ️  All generated parts are already cut or assigned to CNC; no saw-cut plan required")
            result = {
                "boards": [],
                "t0_plan": None,
                "used_inventory": [],
                "recovered_inventory": [],
                "summary": {
                    "boards_used": 0,
                    "total_parts_placed": 0,
                    "overall_utilization": 0,
                    "total_waste": 0,
                },
            }
        elif cut_algorithm == "vertical_rip_stack":
            print(f"  🟪 Algorithm: Vertical Rip Stack (trim={trim_loss_mm:g}mm)")
            from cutting.stack.vertical_rip import run_engine as run_vertical_rip_engine
            result = run_vertical_rip_engine(
                parts_path=parts_path,
                output_path=cut_result_path,
                cabinet_breakdown=cabinet_breakdown,
                force_t0_start=force_t0_start,
                trim_loss_mm=trim_loss_mm,
            )
        elif cut_algorithm == "full_sheet_stack":
            print(f"  🟥 Algorithm: Full Sheet Stack (material-optimized Vertical Rip, trim={trim_loss_mm:g}mm)")
            from cutting.stack.full_sheet_stack import run_engine as run_full_sheet_stack_engine
            result = run_full_sheet_stack_engine(
                parts_path=parts_path,
                output_path=cut_result_path,
                cabinet_breakdown=cabinet_breakdown,
                force_t0_start=force_t0_start,
                trim_loss_mm=trim_loss_mm,
            )
        elif is_stack:
            # 拉条一律走专用大板，stack_efficiency 和历史的 stack_stretcher
            # 现在是同一套行为 —— 后者只作为老订单的算法名保留。
            print(f"  🟦 Algorithm: Stack Efficiency (trim={trim_loss_mm:g}mm)")
            from cutting.stack import run_engine as run_stack_engine
            result = run_stack_engine(
                parts_path=parts_path,
                output_path=cut_result_path,
                cabinet_breakdown=cabinet_breakdown,
                force_t0_start=force_t0_start,
                trim_loss_mm=trim_loss_mm,
                stretcher_board=True,
            )
        else:
            print("  🟩 Algorithm: Efficient (existing engine config)")
            from cutting.efficient import run_engine as run_efficient_engine
            result = run_efficient_engine(
                parts_path=parts_path,
                output_path=cut_result_path,
                cabinet_breakdown=cabinet_breakdown,
                force_t0_start=force_t0_start,
            )
        if cut_algorithm in {"vertical_rip_stack", "full_sheet_stack"}:
            expected_fingerprint = (
                FULL_SHEET_STACK_ENGINE_FINGERPRINT
                if cut_algorithm == "full_sheet_stack"
                else VERTICAL_RIP_ENGINE_FINGERPRINT
            )
            contract_errors = _vertical_rip_contract_errors(result, expected_fingerprint)
            if contract_errors:
                raise ValueError(
                    f"{cut_algorithm} result contract violation: " + "; ".join(contract_errors)
                )
        result["cut_algorithm"] = cut_algorithm
        result["cabinet_structure"] = cabinet_structure
        result["toe_kick_height_mm"] = toe_kick_height_mm
        result["board_thickness_mm"] = board_thickness_mm
        result["upload_settings"] = upload_settings
        # CNC parts are intentionally excluded from parts.xlsx and the saw
        # cutting engine. Keep them in the result so the CNC workstation has
        # an explicit, auditable hand-off list.
        result["cnc_parts"] = cnc_parts
        result["pre_cut_parts"] = pre_cut_result.get("matched", [])
        result["pre_cut_unmatched"] = [
            *pre_cut_result.get("unmatched", []),
            *pre_cut_result.get("rejected", []),
        ]
        result["standalone_boards"] = pre_cut_result.get("standalone_boards", [])
        result["standalone_board_rejected"] = pre_cut_result.get("standalone_rejected", [])
        result.setdefault("summary", {})["pre_cut_parts"] = len(result["pre_cut_parts"])
        result.setdefault("summary", {})["cnc_parts"] = len(cnc_parts)
        result.setdefault("summary", {})["standalone_boards"] = len(result["standalone_boards"])
        result.setdefault("summary", {})["cut_algorithm"] = cut_algorithm
        result["summary"]["cabinet_structure"] = cabinet_structure
        result["summary"]["toe_kick_height_mm"] = toe_kick_height_mm
        result["summary"]["board_thickness_mm"] = board_thickness_mm
        if is_stack:
            result["summary"]["config_trim_loss_mm"] = trim_loss_mm

        update_progress(95, "生成最终排版报告...")

        # NOTE: Inventory deduction is now handled when user confirms cutting
        # is complete via the frontend (status → cut_done). This prevents
        # premature deduction before actual cutting occurs.
        # Old code: deduct_inventory_supabase(result["boards"])

        if skipped_items:
            issues = result.setdefault("issues", {})
            integrity_list = issues.setdefault("integrity", [])
            for s in skipped_items:
                is_partial = s.get("status") == "partial"
                code = "PARTIAL_ORDER_ROW" if is_partial else "SKIPPED_ORDER_ROW"
                msg = f"Row {s['row']} ({s['cab_id']}): partial output" if is_partial else f"Row {s['row']} ({s['cab_id']}): skipped"
                if s.get("reason"):
                    msg = f"{msg} — {s['reason']}"
                elif s.get("type"):
                    code = "SKIPPED_UNKNOWN_TYPE"
                    msg = f"Row {s['row']} ({s['cab_id']}): type '{s['type']}' not in wall/base/tall — skipped"
                integrity_list.append({
                    "code": code,
                    "severity": "warning",
                    "msg": msg,
                    "ref": s,
                })

        # 5. Update order in Supabase
        summary = result["summary"]

        # Schema / invariant guard: surface bad data, but still write so user can see.
        shape_errs = _shape_check_cut_result(result)
        if shape_errs:
            print(f"\n⚠️  Schema contract violated ({len(shape_errs)} issue(s)) for job {job_id}:")
            for e in shape_errs[:10]:
                print(f"   • {e}")
            issues = result.setdefault("issues", {})
            schema_list = issues.setdefault("schema", [])
            for e in shape_errs:
                schema_list.append({"code": "SCHEMA_VIOLATION", "severity": "error", "msg": e})

        # Keep warnings inside cut_result_json/issues while using the stable
        # completed status already supported by the DB constraint and frontend.
        status_value = "completed"

        update_payload = {
            "status": status_value,
            "utilization": summary["overall_utilization"],
            "boards_used": summary["boards_used"],
            "total_parts": summary["total_parts_placed"],
            "cabinets_summary": cab_summary,
            "cut_result_json": result,
            "cut_mode": "t0_start" if force_t0_start else "inventory_first",
            "cut_algorithm": cut_algorithm,
            "cabinet_structure": cabinet_structure,
            "toe_kick_height_mm": toe_kick_height_mm,
            "board_thickness_mm": board_thickness_mm,
            "trim_loss_mm": trim_loss_mm if is_stack else order.get("trim_loss_mm"),
            "completed_at": datetime.now().isoformat(),
        }
        try:
            supabase.table("orders").update(update_payload).eq("id", order["id"]).execute()
        except Exception as update_error:
            if not _is_missing_order_settings_column(update_error):
                raise
            fallback_payload = dict(update_payload)
            fallback_payload.pop("cut_algorithm", None)
            fallback_payload.pop("cabinet_structure", None)
            fallback_payload.pop("toe_kick_height_mm", None)
            fallback_payload.pop("board_thickness_mm", None)
            fallback_payload.pop("trim_loss_mm", None)
            print("  ⚠️  Supabase REST schema missing order setting columns; writing settings inside cut_result_json only")
            supabase.table("orders").update(fallback_payload).eq("id", order["id"]).execute()

        # 6. Insert BOM history
        supabase.table("bom_history").delete().eq("job_id", job_id).execute()
        supabase.table("bom_history").insert({
            "job_id": job_id,
            "boards_used": summary["boards_used"],
            "total_parts": summary["total_parts_placed"],
            "overall_utilization": summary["overall_utilization"],
            "total_waste_mm": summary["total_waste"],
            "total_cost": 0,  # TODO: cost calculation
        }).execute()

        print(f"\n  ✅ Order {job_id} completed!")
        print(f"     Utilization: {summary['overall_utilization']*100:.1f}%")
        print(f"     Boards used: {summary['boards_used']}")
        print(f"     Parts placed: {summary['total_parts_placed']}")

    except Exception as e:
        err_detail = traceback.format_exc()
        print(f"\n  ❌ Order {job_id} FAILED!")
        print(err_detail)

        supabase.table("orders").update({
            "status": "failed",
            "cut_result_json": {"error": str(e), "traceback": err_detail},
            "completed_at": datetime.now().isoformat(),
        }).eq("id", order["id"]).execute()

        print(f"\n  ❌ Order {job_id} failed: {e}")


def run_once():
    """Check for pending orders and process them."""
    print(f"\n🔍 Checking for pending orders...")
    orders = fetch_pending_orders()

    if not orders:
        print("  No pending orders found.")
        return 0

    print(f"  Found {len(orders)} pending order(s)")

    for order in orders:
        process_order(order)

    return len(orders)


def run_poll():
    """Continuously poll for new orders."""
    print(f"🏭 Cloud Workflow Controller — Polling mode")
    print(f"   Interval: {POLL_INTERVAL}s")
    print(f"   Press Ctrl+C to stop\n")

    while True:
        try:
            processed = run_once()
            if processed == 0:
                print(f"  💤 Sleeping {POLL_INTERVAL}s...")
            time.sleep(POLL_INTERVAL)
        except KeyboardInterrupt:
            print("\n\n🛑 Polling stopped.")
            break
        except Exception as e:
            print(f"\n⚠️  Poll error: {e}")
            time.sleep(POLL_INTERVAL)


if __name__ == "__main__":
    if "--poll" in sys.argv:
        run_poll()
    else:
        run_once()
