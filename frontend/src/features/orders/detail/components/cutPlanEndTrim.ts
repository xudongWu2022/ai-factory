export interface EndTrimDemand {
  sourceWidth: number;
  targetLength: number;
  pieces: number;
  components?: string[];
}

export interface ChainedEndTrimTake {
  key: string;
  sourceWidth: number;
  targetLength: number;
  stackQty: number;
  passIndex: number;
  passCount: number;
  components: string[];
}

function numericKey(value: number): string {
  return Number.isFinite(value) ? value.toFixed(3) : "0.000";
}

/**
 * Turn the short strips produced by a Full Sheet Stack width cut into the
 * immediate follow-up takes used for their final end trim.
 *
 * Equal strips going to the same final length can be stacked together. The
 * saw's physical pile limit still applies, so larger groups become passes of
 * at most `maxStack` strips.
 */
export function buildChainedEndTrimTakes(
  demands: EndTrimDemand[],
  maxStack = 4,
): ChainedEndTrimTake[] {
  const stackLimit = Math.max(1, Math.floor(maxStack));
  const grouped = new Map<string, {
    sourceWidth: number;
    targetLength: number;
    pieces: number;
    components: Set<string>;
  }>();

  for (const demand of demands) {
    if (
      !Number.isFinite(demand.sourceWidth)
      || !Number.isFinite(demand.targetLength)
      || demand.sourceWidth <= 0
      || demand.targetLength <= 0
    ) {
      continue;
    }
    const pieces = Math.max(0, Math.floor(demand.pieces || 0));
    if (pieces === 0) continue;

    const key = `${numericKey(demand.sourceWidth)}|${numericKey(demand.targetLength)}`;
    const current = grouped.get(key);
    if (current) {
      current.pieces += pieces;
      for (const component of demand.components || []) current.components.add(component);
      continue;
    }
    grouped.set(key, {
      sourceWidth: demand.sourceWidth,
      targetLength: demand.targetLength,
      pieces,
      components: new Set(demand.components || []),
    });
  }

  return Array.from(grouped.entries()).flatMap(([groupKey, group]) => {
    const passCount = Math.ceil(group.pieces / stackLimit);
    const takes: ChainedEndTrimTake[] = [];
    let remaining = group.pieces;
    let passIndex = 0;
    while (remaining > 0) {
      const stackQty = Math.min(stackLimit, remaining);
      takes.push({
        key: `${groupKey}|${passIndex}`,
        sourceWidth: group.sourceWidth,
        targetLength: group.targetLength,
        stackQty,
        passIndex,
        passCount,
        components: Array.from(group.components),
      });
      remaining -= stackQty;
      passIndex += 1;
    }
    return takes;
  });
}
