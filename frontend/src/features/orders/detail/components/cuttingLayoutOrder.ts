export interface CutPlanT1OrderGroup {
  entries: Array<{ boardIds: string[] }>;
}

export interface CuttingLayoutOrder {
  t0SheetIds: string[];
  t0BoardIds: string[];
  t1BoardIds: string[];
}

export function flattenCutPlanT1BoardOrder(groups: CutPlanT1OrderGroup[]): string[] {
  return groups.flatMap((group) => group.entries.flatMap((entry) => entry.boardIds));
}

export function sortByCutPlanOrder<T>(
  items: T[],
  canonicalIds: string[],
  getIds: (item: T) => string[],
  forceLast: (item: T) => boolean = () => false,
): T[] {
  const rank = new Map(canonicalIds.map((id, index) => [id, index]));
  return items
    .map((item, originalOrder) => {
      const ranks = getIds(item)
        .map((id) => rank.get(id))
        .filter((value): value is number => value !== undefined);
      return {
        item,
        originalOrder,
        forceLast: forceLast(item),
        rank: ranks.length > 0 ? Math.min(...ranks) : Number.POSITIVE_INFINITY,
      };
    })
    .sort((a, b) => Number(a.forceLast) - Number(b.forceLast)
      || a.rank - b.rank
      || a.originalOrder - b.originalOrder)
    .map(({ item }) => item);
}
