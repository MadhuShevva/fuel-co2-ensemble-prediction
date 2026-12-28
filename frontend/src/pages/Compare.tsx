import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { Empty, ErrorBox, Loading } from "../components/ui";
import { grams, num, when } from "../format";

// Compares the trips (reports) of one vehicle. Only reports of the same kind (CO₂ or fuel) are put side by side.
export function Compare() {
  const { vid = "" } = useParams();
  const list = useQuery({ queryKey: ["reports", vid], queryFn: () => api.reports(vid) });
  const [target, setTarget] = useState<"co2" | "fuel">("co2");
  const [off, setOff] = useState<Set<string>>(new Set());
  const ofKind = useMemo(() => (list.data ?? []).filter((r) => r.target === target).sort((a, b) => a.created_at.localeCompare(b.created_at)), [list.data, target]);
  const ids = ofKind.filter((r) => !off.has(r.id)).map((r) => r.id);
  const cmp = useQuery({ queryKey: ["compare", vid, ids.join(",")], enabled: ids.length >= 2, queryFn: () => api.compare(vid, ids) });
  const rows = (cmp.data ?? []).slice().sort((a, b) => a.created_at.localeCompare(b.created_at));
  const withKm = rows.filter((r) => r.totals?.g_per_km !== null && r.totals?.g_per_km !== undefined);
  const best = withKm.length > 1 ? withKm.reduce((a, b) => (b.totals!.g_per_km! < a.totals!.g_per_km! ? b : a)) : null;
  const worst = withKm.length > 1 ? withKm.reduce((a, b) => (b.totals!.g_per_km! > a.totals!.g_per_km! ? b : a)) : null;
  const max = Math.max(...withKm.map((r) => r.totals!.g_per_km!), 1);

  return (
    <main id="main">
      <p className="small"><Link to={`/vehicles/${vid}`}>← Back to the vehicle</Link></p>
      <h1 style={{ fontSize: "2.2rem" }}>Compare trips</h1>
      {list.isPending && <Loading what="your reports" />}
      {list.isError && <ErrorBox error={list.error} retry={() => void list.refetch()} />}
      {list.data && (
        <>
          <div className="tabs" role="tablist" aria-label="What to compare">
            <button role="tab" aria-selected={target === "co2"} onClick={() => setTarget("co2")}>CO₂ reports</button>
            <button role="tab" aria-selected={target === "fuel"} onClick={() => setTarget("fuel")}>Fuel reports</button>
          </div>
          {ofKind.length < 2 ? <Empty title="Not enough trips yet"><p>Upload at least two driving logs for this vehicle to compare them.</p></Empty> : (
            <fieldset className="panel" style={{ margin: "12px 0" }}>
              <legend>Trips to include</legend>
              {ofKind.map((r) => (
                <label key={r.id} style={{ display: "flex", gap: 10, alignItems: "center", fontWeight: 400, margin: "6px 0" }}>
                  <input type="checkbox" style={{ width: 20, minHeight: 20 }} checked={!off.has(r.id)} onChange={(e) => { const n = new Set(off); if (e.target.checked) n.delete(r.id); else n.add(r.id); setOff(n); }} />
                  {when(r.created_at)}: {grams(r.totals?.estimated_g)} over {num(r.totals?.distance_km, 1)} km
                </label>
              ))}
            </fieldset>
          )}
          {ofKind.length >= 2 && ids.length < 2 && <p className="dim" role="status">Choose at least two trips.</p>}
          {cmp.isPending && ids.length >= 2 && <Loading what="the comparison" />}
          {cmp.isError && <ErrorBox error={cmp.error} retry={() => void cmp.refetch()} />}
          {rows.length >= 2 && (
            <section aria-labelledby="cmp-title">
              <h2 id="cmp-title">Per kilometre, oldest to newest</h2>
              <ol style={{ listStyle: "none", padding: 0 }}>
                {rows.map((r) => (
                  <li key={r.id} style={{ marginBottom: 14 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", gap: 8, flexWrap: "wrap" }}>
                      <span><Link to={`/reports/${r.id}`}>{when(r.created_at)}</Link>{r === best && <strong> · Lowest per km</strong>}{r === worst && <strong> · Highest per km</strong>}</span>
                      <strong>{num(r.totals?.g_per_km, 0)} g/km</strong>
                    </div>
                    {r.totals?.g_per_km != null && <div aria-hidden="true" style={{ background: "var(--track)", height: 10, borderRadius: 5, marginTop: 4 }}><div style={{ width: `${(100 * r.totals.g_per_km) / max}%`, height: 10, borderRadius: 5, background: r === best ? "var(--good)" : r === worst ? "var(--high)" : "var(--bar-other)" }} /></div>}
                  </li>
                ))}
              </ol>
              <div className="table-wrap">
                <table>
                  <caption className="visually-hidden">Totals for each trip</caption>
                  <thead><tr><th scope="col">Date</th><th scope="col">Total</th><th scope="col">Distance</th><th scope="col">Per km</th><th scope="col">Average rate</th></tr></thead>
                  <tbody>{rows.map((r) => <tr key={r.id}><td>{when(r.created_at)}</td><td>{grams(r.totals?.estimated_g)}</td><td>{num(r.totals?.distance_km, 1)} km</td><td>{num(r.totals?.g_per_km, 0)} g/km</td><td>{num(r.totals?.mean_rate_gs, 2)} g/s</td></tr>)}</tbody>
                </table>
              </div>
              <p className="hint">Trips differ in route, traffic and weather, so a difference is a prompt to look at the report, not a verdict on the driving.</p>
            </section>
          )}
        </>
      )}
    </main>
  );
}
