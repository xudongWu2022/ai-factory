import type { SizeColor } from "./types";

/* Simple bright color palette for 5 distinct sizes */
export const SIZE_COLORS: SizeColor[] = [
  { bg: "#bfdbfe", border: "#3b82f6", text: "#1d4ed8", light: "#ffffff" },
  { bg: "#e9d5ff", border: "#a855f7", text: "#6b21a8", light: "#ffffff" },
  { bg: "#a5f3fc", border: "#06b6d4", text: "#0891b2", light: "#ffffff" },
  { bg: "#fed7aa", border: "#f97316", text: "#c2410c", light: "#ffffff" },
  { bg: "#fbcfe8", border: "#ec4899", text: "#be185d", light: "#ffffff" },
];

/* Waste hatching.
   Every waste area in the app draws from these two definitions (screen / print),
   so a printed cut plan shows one hatch instead of a mix of spacings.
   Waste blocks themselves stay transparent and let the board or sheet background
   show through: a gradient painted per block restarts its own phase, which makes
   the hatch jog at every block edge. */
export const WASTE_BG = "#fafbfc";
export const WASTE_PATTERN = "repeating-linear-gradient(45deg, #fafbfc, #fafbfc 9px, #cbd5e1 9px, #cbd5e1 10px)";
export const WASTE_PATTERN_PRINT = "repeating-linear-gradient(45deg, #ffffff, #ffffff 9px, #9ca3af 9px, #9ca3af 10px)";

/* Colors for T0 strips within a single T0 sheet */
export const T0_STRIP_COLORS = [
  { bg: "#bfdbfe", border: "#3b82f6", text: "#1d4ed8" },   // blue
  { bg: "#f9a8d4", border: "#ec4899", text: "#9d174d" },   // pink
  { bg: "#fdba74", border: "#f97316", text: "#9a3412" },   // orange
  { bg: "#c4b5fd", border: "#8b5cf6", text: "#5b21b6" },   // violet
  { bg: "#fad2a4", border: "#f47820", text: "#c2410c" },   // orange (matches T1 BoardTile)
];
