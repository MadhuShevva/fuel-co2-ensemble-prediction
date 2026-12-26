import { useMemo, useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { Series } from "../api/types";
import { chartRows } from "../lib/downsample";
import { num } from "../format";

// Colour is never the only cue: each line also has its own dash pattern and a legend entry with a text name.
export const ZOOM_HALF_WIDTH_S = 60;
export const LINES = [
  { key: "estimate", name: "Estimate now", color: "#0f766e", dash: undefined, width: 2.5, on: true },
  { key: "forecast", name: "5-second forecast", color: "#c2410c", dash: "6 4", width: 2, on: true },
  { key: "stays_as_now", name: "“Stays as now” comparison", color: "#1d4ed8", dash: "2 4", width: 2, on: false },
  { key: "measured", name: "Measured (if your log has it)", color: "#1a2433", dash: "10 3 2 3", width: 1.5, on: true },
] as const;

export function TimeChart({ series, unit, selected, onSelect, fixedSize }: { series: Series; unit: string; selected: number | null; onSelect: (t: number) => void; fixedSize?: { width: number; height: number } }) {
  const [zoom, setZoom] = useState(false);
  const windowed = zoom && selected !== null;
  const rows = useMemo(() => {
    if (!windowed) return chartRows(series, 1500);
    const keep = series.time.map((t, i) => (Math.abs(t - (selected as number)) <= ZOOM_HALF_WIDTH_S ? i : -1)).filter((i) => i >= 0);
    const pick = <T,>(a: T[]) => keep.map((i) => a[i]);
    return chartRows({ time: pick(series.time), estimate: pick(series.estimate), forecast: pick(series.forecast), stays_as_now: pick(series.stays_as_now), measured: pick(series.measured), speed: pick(series.speed) }, 1500);
  }, [series, windowed, selected]);
  const hasMeasured = series.measured.some((v) => v !== null);
  const [shown, setShown] = useState<Record<string, boolean>>(() => Object.fromEntries(LINES.map((l) => [l.key, l.on])));
  const active = LINES.filter((l) => (l.key !== "measured" || hasMeasured) && shown[l.key]);

  const chart = (
    <LineChart data={rows} {...(fixedSize ?? {})} margin={{ top: 8, right: 16, bottom: 8, left: 0 }}
      onClick={(s: { activeLabel?: string | number } | null) => { const t = Number(s?.activeLabel); if (Number.isFinite(t)) onSelect(t); }}>
      <CartesianGrid stroke="#e3e9ef" vertical={false} />
      <XAxis dataKey="time" type="number" domain={["dataMin", "dataMax"]} stroke="#566376" tick={{ fill: "#566376", fontSize: 12 }} tickFormatter={(v: number) => `${num(v, 0)} s`} />
      <YAxis stroke="#566376" tick={{ fill: "#566376", fontSize: 12 }} width={44} label={{ value: unit, angle: -90, position: "insideLeft", fill: "#566376", fontSize: 12 }} />
      <Tooltip contentStyle={{ background: "#fff", border: "1px solid #c3ccd8", color: "#1a2433", borderRadius: 8 }} labelFormatter={(v) => `${num(Number(v), 0)} s into the trip`} formatter={(v, n) => [`${num(Number(v), 2)} ${unit}`, n]} />
      <Legend />
      {active.map((l) => <Line key={l.key} type="monotone" dataKey={l.key} name={l.name} stroke={l.color} strokeDasharray={l.dash} strokeWidth={l.width} dot={false} isAnimationActive={false} connectNulls={false} />)}
      {selected !== null && <ReferenceLine x={selected} stroke="#1a2433" strokeWidth={1.5} label={{ value: "chosen", fill: "#1a2433", fontSize: 12, position: "top" }} />}
    </LineChart>
  );

  return (
    <figure style={{ margin: 0 }}>
      <fieldset style={{ border: 0, padding: 0, margin: "0 0 8px" }}>
        <legend className="small dim">Lines to show</legend>
        <div style={{ display: "flex", gap: 16, flexWrap: "wrap" }}>
          {LINES.filter((l) => l.key !== "measured" || hasMeasured).map((l) => (
            <label key={l.key} style={{ display: "inline-flex", gap: 8, alignItems: "center", margin: 0, fontWeight: 400 }}>
              <input type="checkbox" style={{ width: 20, minHeight: 20 }} checked={!!shown[l.key]} onChange={(e) => setShown({ ...shown, [l.key]: e.target.checked })} />
              {l.name}
            </label>
          ))}
        </div>
      </fieldset>
      {selected !== null && (
        <label style={{ display: "inline-flex", gap: 8, alignItems: "center", margin: "0 0 8px", fontWeight: 400 }}>
          <input type="checkbox" style={{ width: 20, minHeight: 20 }} checked={zoom} onChange={(e) => setZoom(e.target.checked)} />
          Zoom in: show only the {ZOOM_HALF_WIDTH_S} seconds either side of the chosen moment
        </label>
      )}
      <div role="img" aria-label={`Line chart of the estimated emission rate in ${unit} over ${num(series.time.length ? series.time[series.time.length - 1] : 0, 0)} seconds. Use the list of highest moments below or the “look at a second” box to explore it without a mouse.`}
        style={{ width: "100%", height: fixedSize ? fixedSize.height : 320, overflowX: "hidden" }}>
        {fixedSize ? chart : <ResponsiveContainer width="100%" height="100%">{chart}</ResponsiveContainer>}
      </div>
      <figcaption className="hint">Click the chart to see why the rate was what it was at that second. The forecast looks five seconds ahead; “stays as now” is the simple comparison it has to beat.</figcaption>
    </figure>
  );
}
