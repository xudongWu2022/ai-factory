import rawCatalog from "@/lib/cabinet_catalog_data.json";

export type CabinetCatalogType = "base" | "wall" | "tall" | "skip";
export type CabinetCutPolicy = "allow" | "skip";

export interface CabinetCatalogRecord {
  abcItem: string;
  type: CabinetCatalogType;
  width: number;
  height: number;
  depth: number | null;
  listPrice: number | null;
  doorQty: number | null;
  hingeQty: number | null;
  adjustableShelfQty: number | null;
  fixedShelfQty: number | null;
  drawerQty: number | null;
  doorPlankArea: number | null;
  leftPanelArea: number | null;
  rightPanelArea: number | null;
  topPanelArea: number | null;
  basePanelArea: number | null;
  backboardArea: number | null;
  laminateArea: number | null;
  boxFaceArea: number | null;
  doorEdgeBandingLength: number | null;
  cabinetEdgeBandingLength: number | null;
  straightBlindHinge: number | null;
  lazySusan155Hinge: number | null;
  lazySusanPieCut: number | null;
  pentagonHinge: number | null;
}

export type DimensionSource = "database" | "inferred";

export interface CabinetDimensionResult {
  resolved: true;
  source: DimensionSource;
  abcItem: string;
  normalizedItem: string;
  type?: CabinetCatalogType;
  cabShape?: string;
  cutPolicy?: CabinetCutPolicy;
  skipReason?: string | null;
  width: number;
  height: number;
  depth: number | null;
  matchedPrefix?: string;
  matchedClassificationPrefix?: string;
  ignoredSuffix?: string | null;
  record?: CabinetCatalogRecord;
}

export interface CabinetDimensionError {
  resolved: false;
  abcItem: string;
  normalizedItem: string;
  error: string;
}

export type CabinetDimensionResolution = CabinetDimensionResult | CabinetDimensionError;

type RuleMode =
  | "widthOnly"
  | "widthHeight"
  | "cornerSink"
  | "tallPantry"
  | "ipPanel"
  | "rollOutTray"
  | "floatingShelf"
  | "toeKick";

interface CabinetRule {
  prefix: string;
  mode: RuleMode;
  type: CabinetCatalogType;
  defaultHeight?: number;
  defaultDepth?: number | null;
}

interface CabinetClassificationRule {
  prefix: string;
  type: CabinetCatalogType;
  cabShape: string;
  cutPolicy: CabinetCutPolicy;
  skipReason?: string | null;
  sortOrder: number;
}

export const cabinetCatalog = rawCatalog as CabinetCatalogRecord[];

export interface CabinetExplicitDimensions {
  width?: number | null;
  height?: number | null;
  depth?: number | null;
}

export function normalizeCabinetItem(item: string) {
  return item.trim().replace(/\s+/g, " ").toUpperCase();
}

const databaseIndex = new Map(
  cabinetCatalog.map((record) => [normalizeCabinetItem(record.abcItem), record])
);

const nonDimensionSuffixes = ["FF", "DW", "L", "R", "T"] as const;

function makeRules(prefixes: string[], rule: Omit<CabinetRule, "prefix">): CabinetRule[] {
  return prefixes.map((prefix) => ({ prefix, ...rule }));
}

function makeRule(rule: CabinetRule): CabinetRule {
  return rule;
}

