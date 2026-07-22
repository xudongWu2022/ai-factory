#!/usr/bin/env python3
"""排版跑分台 —— 把历史订单喂给多个变体，出分布而不是单点数字。

  python3 scripts/bench_cut.py --pull 30     # 从 Supabase 拉历史单缓存到 bench/orders/
  python3 scripts/bench_cut.py               # 跑缓存里全部单
  python3 scripts/bench_cut.py --variants prod,no_stretcher

变体 = 「零件清单变换 + 生产引擎」，不 fork 引擎。想比排版内核本身时再加新引擎。

口径（对所有变体一致，已用 REAL-216 校准）：
  叠切组 / 长切输入值  —— 与线上报表逐项对上（34 / 57）
  纵剖输入值           —— 每张大板模板内「连续同宽合并」后的条数
                          （报表显示的 take 行数另有前端分组逻辑，不作为口径）
  利用率               —— 板上零件面积 / 消耗板材面积，件数不同也可比
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import statistics
import sys
import tempfile
from itertools import groupby

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "backend"))

T0_W, T0_L = 1219.2, 2438.4
STRETCHER_W = 101.6
CACHE = os.path.join(ROOT, "bench", "orders")


# ─────────────────────────── 订单 → 零件清单 ───────────────────────────

def parts_from_cut_result(result: dict) -> list[dict]:
    """从历史 cut_result_json 反推原始零件清单。

    boards[*].parts[*] 已经是展开到单件的，qty 恒为 1。引擎自动转过向的件
    (auto_swapped) 要转回去，否则等于把上一轮的排版决策当输入喂回去。
    """
    parts = []
    for board in result.get("boards", []):
        for p in board.get("parts", []):
            h, w = float(p["Height"]), float(p["Width"])
            cl = float(p.get("cut_length", h))
            cw = float(p.get("cut_width", w))
            if p.get("auto_swapped") or p.get("rotated"):
                h, w, cl, cw = w, h, cw, cl
            parts.append({
                "part_id": p.get("part_id", f"P{len(parts) + 1:04d}"),
                "cab_id": p.get("cab_id", "-"),
                "cab_type": p.get("cab_type", "-"),
                "component": p.get("component", ""),
                "color": p.get("color", "White"),
                "Height": h, "Width": w, "cut_length": cl, "cut_width": cw,
                "qty": 1,
            })
    return parts


def load_cache(path: str) -> tuple[str, list[dict]]:
    blob = json.load(open(path, encoding="utf-8"))
    name = blob.get("order_id") or blob.get("order_no") or os.path.basename(path).rsplit(".", 1)[0]
    if "parts" in blob:
        return name, blob["parts"]
    result = blob.get("cut_result_json") or blob
    return name, parts_from_cut_result(result)


def pull(limit: int) -> None:
    try:
        from config.supabase_client import supabase
    except Exception as e:            # noqa: BLE001
        sys.exit(f"拉取需要 supabase 依赖和 .env：{e}\n  pip install supabase python-dotenv")
    # select("*")：orders 的列名随部署有出入，只依赖 id / cut_result_json
    rows = (supabase.table("orders").select("*")
            .not_.is_("cut_result_json", "null")
            .order("created_at", desc=True).limit(limit).execute()).data or []
    os.makedirs(CACHE, exist_ok=True)
    kept = 0
    for row in rows:
        result = row.get("cut_result_json") or {}
        if not result.get("boards"):          # 进度占位 / 报错的单跳过
            continue
        name = str(row.get("order_no") or row.get("file_name") or row["id"])[:40].replace("/", "_")
        parts = parts_from_cut_result(result)
        if not parts:
            continue
        json.dump({"order_id": name, "parts": parts},
                  open(os.path.join(CACHE, f"{name}.json"), "w", encoding="utf-8"),
                  ensure_ascii=False)
        kept += 1
    print(f"缓存 {kept}/{len(rows)} 单到 {CACHE}")


# ─────────────────────────── 变体 ───────────────────────────

def is_stretcher(p: dict) -> bool:
    return str(p.get("component", "")).strip().lower().startswith("stretcher") \
        or abs(float(p.get("cut_width", p["Width"])) - STRETCHER_W) < 0.05


# 变体 = (零件清单变换, 引擎参数)。stretcher_board 是引擎里的开关，不是清单变换：
# 拉条仍然全部排上板，只是集中到专用大板 —— 所以 offline 恒为空。
VARIANTS = {
    "prod":         (lambda ps: (ps, []), {}),
    "no_stretcher": (lambda ps: ([p for p in ps if not is_stretcher(p)],
                                 [p for p in ps if is_stretcher(p)]), {}),
    "stretcher_board": (lambda ps: (ps, []), {"stretcher_board": True}),
}


# ─────────────────────────── 跑一次 + 提指标 ───────────────────────────

def run(parts: list[dict], tmpdir: str, **engine_kwargs) -> dict:
    from cutting.stack import run_engine
    parts_path = os.path.join(tmpdir, "parts.xlsx")
    inv_path = os.path.join(tmpdir, "inv.xlsx")
    pd.DataFrame(parts).to_excel(parts_path, index=False)
    pd.DataFrame([dict(board_type=f"T0-{T0_W}x{T0_L}", Height=T0_L, Width=T0_W,
                       qty=99999, color=c)
                  for c in sorted({p.get("color", "White") for p in parts})]
                 ).to_excel(inv_path, index=False)
    with contextlib.redirect_stdout(io.StringIO()):
        return run_engine(parts_path, inv_path,
                          output_path=os.path.join(tmpdir, "out.json"),
                          force_t0_start=True, **engine_kwargs)


def runlen(seq) -> int:
    return len([k for k, _ in groupby(seq)])


def metrics(out: dict, offline: list[dict]) -> dict:
    boards = out["boards"]
    sheets = out.get("t0_plan", {}).get("t0_sheets", [])
    t0 = int(out["summary"]["t0_sheets_used"])

    rip = sum(runlen([s["strip_width"] for s in sh.get("strips", [])]) for sh in sheets)
    groups: dict = {}
    for b in boards:
        groups.setdefault(b.get("stack_group_id") or b["board_id"], []).append(b)
    cross = sum(runlen([p["cut_length"] for p in g[0]["parts"]]) for g in groups.values())

    parts_area = sum(b["parts_total_area"] for b in boards)
    board_area = t0 * T0_W * T0_L + sum(b["board_area"] for b in boards
                                        if b.get("source") == "inventory")
    stacks: dict[int, int] = {}
    for g in groups.values():
        stacks[len(g)] = stacks.get(len(g), 0) + 1
    return {
        "parts": sum(len(b["parts"]) for b in boards),
        "t0": t0,
        "templates": len(sheets),
        "rip": rip,
        "cross": cross,
        "inputs": rip + cross,
        "util": parts_area / board_area if board_area else 0.0,
        "stack4": stacks.get(4, 0),
        "groups": len(groups),
        "offline": len(offline),
        "offline_area": sum(p["cut_length"] * p["cut_width"] for p in offline),
    }


# ─────────────────────────── 主流程 ───────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pull", type=int, metavar="N", help="从 Supabase 拉最近 N 单")
    ap.add_argument("--dir", default=CACHE)
    ap.add_argument("--variants", default="prod,no_stretcher")
    args = ap.parse_args()

    if args.pull:
        pull(args.pull)
        return

    files = sorted(f for f in os.listdir(args.dir) if f.endswith(".json")) \
        if os.path.isdir(args.dir) else []
    if not files:
        sys.exit(f"{args.dir} 里没有订单缓存。先跑 --pull N")

    names = [v.strip() for v in args.variants.split(",")]
    for v in names:
        if v not in VARIANTS:
            sys.exit(f"未知变体 {v}，可选：{', '.join(VARIANTS)}")

    rows: list[tuple[str, dict[str, dict]]] = []
    with tempfile.TemporaryDirectory() as tmp:
        for f in files:
            order, parts = load_cache(os.path.join(args.dir, f))
            per: dict[str, dict] = {}
            for v in names:
                transform, engine_kwargs = VARIANTS[v]
                kept, offline = transform(parts)
                if not kept:
                    continue
                try:
                    per[v] = metrics(run(kept, tmp, **engine_kwargs), offline)
                except Exception as e:              # noqa: BLE001
                    print(f"  ✗ {order} / {v}: {e}")
            if per:
                rows.append((order, per))

    head = f"{'订单':<16}{'变体':<14}{'件':>5}{'T0':>5}{'模板':>5}{'纵剖':>5}{'长切':>5}{'输入值':>7}{'利用率':>8}{'×4':>4}{'离线':>6}"
    print("\n" + head)
    print("─" * len(head))
    for order, per in rows:
        for i, (v, m) in enumerate(per.items()):
            print(f"{order if i == 0 else '':<16}{v:<14}{m['parts']:>5}{m['t0']:>5}"
                  f"{m['templates']:>5}{m['rip']:>5}{m['cross']:>5}{m['inputs']:>7}"
                  f"{m['util'] * 100:>7.1f}%{m['stack4']:>4}{m['offline']:>6}")

    base = names[0]
    for v in names[1:]:
        pairs = [(p[base], p[v]) for _, p in rows if base in p and v in p]
        if not pairs:
            continue
        d_in = [b["inputs"] / max(1, b["parts"]) * 100 - a["inputs"] / max(1, a["parts"]) * 100
                for a, b in pairs]
        d_ut = [(b["util"] - a["util"]) * 100 for a, b in pairs]
        d_t0 = [b["t0"] - a["t0"] for a, b in pairs]
        wins = sum(1 for x in d_ut if x > 0.05)
        loss = sum(1 for x in d_ut if x < -0.05)
        print(f"\n{v} vs {base}（{len(pairs)} 单）")
        print(f"  利用率   赢 {wins} / 平 {len(pairs) - wins - loss} / 输 {loss}"
              f"   中位 {statistics.median(d_ut):+.1f}pp   区间 [{min(d_ut):+.1f}, {max(d_ut):+.1f}]")
        print(f"  输入值/百件            中位 {statistics.median(d_in):+.1f}"
              f"   区间 [{min(d_in):+.1f}, {max(d_in):+.1f}]")
        print(f"  T0 张数（件数不同，仅供参考）中位 {statistics.median(d_t0):+.0f}")
        off = [b["offline"] for _, b in pairs]
        if any(off):
            area = sum(b["offline_area"] for _, b in pairs) / 1e6
            print(f"  下板件数  合计 {sum(off)} 件 / {area:.1f} m²（需由余料另行切出）")


if __name__ == "__main__":
    main()
