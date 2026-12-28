import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Focus, Report } from "../api/types";
import { reportSource, sampleSource, type ReportSource } from "../data/source";
import { ErrorBox, Loading } from "../components/ui";
import { ChatPanel } from "../components/ChatPanel";
import { MomentPanel } from "../components/MomentPanel";
import { TimeChart } from "../components/TimeChart";
import { DriverGroups, Findings, Headline, PeakList, PeerCompare, QualityBox, ReliabilityPanel } from "../components/ReportSections";
import { serverBlock } from "../lib/downsample";
import { num } from "../format";

export function ReportPage({ sample = false }: { sample?: boolean }) {
  const { rid = "" } = useParams();
  const source = useMemo(() => (sample ? sampleSource : reportSource(rid)), [sample, rid]);
  const q = useQuery({ queryKey: ["report", source.key], queryFn: source.report });
  return (
    <main id="main" style={{ maxWidth: 1400 }}>
      {sample && <p className="panel notice" role="note">This is a sample report built from a public driving log, so you can see what you get. <Link to="/sign-in">Sign in</Link> to upload your own.</p>}
      {q.isPending && <Loading what="the report" />}
      {q.isError && <ErrorBox error={q.error} retry={() => void q.refetch()} />}
      {q.data && <ReportView report={q.data} source={source} />}
    </main>
  );
}

export function ReportView({ report, source }: { report: Report; source: ReportSource }) {
  const f = report.facts;
  const unit = f.summary?.unit ?? "g/s";
  const [trip, setTrip] = useState<string>(report.trips[0]);
  const [moment, setMoment] = useState<{ trip: string; t: number } | null>(null);
  const [pending, setPending] = useState<string | null>(null);
  const [secs, setSecs] = useState("");
  const block = serverBlock(report.totals?.seconds ?? 0);
  const series = useQuery({ queryKey: ["series", source.key, trip, block], queryFn: () => source.series(trip, block) });
  const focus: Focus | null = moment ? { trip_id: moment.trip, t: moment.t } : null;
  const pick = (tr: string, t: number) => { setTrip(tr); setMoment({ trip: tr, t }); };

  return (
    <article aria-labelledby="report-title" style={{ display: "grid", gap: 24, gridTemplateColumns: "minmax(0, 1fr)" }} className="report-grid">
      <div style={{ minWidth: 0 }}>
        <Headline report={report} />
        <section aria-labelledby="chart-title" className="panel" style={{ marginTop: 24 }}>
          <h2 id="chart-title">Emission rate over the trip</h2>
          {report.trips.length > 1 && (
            <>
              <label htmlFor="trip">Trip</label>
              <select id="trip" value={trip} onChange={(e) => { setTrip(e.target.value); setMoment(null); }}>{report.trips.map((t, i) => <option key={t} value={t}>Trip {i + 1}</option>)}</select>
            </>
          )}
          {series.isPending && <Loading what="the chart" />}
          {series.isError && <ErrorBox error={series.error} retry={() => void series.refetch()} />}
          {series.data && (
            <>
              <TimeChart series={series.data} unit={unit} selected={moment && moment.trip === trip ? moment.t : null} onSelect={(t) => setMoment({ trip, t })} />
              <form style={{ display: "flex", gap: 8, alignItems: "flex-end", flexWrap: "wrap", marginTop: 8 }} onSubmit={(e) => { e.preventDefault(); const t = Number(secs); if (Number.isFinite(t) && secs !== "") setMoment({ trip, t }); }}>
                <div><label htmlFor="sec">Look at a second (0 to {num(series.data.time[series.data.time.length - 1], 0)})</label><input id="sec" type="number" inputMode="numeric" min={0} value={secs} onChange={(e) => setSecs(e.target.value)} style={{ maxWidth: 160 }} /></div>
                <button className="btn secondary" type="submit" style={{ width: "auto" }}>Explain this second</button>
              </form>
            </>
          )}
        </section>
        {moment && <MomentPanel key={`${moment.trip}-${moment.t}`} source={source} trip={moment.trip} t={moment.t} unit={unit} onAsk={(q) => { setPending(q); document.getElementById("chat")?.scrollIntoView?.({ behavior: "smooth" }); }} />}
        <PeakList peaks={f.peak_events ?? []} unit={unit} onPick={pick} />
        <Findings findings={f.findings ?? []} />
        <div className="grid-2" style={{ marginTop: 24 }}>
          <DriverGroups groups={f.driver_groups ?? []} unit={unit} />
          <PeerCompare facts={f} />
        </div>
        <QualityBox facts={f} />
        <ReliabilityPanel facts={f} />
        {!source.isSample && <DeleteReport rid={report.id} vid={report.vehicle_id} />}
      </div>
      <aside aria-label="Chat" className="report-chat"><ChatPanel source={source} focus={focus} pending={pending} onPendingDone={() => setPending(null)} /></aside>
    </article>
  );
}

function DeleteReport({ rid, vid }: { rid: string; vid: string }) {
  const [sure, setSure] = useState(false);
  const nav = useNavigate(), qc = useQueryClient();
  const del = useMutation({ mutationFn: () => api.deleteReport(rid), onSuccess: () => { void qc.invalidateQueries({ queryKey: ["reports", vid] }); nav(`/vehicles/${vid}`); } });
  return (
    <section className="panel" aria-label="Delete this report">
      {!sure ? <button className="btn ghost" onClick={() => setSure(true)}>Delete this report</button> : (
        <>
          <p>This deletes the report and its chat. Your uploaded file is kept or removed according to your vehicle’s setting. It cannot be undone.</p>
          <button className="btn danger" disabled={del.isPending} onClick={() => del.mutate()} style={{ width: "auto", marginRight: 8 }}>Yes, delete it</button>
          <button className="btn ghost" onClick={() => setSure(false)} style={{ width: "auto" }}>Keep it</button>
          {del.isError && <ErrorBox error={del.error} />}
        </>
      )}
    </section>
  );
}