const ruleDefinitions: CabinetRule[] = [
  ...makeRules(["TCDRB", "TCFDB", "FDRSB", "1DRSB", "1DRB", "2DRB", "3DRB", "2CDB", "1CDB", "FDB", "SPB", "4DB", "MB", "OSB", "BCB", "LSCB"], {
    mode: "widthOnly" as const,
    type: "base",
    defaultHeight: 34.5,
    defaultDepth: 24,
  }),
  makeRule({ prefix: "ESB", mode: "widthOnly", type: "base", defaultHeight: 34.5, defaultDepth: 12 }),
  makeRule({ prefix: "CSB", mode: "cornerSink", type: "base", defaultHeight: 34.5 }),
  ...makeRules(["WBC", "WAC", "WOS", "WES", "WSL", "WBF", "WM", "W"], {
    mode: "widthHeight" as const,
    type: "wall",
    defaultDepth: 12,
  }),
  makeRule({ prefix: "WDC", mode: "widthHeight", type: "wall", defaultDepth: 24 }),
  makeRule({ prefix: "RFW", mode: "widthHeight", type: "wall", defaultDepth: 24 }),
  makeRule({ prefix: "SO", mode: "widthHeight", type: "tall", defaultDepth: 24 }),
  makeRule({ prefix: "DO", mode: "widthHeight", type: "tall", defaultDepth: 24 }),
  makeRule({ prefix: "TP", mode: "tallPantry", type: "tall" }),
  ...makeRules(["VFB", "VSB", "V2D", "V3D", "V4D", "V"], {
    mode: "widthOnly" as const,
    type: "base",
    defaultHeight: 34.5,
    defaultDepth: 21,
  }),
  ...makeRules(["VF2D", "VF"], {
    mode: "widthOnly" as const,
    type: "base",
    defaultHeight: 24,
    defaultDepth: 21,
  }),
  makeRule({ prefix: "VKD", mode: "widthOnly", type: "base", defaultHeight: 6, defaultDepth: 21 }),
  makeRule({ prefix: "DWP", mode: "widthHeight", type: "wall", defaultDepth: 12 }),
  makeRule({ prefix: "RFP", mode: "widthHeight", type: "tall", defaultDepth: 24 }),
  makeRule({ prefix: "BF", mode: "widthHeight", type: "base", defaultDepth: 24 }),
  makeRule({ prefix: "BP", mode: "widthHeight", type: "base", defaultDepth: 24 }),
  makeRule({ prefix: "TF", mode: "widthHeight", type: "tall", defaultDepth: 24 }),
  makeRule({ prefix: "WF", mode: "widthHeight", type: "wall", defaultDepth: 12 }),
  makeRule({ prefix: "WP", mode: "widthHeight", type: "wall", defaultDepth: 12 }),
  makeRule({ prefix: "VP", mode: "widthHeight", type: "base", defaultDepth: 21 }),
  makeRule({ prefix: "IP", mode: "ipPanel", type: "wall", defaultDepth: null }),
  makeRule({ prefix: "RT", mode: "rollOutTray", type: "base", defaultDepth: 21 }),
  makeRule({ prefix: "FLOATING-SHELF", mode: "floatingShelf", type: "wall", defaultHeight: 2.25 }),
  makeRule({ prefix: "TK", mode: "toeKick", type: "base", defaultDepth: null }),
].sort((a, b) => b.prefix.length - a.prefix.length);

