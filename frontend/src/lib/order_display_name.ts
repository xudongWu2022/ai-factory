export function orderDisplayName(filename: string | null | undefined, fallback: string): string {
  const baseName = (filename || "").replace(/\.(xlsx|xls|csv)$/i, "").trim();
  if (!baseName) return fallback;

  const standardCabinetMatch = baseName.match(/^standard_cabinets_(.+)_\d{8}-\d{4}$/);
  if (standardCabinetMatch?.[1]) return standardCabinetMatch[1];

  return baseName;
}
