"""
拉条专用大板 (dedicated stretcher boards).

拉条不封边、不见光，但宽度只有 101.6 —— 混在普通大板上时每根都要单独开一条
101.6 车道，吃掉 106.6mm 板宽，还把主板的 ×4 图案打断。真实 216 件订单实测：
8 个 `take W-101.6` 散落在 15 张大板里的 6 张上，光拉条就占 24 个机器输入值。

这里把整单拉条集中到独立 T0：

* **纵剖只有一个输入值** —— 全板等宽 101.6，一次键入切满 11 道（`uniform_rip`）。
* **横切锁步 ×4** —— 每批开 4 条并行车道、每次弹 4 根同长同时装，一组车道的
  切割序列完全一致，横切时 4 道并排一刀。
* 所有拉条车道共享一个 `stack_context_key`，剖完跨板收拢同图案的条，
  由 `_bundle_into_stacks` 组成 ×4 并排联组。

216 件订单实测：80 根 → 20 道 → 2 张 T0，5 种序列各 ×4，
输入值 24 → 12，车道长度填充 97.3%，面积利用率 80.8%（高于整单平均 74.5%）。
"""

from __future__ import annotations

from collections import defaultdict

from .constants import (
    BOARD_HEIGHT,
    MAX_STACK,
    SAW_KERF,
    STRETCHER_WIDTH,
    T0_WIDTH,
)
from .primitives import _cut_length, _cut_width, _is_stretcher_width, _r1
from .strips import _refresh_strip_pattern


