import { describe, expect, it } from "vitest";
import { chartRows, pickIndices, serverBlock } from "./downsample";

const wave = (n: number) => Array.from({ length: n }, (_, i) => Math.sin(i / 50) * 3 + (i === Math.floor(n * 0.37) ? 40 : 0) + (i === Math.floor(n * 0.71) ? -25 : 0));

describe("pickIndices", () => {
  it("leaves a short series alone", () => { expect(pickIndices([1, 2, 3], 1500)).toEqual([0, 1, 2]); });
  it("never exceeds the limit and keeps order, first and last point", () => {
    for (const n of [1501, 5000, 200000]) {
      const idx = pickIndices(wave(n), 1500);
      expect(idx.length).toBeLessThanOrEqual(1500);
      expect(idx[0]).toBe(0); expect(idx[idx.length - 1]).toBe(n - 1);
      expect([...idx].sort((a, b) => a - b)).toEqual(idx);
      expect(new Set(idx).size).toBe(idx.length);
    }
  });
  it("keeps the global highest and lowest point, so a short spike is never smoothed away", () => {
    const g = wave(200000), idx = pickIndices(g, 1500);
    const kept = idx.map((i) => g[i]);
    const mx = (a: number[]) => a.reduce((x, y) => (y > x ? y : x), -Infinity), mn = (a: number[]) => a.reduce((x, y) => (y < x ? y : x), Infinity);
    expect(mx(kept)).toBe(mx(g));
    expect(mn(kept)).toBe(mn(g));
  });
  it("skips gaps (null) without breaking", () => {
    const g: (number | null)[] = wave(4000); for (let i = 1000; i < 1200; i++) g[i] = null;
    expect(() => pickIndices(g, 1500)).not.toThrow();
  });
});

describe("chartRows", () => {
  it("returns the same row for every series at a chosen index", () => {
    const n = 4000, time = Array.from({ length: n }, (_, i) => i + 10), est = wave(n);
    const rows = chartRows({ time, estimate: est, forecast: est.map((v) => v + 1), stays_as_now: est, measured: est.map(() => null), speed: est }, 1500);
    expect(rows.length).toBeLessThanOrEqual(1500);
    for (const r of rows) { expect(r.forecast).toBeCloseTo((r.estimate as number) + 1); expect(r.time).toBe(time[time.indexOf(r.time)]); }
  });
});

describe("serverBlock", () => {
  it("asks for every second up to 20,000 s and averages blocks beyond that, at most 60 s", () => {
    expect(serverBlock(1490)).toBe(1); expect(serverBlock(20000)).toBe(1); expect(serverBlock(40000)).toBe(2); expect(serverBlock(10_000_000)).toBe(60);
  });
});
