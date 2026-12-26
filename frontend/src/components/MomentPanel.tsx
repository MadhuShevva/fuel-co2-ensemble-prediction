import { useQuery } from "@tanstack/react-query";
import type { Driver } from "../api/types";
import type { ReportSource } from "../data/source";
import { ErrorBox, Loading, Term } from "./ui";
import { num } from "../format";
import { useState } from "react";

export function DriverList({ drivers, unit }: { drivers: Driver[]; unit: string }) {
  const max = Math.max(...drivers.map((d) => Math.abs(d.effect)), 1e-9);
  return (
    <ul style={{ listStyle: "none", padding: 0, margin: 0 }} aria-label="What pushed the estimate">
      {drivers.map((d) => {
        const up = d.effect >= 0;
        return (
          <li key={d.feature} style={{ marginBottom: 12 }}>
            <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
              <span><strong>{d.meaning}</strong> <span className="dim small">({d.group})</span></span>
              <span style={{ whiteSpace: "nowrap" }}><span aria-hidden="true">{up ? "▲" : "▼"}</span> {up ? "raises" : "lowers"} by {num(Math.abs(d.effect), 2)} {unit}</span>
            </div>
            <div aria-hidden="true" style={{ background: "var(--track)", height: 8, borderRadius: 4, marginTop: 4 }}>
              <div style={{ width: `${(100 * Math.abs(d.effect)) / max}%`, height: 8, borderRadius: 4, background: up ? "var(--bar-main)" : "var(--bar-other)" }} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}

export function MomentPanel({ source, trip, t, unit, onAsk }: { source: ReportSource; trip: string; t: number; unit: string; onAsk: (q: string) => void }) {
  const [lime, setLime] = useState(false);
  const q = useQuery({ queryKey: ["moment", source.key, trip, t, lime], queryFn: () => source.moment(trip, t, lime) });
  return (
    <section className="panel" aria-labelledby="moment-title" aria-live="polite">
      <h2 id="moment-title">Why this moment?</h2>
      {q.isPending && <Loading what="the explanation" />}
      {q.isError && <ErrorBox error={q.error} retry={() => void q.refetch()} />}
      {q.data && (
        <>
          <p>
            At <strong>{q.data.time ?? `${num(t, 0)} s`}</strong> ({num(q.data.elapsed_s ?? t, 0)} s into the trip) the estimate was <strong>{num(q.data.predicted, 2)} {unit}</strong>,
            against <strong>{num(q.data.typical_prediction, 2)} {unit}</strong> for a typical second.
          </p>
          <DriverList drivers={q.data.drivers} unit={unit} />
          <p className="hint">Each bar is how much one signal moved the estimate away from the typical value. Method: <Term term="SHAP">SHAP</Term>.</p>
          {q.data.caveat && <p className="panel notice" role="note">{q.data.caveat}</p>}
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            {!lime && <button className="btn secondary" onClick={() => setLime(true)}>Check with a second method</button>}
            <button className="btn" onClick={() => onAsk("Why was the CO2 rate high at this moment?")}>Ask the chat about this moment</button>
          </div>
          {lime && <LimeBlock data={q.data} />}
        </>
      )}
    </section>
  );
}

function LimeBlock({ data }: { data: { lime?: { local_r2: number | null; items: { feature: string; meaning: string; effect: number }[]; weak?: boolean } | null; lime_status?: string; agreement?: { n_shared: number; n_lime: number; shared_features: string[] } | null } }) {
  if (!data.lime) return <p className="dim" role="status">The second method ({<Term term="LIME">LIME</Term>}) could not be run for this moment{data.lime_status ? `: ${data.lime_status}` : ""}.</p>;
  const a = data.agreement;
  return (
    <div className="panel" style={{ marginTop: 12 }}>
      <h3><Term term="LIME">LIME</Term> check</h3>
      {a && <p>{a.n_shared === 0 ? "The two methods did not name any of the same signals, so treat this explanation with care." : `Both methods name ${a.n_shared} of the same ${a.n_lime} signals, which makes the explanation more trustworthy.`}</p>}
      {data.lime.weak && <p role="note" className="dim">LIME’s local fit here is weak{data.lime.local_r2 !== null ? ` (R² ${num(data.lime.local_r2, 2)})` : ""}, so it is only a rough second opinion.</p>}
      <ul>{data.lime.items.map((i) => <li key={i.feature}>{i.meaning}: {i.effect >= 0 ? "▲ raises" : "▼ lowers"}</li>)}</ul>
    </div>
  );
}
