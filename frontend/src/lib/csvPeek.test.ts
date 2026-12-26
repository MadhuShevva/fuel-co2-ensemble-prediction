import { describe, expect, it } from "vitest";
import { parseCsvHead, peekFile } from "./csvPeek";

describe("parseCsvHead", () => {
  it("reads a plain comma file", () => {
    const p = parseCsvHead("a,b,c\n1,2,3\n4,5,6\n");
    expect(p.columns).toEqual(["a", "b", "c"]);
    expect(p.rows).toEqual([["1", "2", "3"], ["4", "5", "6"]]);
    expect(p.delimiter).toBe(",");
  });
  it("finds semicolon and tab delimiters, and CRLF line ends", () => {
    expect(parseCsvHead("a;b\r\n1;2\r\n").columns).toEqual(["a", "b"]);
    expect(parseCsvHead("a\tb\n1\t2\n").delimiter).toBe("\t");
  });
  it("keeps commas inside quotes and unescapes doubled quotes", () => {
    const p = parseCsvHead('"Speed (OBD)(km/h)","Note, long","Say ""hi"""\n1,"x, y","z"\n');
    expect(p.columns).toEqual(["Speed (OBD)(km/h)", "Note, long", 'Say "hi"']);
    expect(p.rows[0]).toEqual(["1", "x, y", "z"]);
  });
  it("skips blank lines and stops after the row limit", () => {
    const text = "a,b\n\n" + Array.from({ length: 80 }, (_, i) => `${i},${i}`).join("\n");
    const p = parseCsvHead(text);
    expect(p.rows).toHaveLength(50);
    expect(p.rows[0]).toEqual(["0", "0"]);
  });
  it("drops a last line that was cut in the middle", () => {
    const p = parseCsvHead("a,b\n1,2\n3,", true);
    expect(p.rows).toEqual([["1", "2"]]);
  });
  it("returns nothing for an empty file", () => {
    expect(parseCsvHead("").columns).toEqual([]);
  });
  it("caps very long cells, so a pasted blob is never held or sent whole", () => {
    const p = parseCsvHead(`a\n${"x".repeat(5000)}\n`);
    expect(p.rows[0][0].length).toBeLessThanOrEqual(200);
  });
});

describe("peekFile", () => {
  it("removes a byte-order mark and reads from a File", async () => {
    const f = new File(["\uFEFFDateTime,Speed\n2022-01-01,5\n"], "t.csv", { type: "text/csv" });
    const p = await peekFile(f);
    expect(p.columns).toEqual(["DateTime", "Speed"]);
  });
  it("reads Windows-1252 headers such as the degree sign", async () => {
    const bytes = new Uint8Array([...new TextEncoder().encode("Temp ("), 0xb0, ...new TextEncoder().encode("C)\n20\n")]);
    const p = await peekFile(new File([bytes], "t.csv"));
    expect(p.columns[0]).toBe("Temp (°C)");
  });
});
