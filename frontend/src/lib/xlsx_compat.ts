import { strFromU8, strToU8, unzipSync, zipSync } from "fflate";

const INLINE_STRING_TYPE = /(?:^|\s)t\s*=\s*(["'])inlineStr\1(?=\s|$)/;
const EMPTY_INLINE_STRING_BODY = /^(?:<is\b[^>]*\/\s*>|<is\b[^>]*>\s*<\/is\s*>)?$/;

export function normalizeEmptyInlineStringCells(xml: string): string {
  const expandedSelfClosingCells = xml.replace(
    /<c\b([^>]*)\/\s*>/g,
    (cell, attributes: string) => {
      if (!INLINE_STRING_TYPE.test(attributes)) return cell;
      return `<c${attributes}><is><t></t></is></c>`;
    },
  );

  return expandedSelfClosingCells.replace(
    /<c\b([^>]*)>([\s\S]*?)<\/c\s*>/g,
    (cell, attributes: string, body: string) => {
      if (!INLINE_STRING_TYPE.test(attributes) || !EMPTY_INLINE_STRING_BODY.test(body.trim())) {
        return cell;
      }
      return `<c${attributes}><is><t></t></is></c>`;
    },
  );
}

export function normalizeEmptyInlineStringsInXlsx(bytes: Uint8Array): {
  bytes: Uint8Array;
  changed: boolean;
} {
  const archive = unzipSync(bytes);
  let changed = false;

  for (const [path, contents] of Object.entries(archive)) {
    if (!/^xl\/worksheets\/[^/]+\.xml$/i.test(path)) continue;

    const xml = strFromU8(contents);
    const normalizedXml = normalizeEmptyInlineStringCells(xml);
    if (normalizedXml === xml) continue;

    archive[path] = strToU8(normalizedXml);
    changed = true;
  }

  return {
    bytes: changed ? zipSync(archive) : bytes,
    changed,
  };
}

export async function normalizeEmptyInlineStringsForUpload(file: File): Promise<File> {
  const normalized = normalizeEmptyInlineStringsInXlsx(
    new Uint8Array(await file.arrayBuffer()),
  );
  if (!normalized.changed) return file;

  const compatibleBuffer = new ArrayBuffer(normalized.bytes.byteLength);
  new Uint8Array(compatibleBuffer).set(normalized.bytes);

  return new File([compatibleBuffer], file.name, {
    type: file.type,
    lastModified: file.lastModified,
  });
}

export function isUnsupportedEmptyInlineStringError(error: unknown): boolean {
  return (
    error instanceof Error &&
    error.message.includes('Unsupported "inline string" cell value structure')
  );
}
