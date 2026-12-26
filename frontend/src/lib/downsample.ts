// Keep a long series light without hiding its peaks: split it into buckets and keep each bucket's lowest and highest point of the guide series,
// plus the first and last point. Order is preserved. The result never exceeds `max` points.
export function pickIndices(guide: (number | null)[], max = 1500): number[] {
  const n = guide.length;
  if (n <= max) return Array.from({ length: n }, (_, i) => i);
  const buckets = Math.max(1, Math.floor((max - 2) / 2));
  const keep = new Set<number>([0, n - 1]);
  const size = (n - 2) / buckets;
  for (let b = 0; b < buckets; b++) {
    const from = 1 + Math.floor(b * size), to = Math.min(n - 1, 1 + Math.floor((b + 1) * size));
    let lo = -1, hi = -1;
    for (let i = from; i < to; i++) {
      const v = guide[i];
      if (v === null || v === undefined || Number.isNaN(v)) continue;
      if (lo < 0 || v < (guide[lo] as number)) lo = i;
      if (hi < 0 || v > (guide[hi] as number)) hi = i;
    }
    if (lo >= 0) keep.add(lo);
    if (hi >= 0) keep.add(hi);
  }
  return [...keep].sort((a, b) => a - b);
}

export interface ChartRow { time: number; estimate: number | null; forecast: number | null; stays_as_now: number | null; measured: number | null; speed: number | null }

export function chartRows(s: { time: number[]; estimate: (number | null)[]; forecast: (number | null)[]; stays_as_now: (number | null)[]; measured: (number | null)[]; speed: (number | null)[] }, max = 1500): ChartRow[] {
  return pickIndices(s.estimate, max).map((i) => ({ time: s.time[i], estimate: s.estimate[i], forecast: s.forecast[i], stays_as_now: s.stays_as_now[i], measured: s.measured[i], speed: s.speed[i] }));
}

/** How many seconds the server should average together so that a very long trip stays a reasonable download (1 = every second). */
export function serverBlock(seconds: number, wanted = 20000): number {
  return Math.min(60, Math.max(1, Math.ceil(seconds / wanted)));
}
