import fs from "node:fs/promises";
import path from "node:path";
import { FileBlob, SpreadsheetFile } from "@oai/artifact-tool";

const sourceWorkbook = "/Users/abcabinet/Desktop/standard_cabinet_order_template (3).xlsx";
const sourceMarkdown = "/Users/abcabinet/Desktop/图 1.md";
const outputDir = "/Users/abcabinet/Desktop/ai-factory/outputs/fill_single_board_cutting";
const outputWorkbook = path.join(outputDir, "standard_cabinet_order_template_图1_单独板子裁切.xlsx");

function parseFigureTable(markdown, figureTitle) {
  const sectionStart = markdown.indexOf(`**${figureTitle}**`);
  if (sectionStart < 0) {
    throw new Error(`Could not find section ${figureTitle}`);
  }

  const rest = markdown.slice(sectionStart);
  const nextSection = rest.slice(figureTitle.length + 4).search(/\n\s*\*\*图\s*\d+\*\*/);
  const section =
    nextSection >= 0 ? rest.slice(0, figureTitle.length + 4 + nextSection) : rest;

  const rows = [];
  for (const rawLine of section.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line.startsWith("|") || /^\|\s*-/.test(line)) continue;
    const cells = line
      .split("|")
      .slice(1, -1)
      .map((cell) => cell.trim());
    if (cells.length !== 3 || cells[0].toUpperCase() === "HIGH") continue;

    const [highText, wideText, qtyText] = cells;
    rows.push([Number(highText), Number(wideText), Number(qtyText)]);
  }

  if (!rows.length || rows.some((row) => row.some((value) => Number.isNaN(value)))) {
    throw new Error(`Failed to parse numeric rows for ${figureTitle}`);
  }

  return rows;
}

await fs.mkdir(outputDir, { recursive: true });

const markdown = await fs.readFile(sourceMarkdown, "utf8");
const figureRows = parseFigureTable(markdown, "图 1");

const input = await FileBlob.load(sourceWorkbook);
const workbook = await SpreadsheetFile.importXlsx(input);

const sheetName = "单独板子裁切";
const beforePreview = await workbook.render({
  sheetName,
  autoCrop: "all",
  scale: 2,
  format: "png",
});
await fs.writeFile(
  path.join(outputDir, "before_单独板子裁切.png"),
  new Uint8Array(await beforePreview.arrayBuffer()),
);

const sheet = workbook.worksheets.getItem(sheetName);

sheet.getRange("A2:C200").clear({ applyTo: "contents" });
sheet.getRange(`A2:C${figureRows.length + 1}`).values = figureRows;
sheet.getRange(`A2:B${figureRows.length + 1}`).format.numberFormat = "0.0";
sheet.getRange(`C2:C${figureRows.length + 1}`).format.numberFormat = "0";
sheet.getRange("A:C").format.autofitColumns();

const tableCheck = await workbook.inspect({
  kind: "table",
  sheetId: sheetName,
  range: `A1:C${figureRows.length + 1}`,
  include: "values,formulas",
  tableMaxRows: 20,
  tableMaxCols: 3,
  maxChars: 4000,
});
console.log("TABLE_CHECK");
console.log(tableCheck.ndjson);

const errors = await workbook.inspect({
  kind: "match",
  searchTerm: "#REF!|#DIV/0!|#VALUE!|#NAME\\?|#N/A",
  options: { useRegex: true, maxResults: 300 },
  summary: "final formula error scan",
  maxChars: 4000,
});
console.log("ERROR_CHECK");
console.log(errors.ndjson);

for (const name of ["Order Input", "Pre-Cut Parts", sheetName]) {
  const preview = await workbook.render({
    sheetName: name,
    autoCrop: "all",
    scale: 2,
    format: "png",
  });
  await fs.writeFile(
    path.join(outputDir, `preview_${name}.png`),
    new Uint8Array(await preview.arrayBuffer()),
  );
}

const output = await SpreadsheetFile.exportXlsx(workbook);
await output.save(outputWorkbook);

console.log(JSON.stringify({ outputWorkbook, rowCount: figureRows.length }));
