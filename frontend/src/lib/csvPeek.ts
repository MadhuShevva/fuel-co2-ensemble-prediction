// Reads just the header and the first rows of a CSV in the browser, so the mapping screen can show what is in each column.
// Nothing here is sent anywhere by itself: the caller decides what goes to the server (the header and at most 50 rows, to propose a mapping).

export interface Peek { columns: string[]; rows: string[][]; delimiter: string }
export const PEEK_ROWS = 50;
const PEEK_BYTES = 256 * 1024;
const MAX_CELL = 200;

function decode(buf: ArrayBuffer, cut: boolean): string {
  const bytes = new Uint8Array(buf);
  const strict = new TextDecoder("utf-8", { fatal: true });
  // Strict UTF-8 first (one stray byte means an older Windows export). A cut can split a character at the very end, so allow dropping up to 3 bytes there.
  for (let drop = 0; drop <= (cut ? 3 : 0); drop++) {
    try { return strict.decode(bytes.subarray(0, bytes.length - drop)).replace(/^\uFEFF/, ""); } catch { /* try again */ }
  }
  return new TextDecoder("windows-1252").decode(bytes).replace(/^\uFEFF/, "");
}

function sniff(firstLine: string): string {
  const count = (d: string) => { let n = 0, q = false; for (const ch of firstLine) { if (ch === '"') q = !q; else if (ch === d && !q) n++; } return n; };
  const best = [",", ";", "\t"].map((d) => [d, count(d)] as const).sort((a, b) => b[1] - a[1])[0];
  return best[1] > 0 ? best[0] : ",";
}

/** Quote-aware split of the first lines of a CSV text. The last line is dropped when the text was cut in the middle of it. */
export function parseCsvHead(text: string, cut = false, maxRows = PEEK_ROWS): Peek {
  const lines: string[] = [];
  let cur = "", q = false;
  for (let i = 0; i < text.length && lines.length <= maxRows + 1; i++) {
    const ch = text[i];
    if (ch === '"') { q = !q; cur += ch; }
    else if ((ch === "\n" || ch === "\r") && !q) { if (ch === "\r" && text[i + 1] === "\n") i++; lines.push(cur); cur = ""; }
    else cur += ch;
  }
  if (cur !== "" && !cut && lines.length <= maxRows) lines.push(cur);
  const nonEmpty = lines.filter((l) => l.trim() !== "");
  const delimiter = sniff(nonEmpty[0] ?? "");
  const split = (line: string): string[] => {
    const out: string[] = []; let f = "", inQ = false;
    for (let i = 0; i < line.length; i++) {
      const ch = line[i];
      if (inQ) { if (ch === '"' && line[i + 1] === '"') { f += '"'; i++; } else if (ch === '"') inQ = false; else f += ch; }
      else if (ch === '"') inQ = true;
      else if (ch === delimiter) { out.push(f); f = ""; }
      else f += ch;
    }
    out.push(f);
    return out.map((c) => c.trim().slice(0, MAX_CELL));
  };
  const columns = nonEmpty.length ? split(nonEmpty[0]) : [];
  return { columns, rows: nonEmpty.slice(1, maxRows + 1).map(split), delimiter };
}

export async function peekFile(file: File): Promise<Peek> {
  const slice = file.slice(0, PEEK_BYTES);
  const buf = await new Promise<ArrayBuffer>((ok, bad) => { const r = new FileReader(); r.onload = () => ok(r.result as ArrayBuffer); r.onerror = () => bad(r.error); r.readAsArrayBuffer(slice); });
  const cut = file.size > PEEK_BYTES;
  return parseCsvHead(decode(buf, cut), cut);
}
