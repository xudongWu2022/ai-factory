export type PrintPageBreakStyle = {
  breakBefore: "page";
  pageBreakBefore: "always";
};

export function sharedRipGroupPrintStyle(groupIndex: number): PrintPageBreakStyle | undefined {
  if (groupIndex === 0) return undefined;
  return {
    breakBefore: "page",
    pageBreakBefore: "always",
  };
}