const classificationRules = ([
  { prefix: "WAC", type: "wall", cabShape: "special_diagonal_corner", cutPolicy: "skip", skipReason: "Wall diagonal/corner cabinet has irregular top, bottom, and adjustable shelf panels", sortOrder: 10 },
  { prefix: "WBC", type: "wall", cabShape: "standard", cutPolicy: "allow", sortOrder: 20 },
  { prefix: "WDC", type: "wall", cabShape: "special_diagonal_corner", cutPolicy: "skip", skipReason: "Wall diagonal/corner cabinet has irregular top, bottom, and adjustable shelf panels", sortOrder: 30 },
  { prefix: "WES", type: "wall", cabShape: "special_end_shelf", cutPolicy: "skip", skipReason: "Wall end shelf requires case-by-case BOM", sortOrder: 40 },
  { prefix: "WOS", type: "wall", cabShape: "standard", cutPolicy: "allow", sortOrder: 50 },
  { prefix: "WM", type: "wall", cabShape: "standard", cutPolicy: "allow", sortOrder: 60 },
  { prefix: "RFW", type: "wall", cabShape: "standard", cutPolicy: "allow", sortOrder: 100 },
  { prefix: "WSL", type: "wall", cabShape: "standard", cutPolicy: "allow", sortOrder: 110 },
  { prefix: "WBF", type: "wall", cabShape: "standard", cutPolicy: "allow", sortOrder: 120 },
  { prefix: "W", type: "wall", cabShape: "standard", cutPolicy: "allow", sortOrder: 1000 },
  { prefix: "CSB", type: "base", cabShape: "special_corner_sink", cutPolicy: "skip", skipReason: "Corner sink base is not supported yet", sortOrder: 200 },
  { prefix: "BCB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 210 },
  { prefix: "LSCB", type: "base", cabShape: "special_lazy_susan", cutPolicy: "skip", skipReason: "Lazy Susan corner base needs custom top, bottom, and shelf panels", sortOrder: 220 },
  { prefix: "ESB", type: "base", cabShape: "special_end_shelf", cutPolicy: "skip", skipReason: "Base end shelf requires case-by-case BOM", sortOrder: 230 },
  { prefix: "OSB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 240 },
  { prefix: "MB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 250 },
  { prefix: "TCDRB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 300 },
  { prefix: "TCFDB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 310 },
  { prefix: "FDRSB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 320 },
  { prefix: "1DRSB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 330 },
  { prefix: "1DRB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 340 },
  { prefix: "2DRB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 350 },
  { prefix: "3DRB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 360 },
  { prefix: "4DB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 370 },
  { prefix: "2CDB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 380 },
  { prefix: "1CDB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 390 },
  { prefix: "FDB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 400 },
  { prefix: "SPB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 410 },
  { prefix: "VFB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 420 },
  { prefix: "VSB", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 430 },
  { prefix: "VF2D", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 440 },
  { prefix: "V2D", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 450 },
  { prefix: "V3D", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 460 },
  { prefix: "V4D", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 470 },
  { prefix: "VKD", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 480 },
  { prefix: "VF", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 490 },
  { prefix: "V", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 500 },
  { prefix: "B", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 1000 },
  { prefix: "SO", type: "tall", cabShape: "standard", cutPolicy: "allow", sortOrder: 600 },
  { prefix: "DO", type: "tall", cabShape: "standard", cutPolicy: "allow", sortOrder: 610 },
  { prefix: "TP", type: "tall", cabShape: "standard", cutPolicy: "allow", sortOrder: 620 },
  { prefix: "FLOATING-SHELF", type: "wall", cabShape: "standard", cutPolicy: "allow", sortOrder: 700 },
  { prefix: "DWP", type: "wall", cabShape: "standard", cutPolicy: "allow", sortOrder: 710 },
  { prefix: "RFP", type: "tall", cabShape: "standard", cutPolicy: "allow", sortOrder: 720 },
  { prefix: "BF", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 730 },
  { prefix: "BP", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 740 },
  { prefix: "TF", type: "tall", cabShape: "standard", cutPolicy: "allow", sortOrder: 750 },
  { prefix: "WF", type: "wall", cabShape: "standard", cutPolicy: "allow", sortOrder: 760 },
  { prefix: "WP", type: "wall", cabShape: "standard", cutPolicy: "allow", sortOrder: 770 },
  { prefix: "VP", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 780 },
  { prefix: "IP", type: "wall", cabShape: "standard", cutPolicy: "allow", sortOrder: 790 },
  { prefix: "RT", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 800 },
  { prefix: "TK", type: "base", cabShape: "standard", cutPolicy: "allow", sortOrder: 810 },
] as CabinetClassificationRule[]).sort((a, b) => b.prefix.length - a.prefix.length || a.sortOrder - b.sortOrder);

function resolveClassification(normalizedItem: string) {
  return classificationRules.find((candidate) => normalizedItem.startsWith(candidate.prefix));
}

function stripKnownSuffix(body: string) {
  for (const suffix of nonDimensionSuffixes) {
    if (body.endsWith(suffix)) {
      return {
        numericText: body.slice(0, -suffix.length),
        suffix,
      };
    }
  }

  return {
    numericText: body,
    suffix: null,
  };
}

function parseDigits(text: string, context: string) {
  if (!/^\d+$/.test(text)) {
    throw new Error(`${context} contains non-numeric dimension text`);
  }

  return text;
}

function parseWidthHeightAfterTwoDigits(text: string, context: string) {
  const digits = parseDigits(text, context);
  if (digits.length < 4) {
    throw new Error(`${context} needs at least 4 dimension digits`);
  }

  return {
    width: Number(digits.slice(0, 2)),
    height: Number(digits.slice(2)),
  };
}

function parseOptionalExplicitDimensions(
  text: string,
  context: string,
  defaults: { height?: number; depth?: number | null } = {}
) {
  const digits = parseDigits(text, context);

  if (digits.length <= 2) {
    return {
      width: Number(digits),
      height: defaults.height,
      depth: defaults.depth ?? null,
    };
  }

  if (digits.length === 4) {
    return {
      width: Number(digits.slice(0, 2)),
      height: Number(digits.slice(2, 4)),
      depth: defaults.depth ?? null,
    };
  }

  if (digits.length === 6) {
    return {
      width: Number(digits.slice(0, 2)),
      height: Number(digits.slice(2, 4)),
      depth: Number(digits.slice(4, 6)),
    };
  }

  throw new Error(`${context} dimension digits must be 2, 4, or 6 digits`);
}

function inferCabinetDimensions(normalizedItem: string): CabinetDimensionResult {
  const rule = ruleDefinitions.find((candidate) => normalizedItem.startsWith(candidate.prefix));

  if (!rule) {
    throw new Error("Unknown item prefix");
  }

  const body = normalizedItem.slice(rule.prefix.length);
  const { numericText, suffix } = stripKnownSuffix(body);

  let width: number;
  let height: number;
  let depth: number | null = rule.defaultDepth ?? null;

  switch (rule.mode) {
    case "widthOnly": {
      const parsed = parseOptionalExplicitDimensions(numericText, normalizedItem, {
        height: rule.defaultHeight,
        depth: rule.defaultDepth,
      });
      width = parsed.width;
      height = parsed.height ?? 0;
      depth = parsed.depth;
      break;
    }
    case "widthHeight": {
      const parsed =
        numericText.length === 6
          ? parseOptionalExplicitDimensions(numericText, normalizedItem, { depth: rule.defaultDepth })
          : parseWidthHeightAfterTwoDigits(numericText, normalizedItem);
      width = parsed.width;
      height = parsed.height ?? 0;
      if ("depth" in parsed) {
        depth = parsed.depth;
      }
      break;
    }
    case "cornerSink": {
      const parsed = parseOptionalExplicitDimensions(numericText, normalizedItem, {
        height: rule.defaultHeight ?? 34.5,
      });
      width = parsed.width;
      height = parsed.height ?? 34.5;
      depth = parsed.depth ?? width;
      break;
    }
    case "tallPantry": {
      const parsed =
        numericText.length === 6
          ? parseOptionalExplicitDimensions(numericText, normalizedItem)
          : parseWidthHeightAfterTwoDigits(numericText, normalizedItem);
      width = parsed.width;
      height = parsed.height ?? 0;
      depth = "depth" in parsed && parsed.depth !== null ? parsed.depth : suffix ? 24 : null;
      break;
    }
    case "ipPanel": {
      const digits = parseDigits(numericText, normalizedItem);
      if (digits.length < 4) {
        throw new Error(`${normalizedItem} needs at least 4 dimension digits`);
      }
      width = Number(digits.slice(0, -2));
      height = Number(digits.slice(-2));
      break;
    }
    case "rollOutTray": {
      const parsed = parseWidthHeightAfterTwoDigits(numericText, normalizedItem);
      width = Number((parsed.width - 3.875).toFixed(3));
      height = parsed.height;
      break;
    }
    case "floatingShelf": {
      const digits = parseDigits(numericText, normalizedItem);
      if (digits.length < 4) {
        throw new Error(`${normalizedItem} needs at least 4 dimension digits`);
      }
      width = Number(digits.slice(0, -2));
      height = rule.defaultHeight ?? 2.25;
      depth = Number(digits.slice(-2));
      break;
    }
    case "toeKick": {
      if (normalizedItem !== "TK9") {
        throw new Error("Unknown toe kick size");
      }
      width = 4.5;
      height = 96;
      break;
    }
  }

  if (!height) {
    throw new Error("Unable to infer height");
  }

  return {
    resolved: true,
    source: "inferred",
    abcItem: normalizedItem,
    normalizedItem,
    type: rule.type,
    width,
    height,
    depth,
    matchedPrefix: rule.prefix,
    ignoredSuffix: suffix,
  };
}

function positiveDimension(value: number | null | undefined) {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? value : null;
}

function defaultDepthForType(type: CabinetCatalogType | undefined) {
  if (type === "wall") return 12;
  if (type === "base" || type === "tall") return 24;
  return null;
}

export function resolveCabinetDimensions(
  item: string,
  explicitDimensions: CabinetExplicitDimensions = {}
): CabinetDimensionResolution {
  const normalizedItem = normalizeCabinetItem(item);

  if (!normalizedItem) {
    return {
      resolved: false,
      abcItem: item,
      normalizedItem,
      error: "ABC item is required",
    };
  }

  const record = databaseIndex.get(normalizedItem);
  const classification = resolveClassification(normalizedItem);
  if (record) {
    return {
      resolved: true,
      source: "database",
      abcItem: record.abcItem,
      normalizedItem,
      type: classification?.type ?? record.type,
      cabShape: classification?.cabShape ?? "standard",
      cutPolicy: classification?.cutPolicy ?? (record.type === "skip" ? "skip" : "allow"),
      skipReason: classification?.skipReason ?? null,
      width: record.width,
      height: record.height,
      depth: record.depth,
      matchedClassificationPrefix: classification?.prefix,
      record,
    };
  }

  const explicitWidth = positiveDimension(explicitDimensions.width);
  const explicitHeight = positiveDimension(explicitDimensions.height);
  if (classification && explicitWidth !== null && explicitHeight !== null) {
    const explicitDepth = positiveDimension(explicitDimensions.depth);
    return {
      resolved: true,
      source: "inferred",
      abcItem: normalizedItem,
      normalizedItem,
      type: classification.type,
      cabShape: classification.cabShape,
      cutPolicy: classification.cutPolicy,
      skipReason: classification.skipReason ?? null,
      width: explicitWidth,
      height: explicitHeight,
      depth: explicitDepth ?? defaultDepthForType(classification.type),
      matchedClassificationPrefix: classification.prefix,
    };
  }

  try {
    const inferred = inferCabinetDimensions(normalizedItem);
    return {
      ...inferred,
      type: classification?.type ?? inferred.type,
      cabShape: classification?.cabShape ?? "standard",
      cutPolicy: classification?.cutPolicy ?? (inferred.type === "skip" ? "skip" : "allow"),
      skipReason: classification?.skipReason ?? null,
      matchedClassificationPrefix: classification?.prefix,
    };
  } catch (error) {
    return {
      resolved: false,
      abcItem: item,
      normalizedItem,
      error: error instanceof Error ? error.message : "Unable to resolve item",
    };
  }
}