def _lanes_per_sheet(trim_loss: float) -> int:
    """一张大板能开几道 101.6。"""
    usable_width = T0_WIDTH - 2 * trim_loss
    return int((usable_width + SAW_KERF) // (STRETCHER_WIDTH + SAW_KERF))


def split_stretchers(parts: list[dict], trim_loss: float) -> tuple[list[dict], list[dict]]:
    """把拉条从主排版里摘出来。

    数量不够开满一张专用板时原样退回 —— 为几根拉条开一张几乎全空的大板
    比混排更亏。
    """
    usable_length = BOARD_HEIGHT - 2 * trim_loss
    stretchers: list[dict] = []
    rest: list[dict] = []
    for part in parts:
        # 超长拉条（要跳过短边扫边的）留给主排版，专用板只收常规长度。
        if _is_stretcher_width(_cut_width(part)) and _cut_length(part) <= usable_length + 1e-6:
            stretchers.append(part)
        else:
            rest.append(part)

    if not stretchers:
        return [], parts
    total_length = sum(_cut_length(part) + SAW_KERF for part in stretchers)
    estimated_lanes = total_length / usable_length
    if estimated_lanes < _lanes_per_sheet(trim_loss):
        return [], parts
    return stretchers, rest


def _build_lockstep_lanes(parts: list[dict], color: str, trim_loss: float) -> list[dict]:
    """锁步排车道：一组 k(≤4) 条车道内容完全一致 → 横切时 k 道并排一刀。

    每轮取「剩余数量最多的那个长度」定 k，然后所有长度都以 k 根为一批弹出，
    不够 k 根的长度跳过、留给后面 k 更小的轮次。这是
    ``strips._append_symmetric_batches`` 的同一套思路，只是车道宽固定 101.6。
    """
    usable_length = BOARD_HEIGHT - 2 * trim_loss
    queues: dict[float, list[dict]] = defaultdict(list)
    for part in parts:
        queues[_r1(_cut_length(part))].append(part)
    for queue in queues.values():
        queue.sort(key=lambda part: part.get("part_id", ""))

    lanes: list[dict] = []
    while any(queues.values()):
        pending = sorted((length for length, q in queues.items() if q), reverse=True)
        group_size = min(MAX_STACK, max(len(queues[length]) for length in pending))
        group = [{"parts": [], "used": 0.0} for _ in range(group_size)]

        grew = True
        while grew:
            grew = False
            for length in pending:
                queue = queues[length]
                while len(queue) >= group_size and all(
                    lane["used"] + length + (SAW_KERF if lane["parts"] else 0) <= usable_length + 1e-6
                    for lane in group
                ):
                    for lane in group:
                        lane["used"] += length + (SAW_KERF if lane["parts"] else 0)
                        lane["parts"].append(queue.pop(0))
                    grew = True

        if not any(lane["parts"] for lane in group):
            # 没有任何长度能凑齐 group_size 根 —— 单道 FFD 收尾，保证一定有进展。
            lane = {"parts": [], "used": 0.0}
            for length in pending:
                queue = queues[length]
                while queue and lane["used"] + length + (SAW_KERF if lane["parts"] else 0) <= usable_length + 1e-6:
                    lane["used"] += length + (SAW_KERF if lane["parts"] else 0)
                    lane["parts"].append(queue.pop(0))
            group = [lane]

        lanes.extend(
            _finish_lane(lane, color, trim_loss)
            for lane in group
            if lane["parts"]
        )
    return lanes


def _finish_lane(lane: dict, color: str, trim_loss: float) -> dict:
    strip = {
        "strip_width": STRETCHER_WIDTH,
        "parts": lane["parts"],
        "color": color,
        "no_trim": False,
        "usable_length": BOARD_HEIGHT - 2 * trim_loss,
        "stretcher_phase": True,
        # 全部拉条条料共用一个横切上下文：剖完跨板收拢同图案的条一次切完。
        "stack_context_key": f"stretcher-{color}",
    }
    _refresh_strip_pattern(strip)
    return strip


def _build_dense_lanes(parts: list[dict], color: str, trim_loss: float) -> tuple[list[dict], list[dict]]:
    """Pack stretchers densely without shaping lanes for stack cutting.

    Vertical Rip uses this path so stretcher placement is driven only by
    material fill.  Longest pieces are placed first into the first lane where
    they fit; another lane is opened only when every existing lane is full.
    """
    usable_length = BOARD_HEIGHT - 2 * trim_loss
    lanes: list[dict] = []
    unplaced: list[dict] = []

    for part in sorted(parts, key=lambda item: (-_r1(_cut_length(item)), item.get("part_id", ""))):
        length = _r1(_cut_length(part))
        if length > usable_length + 1e-6:
            unplaced.append(part)
            continue

        for lane in lanes:
            needed = length + (SAW_KERF if lane["parts"] else 0.0)
            if lane["used"] + needed <= usable_length + 1e-6:
                lane["parts"].append(part)
                lane["used"] += needed
                break
        else:
            lanes.append({"parts": [part], "used": length})

    finished: list[dict] = []
    for lane in lanes:
        strip = {
            "strip_width": STRETCHER_WIDTH,
            "parts": lane["parts"],
            "color": color,
            "no_trim": False,
            "usable_length": usable_length,
            "stretcher_phase": True,
            # Deliberately no stack_context_key: this layout is fill-first and
            # must not be regrouped across sheets as a stretcher stack batch.
            "stretcher_stack_ignored": True,
        }
        _refresh_strip_pattern(strip)
        finished.append(strip)
    return finished, unplaced


def _sheets_from_lanes(lanes: list[dict], trim_loss: float) -> list[dict]:
    """Fill each dedicated T0 in order before opening the next one."""
    per_sheet = _lanes_per_sheet(trim_loss)
    usable_width = T0_WIDTH - 2 * trim_loss
    sheets: list[dict] = []
    for start in range(0, len(lanes), per_sheet):
        chunk = lanes[start:start + per_sheet]
        strips = []
        next_x = 0.0
        for lane in chunk:
            strips.append({**lane, "x_position": round(next_x, 1)})
            next_x += STRETCHER_WIDTH + SAW_KERF
        consumed = len(chunk) * STRETCHER_WIDTH + max(0, len(chunk) - 1) * SAW_KERF
        sheets.append({
            "remaining": _r1(usable_width - consumed),
            "next_x": next_x,
            "strips": strips,
            "stretcher_board": True,
            "uniform_rip": STRETCHER_WIDTH,
            "stretcher_stack_ignored": True,
        })
    return sheets


def plan_sequential_stretcher_boards(
    parts: list[dict], color: str, trim_loss: float
) -> tuple[list[dict], list[dict]]:
    """Put every stretcher on dedicated T0 sheets without stack-aware layout.

    The first sheet receives up to all available 101.6mm lanes, then the next
    sheet is opened.  The returned remainder contains only physically
    unplaceable over-length stretchers, never a deliberately deferred partial
    sheet batch.
    """
    lanes, unplaced = _build_dense_lanes(parts, color, trim_loss)
    return _sheets_from_lanes(lanes, trim_loss), unplaced


def plan_stretcher_boards(parts: list[dict], color: str, trim_loss: float) -> list[dict]:
    """拉条 → 专用 T0 大板，返回 ``_build_stacked_t0_sheet_pack`` 同款结构。"""
    if not parts:
        return []

    lanes = _build_lockstep_lanes(parts, color, trim_loss)
    per_sheet = _lanes_per_sheet(trim_loss)
    usable_width = T0_WIDTH - 2 * trim_loss

    sheets: list[dict] = []
    for start in range(0, len(lanes), per_sheet):
        chunk = lanes[start:start + per_sheet]
        strips = []
        next_x = 0.0
        for lane in chunk:
            strips.append({**lane, "x_position": round(next_x, 1)})
            next_x += STRETCHER_WIDTH + SAW_KERF
        consumed = len(chunk) * STRETCHER_WIDTH + max(0, len(chunk) - 1) * SAW_KERF
        sheets.append({
            "remaining": _r1(usable_width - consumed),
            "next_x": next_x,
            "strips": strips,
            "stretcher_board": True,
            # 全板等宽 → 纵剖是一个输入值切 N 道，不是 N 个输入值。
            "uniform_rip": STRETCHER_WIDTH,
        })
    return sheets


def plan_full_stretcher_boards(
    parts: list[dict], color: str, trim_loss: float
) -> tuple[list[dict], list[dict]]:
    """Plan only full dedicated stretcher sheets and return their remainder.

    The vertical-rip workflow finishes the regular cabinet layout first.  It
    may open dedicated stretcher sheets only when all 101.6mm lanes on a sheet
    are occupied; every lane left after the last full sheet is returned for a
    later attempt in regular-sheet residual space.
    """
    lanes = _build_lockstep_lanes(parts, color, trim_loss)
    per_sheet = _lanes_per_sheet(trim_loss)
    full_lane_count = (len(lanes) // per_sheet) * per_sheet
    full_lanes = lanes[:full_lane_count]
    remaining_parts = [part for lane in lanes[full_lane_count:] for part in lane["parts"]]
    if not full_lanes:
        return [], remaining_parts

    usable_width = T0_WIDTH - 2 * trim_loss
    sheets: list[dict] = []
    for start in range(0, len(full_lanes), per_sheet):
        chunk = full_lanes[start:start + per_sheet]
        strips = []
        next_x = 0.0
        for lane in chunk:
            strips.append({**lane, "x_position": round(next_x, 1)})
            next_x += STRETCHER_WIDTH + SAW_KERF
        consumed = len(chunk) * STRETCHER_WIDTH + max(0, len(chunk) - 1) * SAW_KERF
        sheets.append({
            "remaining": _r1(usable_width - consumed),
            "next_x": next_x,
            "strips": strips,
            "stretcher_board": True,
            "uniform_rip": STRETCHER_WIDTH,
        })
    return sheets, remaining_parts


# ── self-check ────────────────────────────────────────────────────────────
def _demo() -> None:
    """真实 216 件订单里的 80 根拉条。"""
    spec = [
        (878.4, 8), (802.2, 12), (726.0, 8), (687.9, 4),
        (649.8, 8), (573.6, 16), (421.2, 8), (268.8, 16),
    ]
    parts = []
    for length, qty in spec:
        for _ in range(qty):
            idx = len(parts) + 1
            parts.append({
                "part_id": f"S{idx:04d}", "component": "Stretcher",
                "Height": length, "Width": STRETCHER_WIDTH,
                "cut_length": length, "cut_width": STRETCHER_WIDTH,
            })

    trim_loss = 5.0
    stretchers, rest = split_stretchers(parts, trim_loss)
    assert not rest and len(stretchers) == 80, "80 根应全部走专用板"

    sheets = plan_stretcher_boards(stretchers, "White", trim_loss)
    per_sheet = _lanes_per_sheet(trim_loss)
    usable_length = BOARD_HEIGHT - 2 * trim_loss

    seen: set[str] = set()
    lanes = []
    for sheet in sheets:
        assert len(sheet["strips"]) <= per_sheet, "一张板车道数超限"
        assert sheet["remaining"] >= -1e-6, f"板宽超了: {sheet['remaining']}"
        for strip in sheet["strips"]:
            lanes.append(strip)
            assert _r1(strip["strip_width"]) == STRETCHER_WIDTH
            used = sum(_cut_length(p) for p in strip["parts"]) + (len(strip["parts"]) - 1) * SAW_KERF
            assert used <= usable_length + 1e-6, f"车道超长: {used}"
            for part in strip["parts"]:
                assert part["part_id"] not in seen, f"重复排版: {part['part_id']}"
                seen.add(part["part_id"])
    assert len(seen) == 80, f"漏排: {len(seen)}/80"

    by_pattern: dict[str, int] = defaultdict(int)
    for lane in lanes:
        by_pattern[lane["pattern_key"]] += 1
    cross_inputs = 0
    for pattern in by_pattern:
        lengths = pattern.split("|")[1].split("+")
        cross_inputs += sum(1 for i, v in enumerate(lengths) if i == 0 or v != lengths[i - 1])
    total_length = sum(_cut_length(p) for p in parts)
    fill = total_length / (len(lanes) * usable_length)

    print(f"拉条 {len(seen)} 根 → 车道 {len(lanes)} 道 → T0 {len(sheets)} 张")
    print(f"切割序列 {len(by_pattern)} 种: " + ", ".join(f"×{n}" for n in sorted(by_pattern.values(), reverse=True)))
    print(f"机器输入值 纵剖 {len(sheets)}（每板一个 101.6）+ 横切 {cross_inputs} = {len(sheets) + cross_inputs}")
    print(f"车道长度填充 {fill * 100:.1f}%")
    assert len(sheets) == 2 and len(lanes) == 20, "216 单基准: 2 张板 20 道"
    assert fill > 0.95, f"填充率退化: {fill:.3f}"
    print("OK")


if __name__ == "__main__":
    _demo()
