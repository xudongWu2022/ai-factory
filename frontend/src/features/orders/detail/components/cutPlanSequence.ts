export interface StackOrderKey {
  width: number;
  stackQty: number;
  originalOrder: number;
  hasWork?: boolean;
}

export function compareT1StackOrder(a: StackOrderKey, b: StackOrderKey): number {
  return b.stackQty - a.stackQty
    || a.width - b.width
    || a.originalOrder - b.originalOrder;
}

export function compareT0RipOrder(a: StackOrderKey, b: StackOrderKey): number {
  const aHasWork = a.hasWork !== false;
  const bHasWork = b.hasWork !== false;
  if (aHasWork !== bHasWork) return aHasWork ? 1 : -1;
  if (!aHasWork) return a.originalOrder - b.originalOrder;
  return a.stackQty - b.stackQty
    || b.width - a.width
    || b.originalOrder - a.originalOrder;
}

export function strongestStackQty(entries: Array<{ stackQty: number }>): number {
  return Math.max(0, ...entries.map((entry) => entry.stackQty));
}
