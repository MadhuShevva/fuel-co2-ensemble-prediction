import type { Facts, Finding, PeakEvent, Report } from "../api/types";
import { SeverityBadge, Stat, Term } from "./ui";
import { grams, num, percent } from "../format";

const TONE: Record<string, { icon: string; word: string }> = { praise: { icon: "✓", word: "Good news" }, mixed: { icon: "◆", word: "Worth a look" }, concern: { icon: "▲", word: "Needs attention" } };

export function Headline({ report }: { report: Report }) {
  const t = report.totals, f = report.facts, tone = TONE[String(report.tone)] ?? { icon: "ℹ", word: "Summary" };
  const co2 = f.summary?.target?.toLowerCase().includes("co2");
  return (
    <header>
      <p className="kicker dim" style={{ margin: 0 }}><span aria-hidden="true">{tone.icon}</span> {tone.word}</p>
      <h1 id="report-title" style={{ fontSize: "clamp(1.6rem, 4vw, 2.4rem)" }}>{report.headline}</h1>
      {t && (
        <div className="stats">
          <Stat label={co2 ? "Estimated CO₂ total" : "Estimated fuel total"} value={grams(t.estimated_g)} />
          {t.measured_g !== null && t.measured_g !== undefined && <Stat label="Measured total (from your log)" value={grams(t.measured_g)} />}
          <Stat label="Distance" value={num(t.distance_km, 1)} unit="km" />
          <Stat label={<Term term="g/km">Per kilometre</Term>} value={num(t.g_per_km, 0)} unit="g/km" />
          <Stat label="Average rate" value={num(t.mean_rate_gs, 2)} unit="g/s" />
          <Stat label={<Term term="p90">Busy moments (p90)</Term>} value={num(t.p90_rate_gs, 2)} unit="g/s" />
          <Stat label="Highest second" value={num(t.peak_rate_gs, 2)} unit="g/s" />
        </div>
      )}
    </header>
  );
}

export function Findings({ findings }: { findings: Finding[] }) {
  if (!findings.length) return null;
  return (
    <section aria-labelledby="findings-title">
      <h2 id="findings-title" className="row-title">What stood out</h2>
      <ol style={{ listStyle: "none", padding: 0, margin: 0, display: "grid", gap: 12 }}>
        {findings.map((f) => (
          <li key={f.id} className="panel" style={{ margin: 0 }}>
            <div style={{ display: "flex", gap: 12, alignItems: "baseline", flexWrap: "wrap" }}><SeverityBadge level={f.severity} /><h3 style={{ margin: 0 }}>{f.title}</h3></div>
            <p style={{ margin: "8px 0 0" }}>{f.detail}</p>
            {f.tip && <p className="dim" style={{ margin: "8px 0 0" }}><strong>What to try:</strong> {f.tip}</p>}
          </li>
        ))}
      </ol>
    </section>
  );
}

