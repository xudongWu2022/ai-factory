"""
T0 sheet packing for the stack-efficiency engine.

Packs strips onto T0 sheets, merges identical-pattern sheets into stacked
groups (叠切), finalizes the per-sheet plan without creating recovery stock,
builds color-scoped inventory views, and bundles strips into stacks.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .constants import (
    BOARD_HEIGHT,
    CROSS_BATCH_STACKING,
    CROSS_WIDTH_STACKING,
    FALLBACK_T1_BY_WIDTH,
    MAX_STACK,
    SAW_KERF,
    STACK_PREFERENCE,
    STANDARD_NARROW,
    T0_WIDTH,
    WIDTH_RESIDUAL_RECOVERY,
)
from .primitives import _cut_length, _r1, _stamp_stack_meta, _t0_board_type
from .recovery import (
    _choose_recovery_combo,
    _recovery_cost,
    _residual_scrap,
    _t0_strip_consumed_width,
    _t0_strip_source_width,
)

from cutting.efficient import DEFAULT_BOARD_THICKNESS, DEFAULT_BOX_COLOR


def _append_strip_to_t0_sheet(sheet: dict, strip: dict) -> bool:
    source_width = _t0_strip_consumed_width(strip)
    needed = source_width + (SAW_KERF if sheet["strips"] else 0)
    if sheet["remaining"] < needed - 1e-6:
        return False
    x_position = sheet["next_x"] if sheet["strips"] else 0.0
    sheet["strips"].append({**strip, "x_position": round(x_position, 1)})
    sheet["remaining"] -= needed
    sheet["next_x"] = x_position + source_width + SAW_KERF
    return True


def _build_t0_sheet_pack(strips: list[dict], trim_loss: float) -> list[dict]:
    usable_width = T0_WIDTH - 2 * trim_loss

    sorted_strips = sorted(
        strips,
        key=lambda strip: (-_t0_strip_consumed_width(strip), strip.get("pattern_key", "")),
    )

    sheets: list[dict] = []
    for strip in sorted_strips:
        placed = False
        for sheet in sheets:
            if _append_strip_to_t0_sheet(sheet, strip):
                placed = True
                break
        if placed:
            continue

        source_width = _t0_strip_consumed_width(strip)
        sheets.append({
            "remaining": usable_width - source_width,
            "next_x": source_width + SAW_KERF,
            "strips": [{**strip, "x_position": 0.0}],
        })
    return sheets


def _build_stacked_t0_sheet_pack(strips: list[dict], trim_loss: float) -> list[dict]:
    """Pack strips onto T0 sheets in identical ×4/×3/×2 groups (叠切优先).

    Same-``pattern_key`` strips are bundled 4/3/2/1 (STACK_PREFERENCE). Each
    bundle of multiplicity ``m`` occupies one slot on an ``m``-layer template
    sheet; every template is emitted as ``m`` contiguous physical sheets with
    identical strip layouts, so ``_merge_stackable_t0_sheets`` merges them into
    a ×m stack by construction instead of by FFD coincidence.

    Template placement is best-fit on consumed width, scored by the scrap that
    would remain after ripping RECOVERY_WIDTHS (608.6/303.8) from the residual —
    residuals are shaped toward recoverable 24"/12" strips, away from the
    90–308mm dead zone.

    Sparse-template demotion (拆稀疏叠切): a high-multiplicity template whose
    residual could host a pending lower-multiplicity bundle is split (4→2+2,
    3→2+1, 2→1+1) and re-packed densely with those bundles. Cross-cut
    stacking is unaffected — the split strips still bundle back into one ×4
    stack via the global cut-signature pool — so this trades a rip setup for
    parts-first sheet fill (零件 > 回收 > 废料).
    """
    usable_width = T0_WIDTH - 2 * trim_loss

    by_pattern: dict[str, list[dict]] = defaultdict(list)
    for strip in strips:
        by_pattern[str(strip.get("pattern_key", ""))].append(strip)

    pools: dict[int, list[list[dict]]] = defaultdict(list)
    for pattern in sorted(by_pattern.keys()):
        group = by_pattern[pattern]
        cursor = 0
        for size in STACK_PREFERENCE:
            while len(group) - cursor >= size:
                pools[size].append(group[cursor:cursor + size])
                cursor += size

    def pack_units(units: list[list[list[dict]]]) -> list[dict]:
        templates: list[dict] = []
        for unit in units:
            width = sum(_t0_strip_consumed_width(b[0]) for b in unit) \
                + max(0, len(unit) - 1) * SAW_KERF
            best: tuple[tuple[float, float], dict] | None = None
            for template in templates:
                needed = width + (SAW_KERF if template["bundles"] else 0)
                if template["remaining"] < needed - 1e-6:
                    continue
                after = template["remaining"] - needed
                score = (_residual_scrap(after, len(template["bundles"]) + len(unit)), after)
                if best is None or score < best[0]:
                    best = (score, template)
            if best is not None:
                template = best[1]
                template["remaining"] -= width + (SAW_KERF if template["bundles"] else 0)
                template["bundles"].extend(unit)
            else:
                templates.append({
                    "remaining": usable_width - width,
                    "bundles": list(unit),
                })
        return templates

    def build_units(bundles: list[list[dict]]) -> list[list[list[dict]]]:
        """Fuse same-cut-signature bundles into side-by-side units (并排联组).

        Lanes with identical length sequences placed adjacently on ONE
        template come off the rip together and cross-cut side-by-side with a
        single machine input — no cross-batch strip collection. A unit is a
        list of bundles packed atomically; width capped at the usable sheet.
        """
        if not CROSS_WIDTH_STACKING:
            return [[bundle] for bundle in bundles]
        by_sig: dict[str, list[list[dict]]] = defaultdict(list)
        for bundle in bundles:
            by_sig[_strip_cut_signature(bundle[0])].append(bundle)
        units: list[list[list[dict]]] = []
        for sig in sorted(by_sig.keys()):
            group = sorted(by_sig[sig], key=lambda b: -_t0_strip_consumed_width(b[0]))
            current: list[list[dict]] = []
            current_width = 0.0
            for bundle in group:
                width = _t0_strip_consumed_width(bundle[0])
                added = width + (SAW_KERF if current else 0)
                if current and current_width + added > usable_width + 1e-6:
                    units.append(current)
                    current, current_width = [bundle], width
                else:
                    current.append(bundle)
                    current_width += added
            if current:
                units.append(current)
        return units

    def unit_width(unit: list[list[dict]]) -> float:
        return sum(_t0_strip_consumed_width(bundle[0]) for bundle in unit) \
            + max(0, len(unit) - 1) * SAW_KERF

    sheets: list[dict] = []
    for multiplicity in (4, 3, 2, 1):
        bundles = pools.get(multiplicity) or []
        if not bundles:
            continue
        units = build_units(bundles)
        units.sort(key=lambda unit: (
            -unit_width(unit),
            str(unit[0][0].get("pattern_key", "")),
        ))
        templates = pack_units(units)

        if multiplicity > 1:
            pending_widths = [
                _t0_strip_consumed_width(bundle[0])
                for lower in range(1, multiplicity)
                for bundle in pools.get(lower, [])
            ]
            min_pending = min(pending_widths) if pending_widths else None
            if min_pending is not None:
                kept: list[dict] = []
                upper = (multiplicity + 1) // 2
                for template in templates:
                    if template["remaining"] >= min_pending + SAW_KERF - 1e-6:
                        for bundle in template["bundles"]:
                            pools[upper].append(bundle[:upper])
                            pools[multiplicity - upper].append(bundle[upper:])
                    else:
                        kept.append(template)
                templates = kept

        for template in templates:
            for layer in range(multiplicity):
                layer_strips: list[dict] = []
                next_x = 0.0
                for bundle in template["bundles"]:
                    strip = bundle[layer]
                    layer_strips.append({**strip, "x_position": round(next_x, 1)})
                    next_x += _t0_strip_consumed_width(strip) + SAW_KERF
                sheets.append({
                    "remaining": template["remaining"],
                    "next_x": next_x,
                    "strips": layer_strips,
                })
    return sheets


def _t0_sheet_rip_signature(sheet: dict) -> tuple[tuple[float, str], ...]:
    """Compute a full identity signature for a T0 sheet.

    Two sheets share a signature only when both rip widths AND length-cut
    patterns match in the same order. This matches the physical machine
    constraint where stacked sheets go through both rip and cross-cut as
    a single bundled operation — so every layer must produce the same
    parts in the same positions, not just share rip widths.
    """
    sig: list[tuple[float, str]] = []
    for strip in sheet.get("strips", []):
        if strip.get("t0_source_strip_secondary"):
            continue
        sig.append((_r1(strip["strip_width"]), str(strip.get("pattern_key", ""))))
    return tuple(sig)


def _merge_stackable_t0_sheets(sheets: list[dict], max_stack: int = MAX_STACK) -> list[dict]:
    """Merge T0 sheets with identical rip signatures into stacked groups.

    When two (or more) T0 sheets share the exact same strip layout —
    same widths, same pattern keys in the same order — they can be cut
    together by physically stacking the raw T0 sheets (叠切 ×N).

    The merged entry keeps the strips from the **first** sheet as the
    representative pattern and stores the additional layers' strips in
    ``t0_stacked_layers``.  ``t0_sheet_stack`` records the total layer
    count (≤ ``max_stack``, default MAX_STACK) so downstream code knows
    how many physical raw sheets this entry consumes.
    """
    max_stack = max(1, min(MAX_STACK, int(max_stack or MAX_STACK)))
    if max_stack < 2:
        return sheets

    from collections import defaultdict as _dd
    by_sig: dict[tuple[float, ...], list[int]] = _dd(list)
    for idx, sheet in enumerate(sheets):
        sig = _t0_sheet_rip_signature(sheet)
        by_sig[sig].append(idx)

    merged: list[dict] = []
    consumed: set[int] = set()

    for sig, indices in by_sig.items():
        remaining_indices = [i for i in indices if i not in consumed]
        cursor = 0
        while cursor < len(remaining_indices):
            # Prefer stack of max_stack; fall back to singles
            take = min(max_stack, len(remaining_indices) - cursor)
            group_indices = remaining_indices[cursor:cursor + take]
            cursor += take

            primary = sheets[group_indices[0]]
            consumed.add(group_indices[0])

            if take == 1:
                primary["t0_sheet_stack"] = 1
                merged.append(primary)
                continue

            # Merge: primary keeps its strips; stacked layers are stored
            stacked_layers: list[list[dict]] = []
            for layer_idx in group_indices[1:]:
                consumed.add(layer_idx)
                stacked_layers.append(sheets[layer_idx]["strips"])

            primary["t0_sheet_stack"] = take
            primary["t0_stacked_layers"] = stacked_layers
            merged.append(primary)

    return merged


def _place_stretcher_source_group_on_t0(
    source_strips: list[dict],
    sheets: list[dict],
    trim_loss: float,
) -> None:
    if not source_strips:
        return
    primary = source_strips[0]
    for secondary in source_strips[1:]:
        secondary["t0_source_strip_secondary"] = True

    for sheet in sheets:
        if _append_strip_to_t0_sheet(sheet, primary):
            x_position = primary.get("x_position", sheet["strips"][-1].get("x_position", 0.0))
            for secondary in source_strips[1:]:
                sheet["strips"].append({**secondary, "x_position": round(float(x_position), 1)})
            return

    usable_width = T0_WIDTH - 2 * trim_loss
    source_width = _t0_strip_consumed_width(primary)
    sheets.append({
        "remaining": usable_width - source_width,
        "next_x": source_width + SAW_KERF,
        "strips": [
            {**primary, "x_position": 0.0},
            *({**secondary, "x_position": 0.0} for secondary in source_strips[1:]),
        ],
    })


def _finalize_t0_sheets(sheets: list[dict], color: str, inventory: dict, trim_loss: float, t0_id_offset: int,
                        thickness: float = DEFAULT_BOARD_THICKNESS) -> dict:
    t0_board_type = _t0_board_type(inventory)

    t0_sheets = []
    recovered_inventory: list[dict] = []
    # Track how many physical T0 sheets each entry consumes for correct
    # sheet_id assignment (stacked entries consume >1 raw sheet).
    physical_sheet_counter = 0

    for sheet in sheets:
        stack_count = sheet.get("t0_sheet_stack", 1)
        physical_sheet_counter += 1
        sheet_id = f"{t0_board_type}-{color}-{t0_id_offset + physical_sheet_counter:03d}"

        # -- primary layer strips (representative pattern) --
        order_strips = sheet["strips"]
        order_cut_items = sum(0 if strip.get("t0_source_strip_secondary") else 1 for strip in order_strips)

        # ── width-residual recovery (after stacking): rip 608.6/303.8 strips ──
        # One extra rip pass per stacked group; a ×N stack yields N strips/lane.
        # Off by default: the remaining width stays waste. See
        # constants.WIDTH_RESIDUAL_RECOVERY.
        recovery_widths = (
            _choose_recovery_combo(sheet["remaining"], order_cut_items)
            if WIDTH_RESIDUAL_RECOVERY
            else []
        )
        final_remaining = max(0.0, sheet["remaining"] - _recovery_cost(recovery_widths, order_cut_items))
        recovered_strips = []
        for rec_idx, rec_width in enumerate(recovery_widths):
            rec_board_type = FALLBACK_T1_BY_WIDTH.get(rec_width, f"T1-{rec_width}x2438.4")
            recovered_strips.append({
                "width": rec_width,
                "board_type": rec_board_type,
                "type": rec_board_type,
                "label": f"回收{rec_board_type}",
            })
            for layer in range(stack_count):
                recovered_inventory.append({
                    "id": f"REC-{sheet_id}-{rec_idx + 1}-L{layer + 1}",
                    "width": rec_width,
                    "length": BOARD_HEIGHT,
                    "board_type": rec_board_type,
                    "type": rec_board_type,
                    "label": f"回收{rec_board_type}",
                    "color": color,
                    "source": "T0",
                    "origin": "t0_width_residual",
                    "source_sheet_id": sheet_id,
                })

        all_strips_info = [
            {"strip_width": strip["strip_width"], "strip_index": idx}
            for idx, strip in enumerate(order_strips)
        ]
        for idx, strip in enumerate(order_strips):
            strip["t0_sheet_id"] = sheet_id
            strip["t0_sheet_index"] = idx
            strip["t0_strip_position"] = strip["x_position"]
            strip["t0_total_strips_on_sheet"] = len(order_strips)
            strip["t0_all_strips"] = all_strips_info
            strip["t0_remaining_width"] = round(final_remaining, 1)

        # Stamp stacked-layer strips with the same sheet_id so the frontend
        # renders them as part of the same T0 sheet group.
        stacked_layers = sheet.get("t0_stacked_layers", [])
        for layer_strips in stacked_layers:
            for idx, strip in enumerate(layer_strips):
                strip["t0_sheet_id"] = sheet_id
                strip["t0_sheet_index"] = idx
                strip["t0_strip_position"] = strip.get("x_position", 0.0)
                strip["t0_total_strips_on_sheet"] = len(order_strips)
                strip["t0_all_strips"] = all_strips_info
                strip["t0_remaining_width"] = round(final_remaining, 1)

        order_width = sum(_t0_strip_consumed_width(strip) for strip in order_strips)
        total_cut_items = order_cut_items
        kerf_loss = max(0, total_cut_items - 1) * SAW_KERF
        recovered_width = sum(recovery_widths)
        utilization = (order_width + recovered_width) * BOARD_HEIGHT / (T0_WIDTH * BOARD_HEIGHT)

        sheet_entry: dict[str, Any] = {
            "sheet_id": sheet_id,
            "color": color,
            "thickness": thickness,
            "t0_size": f"{T0_WIDTH} × {BOARD_HEIGHT}",
            "strips": [
                {
                    "strip_width": strip["strip_width"],
                    "width": _t0_strip_source_width(strip),
                    "target_width": strip["strip_width"],
                    "strip_label": strip.get("t0_source_strip_label") or t0_board_type,
                    "board_type": t0_board_type,
                    "strip_type": "T0",
                    "height": BOARD_HEIGHT,
                    "parts_count": len(strip["parts"]),
                }
                for strip in order_strips
                if not strip.get("t0_source_strip_secondary")
            ],
            "strip_widths": [
                _t0_strip_source_width(strip)
                for strip in order_strips
                if not strip.get("t0_source_strip_secondary")
            ],
            "strip_count": sum(0 if strip.get("t0_source_strip_secondary") else 1 for strip in order_strips),
            "strips_total_width": round(order_width, 1),
            "kerf_loss": round(kerf_loss, 1),
            "trim_loss": trim_loss,
            "waste_width": round(final_remaining, 1),
            "remaining_width": round(final_remaining, 1),
            "utilization": round(utilization, 4),
            "recovered_strips": recovered_strips,
        }
        if stack_count > 1:
            sheet_entry["t0_sheet_stack"] = stack_count
        # 拉条专用板：全板等宽，纵剖是「一个输入值切 N 道」而不是 N 个输入值。
        if sheet.get("stretcher_board"):
            sheet_entry["stretcher_board"] = True
            sheet_entry["uniform_rip"] = sheet.get("uniform_rip")
        t0_sheets.append(sheet_entry)

    # Collect ALL strips: primary + stacked layers
    all_t0_strips = []
    for sheet in sheets:
        all_t0_strips.extend(sheet["strips"])
        for layer_strips in sheet.get("t0_stacked_layers", []):
            all_t0_strips.extend(layer_strips)

    return {
        "t0_board_type": t0_board_type,
        "t0_sheets": t0_sheets,
        "t0_strips": all_t0_strips,
        "recovered_inventory": recovered_inventory,
        "recovery_candidates": [],
    }


def _pack_t0_sheets(strips: list[dict], color: str, inventory: dict, trim_loss: float, t0_id_offset: int) -> dict:
    sheets = _build_t0_sheet_pack(strips, trim_loss)
    sheets = _merge_stackable_t0_sheets(sheets)
    return _finalize_t0_sheets(sheets, color, inventory, trim_loss, t0_id_offset)


def _build_material_inventory(color: str, thickness: float, inventory_by_material: dict) -> dict:
    """Stock view for one (color, thickness) partition.

    The template supplies the board-type catalog so a material with no stock
    rows still yields a plan at qty=0 plus a shortage report, rather than an
    empty layout.
    """
    actual = inventory_by_material.get((color, thickness), {})
    template = (
        inventory_by_material.get((DEFAULT_BOX_COLOR, DEFAULT_BOARD_THICKNESS))
        or next(iter(inventory_by_material.values()), {})
    )
    material_inventory = {
        board_type: {
            **info,
            "qty": int(actual.get(board_type, {}).get("qty", 0)),
            "color": color,
            "thickness": thickness,
        }
        for board_type, info in template.items()
    }
    for board_type, info in actual.items():
        material_inventory[board_type] = {**info, "color": color, "thickness": thickness}
    return material_inventory


def _strip_cut_signature(strip: dict) -> str:
    """Cross-cut identity: trim mode + the exact length sequence of the cuts.

    Width is deliberately excluded — the saw carriage cuts through the whole
    stack at the same positions, so strips of different widths stack together
    as long as they align at the fence and share the trim mode.
    """
    lengths = "+".join(str(_r1(_cut_length(part))) for part in strip.get("parts", []))
    return f"{int(bool(strip.get('no_trim')))}|{lengths}"


def _bundle_into_stacks(strips: list[dict], pattern_prefix: str = "") -> list[dict]:
    """Group strips into cross-cut series with two physically distinct axes.

    并排 (gang, horizontal): lanes ripped from the SAME sheet group with the
    same cut signature lie side by side and pass the saw together — widths
    may differ (CROSS_WIDTH_STACKING). This is one unit.

    叠 (pile, vertical): units stack on top of each other ONLY when they are
    完全一样 — same signature AND same lane-width structure — because a
    mixed-width pile is stepped and cannot be cut. CROSS_BATCH_STACKING
    merges such identical units across sheet groups (a ×1 sheet's strip
    joins a ×2 group's pair → ×3 layers), capped at MAX_STACK layers.

    Each strip receives `stack_group_id`, `stack_layers` (pile height ≤
    MAX_STACK), `stack_gang` (lanes per layer), `stack_size` (= layers ×
    gang), `stack_layer`, and `stack_mixed_width` (gang mixes widths) in place.
    """
    units: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for idx, strip in enumerate(strips):
        if strip.get("t0_sheet_id"):
            context = str(strip.get("stack_context_key") or strip.get("t0_sheet_id"))
        else:
            context = f"inv-{idx}"  # loose stock strips: one unit each
        if CROSS_WIDTH_STACKING:
            sig = _strip_cut_signature(strip)
        else:
            sig = str(strip.get("pattern_key", ""))
        units[(context, sig)].append(strip)

    def unit_meta(group: list[dict]) -> tuple[int, tuple[float, ...], bool]:
        positions: dict[float, list[dict]] = defaultdict(list)
        for strip in group:
            positions[_r1(strip.get("t0_strip_position", 0) or 0)].append(strip)
        layer_counts = {len(bucket) for bucket in positions.values()}
        layers = max(layer_counts)
        structure = tuple(sorted(_r1(bucket[0]["strip_width"]) for bucket in positions.values()))
        return layers, structure, len(layer_counts) == 1

    # Pool identical units (same signature + same lane-width structure) for
    # vertical merging; irregular units stay alone.
    pools: dict[tuple[str, tuple[float, ...]], list[tuple[str, list[dict], int]]] = defaultdict(list)
    solo: list[tuple[str, list[dict], int, tuple[float, ...]]] = []
    for (context, sig), group in sorted(units.items()):
        group.sort(key=lambda strip: (
            str(strip.get("t0_sheet_id", "")),
            _r1(strip.get("t0_strip_position", 0) or 0),
        ))
        layers, structure, uniform = unit_meta(group)
        if CROSS_BATCH_STACKING and uniform:
            pools[(sig, structure)].append((context, group, layers))
        else:
            solo.append((context, group, layers, structure))

    merged_groups: list[tuple[list[dict], int, tuple[float, ...]]] = []
    for (sig, structure), pool in sorted(pools.items()):
        current: list[dict] = []
        current_layers = 0
        for _, group, layers in pool:
            if current and current_layers + layers > MAX_STACK:
                merged_groups.append((current, current_layers, structure))
                current, current_layers = [], 0
            current.extend(group)
            current_layers += layers
        if current:
            merged_groups.append((current, current_layers, structure))
    for _, group, layers, structure in solo:
        merged_groups.append((group, layers, structure))

    bundled: list[dict] = []
    for stack_idx, (group, layers, structure) in enumerate(merged_groups):
        sample = group[0]
        stack_id = f"S-{pattern_prefix}{sample.get('pattern_key', '')}|{stack_idx:03d}"
        mixed = len(set(structure)) > 1
        gang = len(structure)
        for layer, strip in enumerate(group):
            _stamp_stack_meta(
                strip,
                stack_group_id=stack_id,
                layers=layers,
                gang=gang,
                layer_index=layer,
                pattern_key=str(strip.get("pattern_key", "")),
                member_count=len(group),
            )
            if mixed:
                strip["stack_mixed_width"] = True
            bundled.append(strip)
    return bundled
