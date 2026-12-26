// Number formatting. The UI never computes new figures: it only formats numbers the server sent, converts units, or shows a share of two displayed values.
export function num(x: number | null | undefined, digits = 1): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "n/a";
  return x.toLocaleString("en-GB", { maximumFractionDigits: digits, minimumFractionDigits: 0 });
}
export function grams(x: number | null | undefined): string {
  if (x === null || x === undefined || Number.isNaN(x)) return "n/a";
  return Math.abs(x) >= 10000 ? `${num(x / 1000, 2)} kg` : `${num(x, 0)} g`;     // unit conversion only
}
export function percent(part: number, whole: number): string {
  return whole === 0 ? "n/a" : `${num((100 * part) / whole, 0)} %`;                // share of two displayed values
}
export function duration(seconds: number): string {
  const m = Math.floor(seconds / 60), s = Math.round(seconds % 60);
  return m > 0 ? `${m} min ${s} s` : `${s} s`;
}
export function when(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}
