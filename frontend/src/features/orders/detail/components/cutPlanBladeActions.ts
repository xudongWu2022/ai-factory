export interface BladeActionRow {
  pieces: number;
  isLeftover?: boolean;
}

export interface BladeActionStep {
  rows: readonly BladeActionRow[];
}

export interface BladeActionGroup {
  entries: ReadonlyArray<{
    rows: readonly BladeActionRow[];
    /** Follow-up end trims of the short strips this take just produced.
     *  Each one is its own stacked pass on the saw, so it costs its own cuts. */
    chainedTakes?: ReadonlyArray<{ rows: readonly BladeActionRow[] }>;
  }>;
}

export function countBladeActionsInRows(rows: readonly BladeActionRow[]): number {
  return rows.reduce((total, row) => {
    if (row.isLeftover) return total;
    const pieces = Number(row.pieces);
    return total + (Number.isFinite(pieces) && pieces > 0 ? Math.trunc(pieces) : 0);
  }, 0);
}

export function countBladeActionsInSteps(steps: readonly BladeActionStep[]): number {
  return steps.reduce((total, step) => total + countBladeActionsInRows(step.rows), 0);
}

export function countBladeActionsInGroups(groups: readonly BladeActionGroup[]): number {
  return groups.reduce(
    (total, group) => total + group.entries.reduce(
      (groupTotal, entry) => groupTotal
        + countBladeActionsInRows(entry.rows)
        + countBladeActionsInSteps(entry.chainedTakes || []),
      0,
    ),
    0,
  );
}

export function countSharedRipBladeActions(
  groups: ReadonlyArray<{ shared_rip_widths?: readonly number[] }>,
): number {
  return groups.reduce((total, group) => total + (group.shared_rip_widths?.length || 0), 0);
}
