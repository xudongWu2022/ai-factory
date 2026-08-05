import assert from "node:assert/strict";
import test from "node:test";

import { strFromU8, strToU8, unzipSync, zipSync } from "fflate";

import {
  normalizeEmptyInlineStringCells,
  normalizeEmptyInlineStringsInXlsx,
} from "./xlsx_compat.ts";

test("normalizes empty inline strings while preserving populated cells", () => {
  const xml = [
    '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
    "<sheetData><row r=\"2\">",
    '<c r="A2" t="inlineStr"></c>',
    '<c r="B2" s="3" t="inlineStr"/>',
    '<c r="C2" t="inlineStr"><is></is></c>',
    '<c r="D2" t="inlineStr"><is><t>keep me</t></is></c>',
    '<c r="E2" t="n"><v>42</v></c>',
    "</row></sheetData></worksheet>",
  ].join("");

  const normalized = normalizeEmptyInlineStringCells(xml);

  assert.match(normalized, /<c r="A2" t="inlineStr"><is><t><\/t><\/is><\/c>/);
  assert.match(normalized, /<c r="B2" s="3" t="inlineStr"><is><t><\/t><\/is><\/c>/);
  assert.match(normalized, /<c r="C2" t="inlineStr"><is><t><\/t><\/is><\/c>/);
  assert.match(normalized, /<c r="D2" t="inlineStr"><is><t>keep me<\/t><\/is><\/c>/);
  assert.match(normalized, /<c r="E2" t="n"><v>42<\/v><\/c>/);
});

test("only rewrites worksheet XML entries inside an XLSX archive", () => {
  const brokenSheet = '<worksheet><sheetData><c r="E2" t="inlineStr"></c></sheetData></worksheet>';
  const unrelatedXml = '<root><c r="E2" t="inlineStr"></c></root>';
  const archive = zipSync({
    "xl/worksheets/sheet1.xml": strToU8(brokenSheet),
    "xl/styles.xml": strToU8(unrelatedXml),
  });

  const normalized = normalizeEmptyInlineStringsInXlsx(archive);
  const entries = unzipSync(normalized.bytes);

  assert.equal(normalized.changed, true);
  assert.match(strFromU8(entries["xl/worksheets/sheet1.xml"]), /<is><t><\/t><\/is>/);
  assert.equal(strFromU8(entries["xl/styles.xml"]), unrelatedXml);
});

test("returns the original bytes when no compatibility fix is needed", () => {
  const archive = zipSync({
    "xl/worksheets/sheet1.xml": strToU8(
      '<worksheet><sheetData><c r="A1" t="inlineStr"><is><t>OK</t></is></c></sheetData></worksheet>',
    ),
  });

  const normalized = normalizeEmptyInlineStringsInXlsx(archive);

  assert.equal(normalized.changed, false);
  assert.equal(normalized.bytes, archive);
});