export function PeakList({ peaks, unit, onPick }: { peaks: PeakEvent[]; unit: string; onPick: (trip: string, t: number) => void }) {
  if (!peaks.length) return null;
  return (
    <section aria-labelledby="peaks-title">
      <h2 id="peaks-title" className="row-title">Highest moments</h2>
      <p className="dim small">Choose one to see why. This works without a mouse too.</p>
      <ul style={{ listStyle: "none", padding: 0, display: "grid", gap: 8 }}>
        {peaks.map((p) => (
          <li key={`${p.trip_id}-${p.start_elapsed_s}`}>
            <button className="btn ghost" style={{ width: "100%", justifyContent: "space-between", textAlign: "left", fontWeight: 400 }} onClick={() => onPick(p.trip_id, p.start_elapsed_s)}>
              <span><strong>{p.time}</strong> · {num(p.duration_s, 0)} s · peak {num(p.peak, 2)} {unit}</span>
              <span className="dim small">{p.main_cause}</span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function DriverGroups({ groups, unit }: { groups: Facts["driver_groups"]; unit: string }) {
  const rows = groups.filter((g) => Math.abs(g.mean_effect) > 0).slice(0, 6);
  if (!rows.length) return null;
  const max = Math.max(...rows.map((g) => Math.abs(g.mean_effect)));
  return (
    <section className="panel" aria-labelledby="groups-title">
      <h2 id="groups-title">What drives the estimate overall</h2>
      <p className="dim small">Average push of each group of signals compared with a typical second.</p>
      <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
        {rows.map((g) => {
          const up = g.mean_effect >= 0;
          return (
            <li key={g.group} style={{ marginBottom: 10 }}>
              <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}><span>{g.group}</span><span style={{ whiteSpace: "nowrap" }}><span aria-hidden="true">{up ? "▲" : "▼"}</span> {up ? "+" : "−"}{num(Math.abs(g.mean_effect), 3)} {unit}</span></div>
              <div aria-hidden="true" style={{ background: "var(--track)", height: 8, borderRadius: 4, marginTop: 4 }}><div style={{ width: `${(100 * Math.abs(g.mean_effect)) / max}%`, height: 8, borderRadius: 4, background: up ? "var(--bar-main)" : "var(--bar-other)" }} /></div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export function PeerCompare({ facts }: { facts: Facts }) {
  const peer = facts.trip_facts?.peer, mine = facts.summary?.per_km;
  if (!peer || peer.training_g_per_km === null || mine === null || mine === undefined) return null;
  const max = Math.max(mine, peer.training_g_per_km);
  const bar = (v: number, color: string) => <div aria-hidden="true" style={{ background: "var(--track)", height: 10, borderRadius: 5 }}><div style={{ width: percent(v, max).replace(" %", "%"), height: 10, borderRadius: 5, background: color }} /></div>;
  return (
    <section className="panel" aria-labelledby="peer-title">
      <h2 id="peer-title">Compared with similar vehicles</h2>
      <div style={{ marginBottom: 10 }}><div style={{ display: "flex", justifyContent: "space-between" }}><span>This trip</span><strong>{num(mine, 0)} g/km</strong></div>{bar(mine, "var(--bar-main)")}</div>
      <div><div style={{ display: "flex", justifyContent: "space-between" }}><span>Average for {peer.class} in the training data</span><strong>{num(peer.training_g_per_km, 0)} g/km</strong></div>{bar(peer.training_g_per_km, "var(--bar-other)")}</div>
      <p className="hint">The comparison group is the vehicle type you chose, in the public data the model learned from. It is a rough guide, not a ranking of your car.</p>
    </section>
  );
}

export function QualityBox({ facts }: { facts: Facts }) {
  const q = facts.trip_facts?.quality;
  if (!q) return null;
  const missing = Object.entries(q.missing_share).filter(([, v]) => v > 0), odd = Object.entries(q.out_of_range).filter(([, v]) => v > 0);
  return (
    <section className="panel" aria-labelledby="quality-title">
      <h2 id="quality-title">About your data</h2>
      <p>We used {num(q.rows_used, 0)} of {num(q.rows_uploaded, 0)} rows ({percent(q.rows_used, q.rows_uploaded)}). Readings were {num(q.median_step_s, 1)} s apart.</p>
      {missing.length === 0 && odd.length === 0 ? <p className="dim">No missing or out-of-range readings were found.</p> : (
        <ul>
          {missing.map(([k, v]) => <li key={k}>{k}: {num(100 * v, 1)} % missing</li>)}
          {odd.map(([k, v]) => <li key={k}>{k}: {num(v, 0)} readings outside the normal range</li>)}
        </ul>
      )}
    </section>
  );
}

export function ReliabilityPanel({ facts }: { facts: Facts }) {
  const r = facts.reliability, m = facts.measured_vs_predicted;
  if (!r) return null;
  return (
    <details className="panel" open>
      <summary><h2 style={{ display: "inline", fontSize: "1.2rem" }}>How reliable is this?</h2></summary>
      <p style={{ marginTop: 12 }}>{r.plain}</p>
      <p className="dim">The model was checked on {r.evaluated_on}.{r.class_seen_in_training ? "" : " Your vehicle type was not well covered in its training data, so expect larger errors."}</p>
      {m && m.r2 !== null && <p>On this trip, where your log includes a measured value, the estimate matched it with <Term term="R²">R²</Term> {num(m.r2, 2)} and an average error of {num(m.mae, 2)} {facts.summary.unit}.</p>}
      {facts.how_to_read && <p className="hint">{facts.how_to_read}</p>}
      <p className="hint">This is an estimate from a statistical model, not a measurement from a tailpipe test.</p>
    </details>
  );
}
