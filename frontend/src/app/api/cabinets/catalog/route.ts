import { NextResponse } from "next/server";
import { readFile, writeFile } from "node:fs/promises";
import path from "node:path";

import { normalizeCabinetItem } from "@/lib/cabinet_catalog";
import type { CabinetCatalogRecord } from "@/lib/cabinet_catalog";

const catalogPath = path.join(process.cwd(), "src/lib/cabinet_catalog_data.json");

function asRecord(value: unknown): CabinetCatalogRecord | null {
  if (!value || typeof value !== "object") return null;
  const record = value as Partial<CabinetCatalogRecord>;
  if (!record.abcItem || !record.type) return null;
  if (!["base", "wall", "tall", "skip"].includes(record.type)) return null;
  if (typeof record.width !== "number" || typeof record.height !== "number") return null;
  if (record.depth !== null && typeof record.depth !== "number") return null;

  return {
    abcItem: record.abcItem,
    type: record.type,
    width: record.width,
    height: record.height,
    depth: record.depth ?? null,
    listPrice: record.listPrice ?? null,
    doorQty: record.doorQty ?? null,
    hingeQty: record.hingeQty ?? null,
    adjustableShelfQty: record.adjustableShelfQty ?? null,
    fixedShelfQty: record.fixedShelfQty ?? null,
    drawerQty: record.drawerQty ?? null,
    doorPlankArea: record.doorPlankArea ?? null,
    leftPanelArea: record.leftPanelArea ?? null,
    rightPanelArea: record.rightPanelArea ?? null,
    topPanelArea: record.topPanelArea ?? null,
    basePanelArea: record.basePanelArea ?? null,
    backboardArea: record.backboardArea ?? null,
    laminateArea: record.laminateArea ?? null,
    boxFaceArea: record.boxFaceArea ?? null,
    doorEdgeBandingLength: record.doorEdgeBandingLength ?? null,
    cabinetEdgeBandingLength: record.cabinetEdgeBandingLength ?? null,
    straightBlindHinge: record.straightBlindHinge ?? null,
    lazySusan155Hinge: record.lazySusan155Hinge ?? null,
    lazySusanPieCut: record.lazySusanPieCut ?? null,
    pentagonHinge: record.pentagonHinge ?? null,
  };
}

export async function POST(request: Request) {
  try {
    const body = await request.json() as { records?: unknown[] };
    const records = Array.isArray(body.records)
      ? body.records.map(asRecord).filter((record): record is CabinetCatalogRecord => Boolean(record))
      : [];

    if (records.length === 0) {
      return NextResponse.json({ error: "No valid cabinet records provided" }, { status: 400 });
    }

    const raw = await readFile(catalogPath, "utf8");
    const catalog = JSON.parse(raw) as CabinetCatalogRecord[];
    const existing = new Set(catalog.map((record) => normalizeCabinetItem(record.abcItem)));
    const added: CabinetCatalogRecord[] = [];
    const skipped: string[] = [];

    for (const record of records) {
      const key = normalizeCabinetItem(record.abcItem);
      if (!key || existing.has(key)) {
        skipped.push(record.abcItem);
        continue;
      }
      catalog.push(record);
      existing.add(key);
      added.push(record);
    }

    if (added.length > 0) {
      await writeFile(catalogPath, JSON.stringify(catalog), "utf8");
    }

    return NextResponse.json({ added, skipped });
  } catch (error) {
    return NextResponse.json(
      { error: error instanceof Error ? error.message : "Unable to update cabinet catalog" },
      { status: 500 }
    );
  }
}
