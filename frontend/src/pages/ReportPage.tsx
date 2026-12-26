import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Report } from "../api/types";
import { ErrorBox, Loading, Stat, Term } from "../components/ui";
import { grams, num } from "../format";

export function ReportPage({ sample = false }: { sample?: boolean }) {
  const { rid = "" } = useParams();
  const q = useQuery({ queryKey: sample ? ["sample"] : ["report", rid], queryFn: () => (sample ? api.sample() : api.report(rid)) });
  return (
    <main id="main">
      {sample && <p className="panel notice" role="note">This is a sample report built from a public driving log, so you can see what you get. <Link to="/sign-in">Sign in</Link> to upload your own.</p>}
      {q.isPending && <Loading what="the report" />}
      {q.isError && <ErrorBox error={q.error} retry={() => void q.refetch()} />}
      {q.data && <ReportView report={q.data} />}
    </main>
  );
}

export function ReportView({ report }: { report: Report }) {
  const t = report.totals;
  return (
    <article aria-labelledby="report-title">
      <h1 id="report-title" style={{ fontSize: "2.2rem" }}>{report.headline}</h1>
      {t && (
        <div className="stats">
          <Stat label="Estimated total" value={grams(t.estimated_g)} />
          <Stat label="Distance" value={num(t.distance_km, 1)} unit="km" />
          <Stat label={<Term term="g/km">Per kilometre</Term>} value={num(t.g_per_km, 0)} unit="g/km" />
          <Stat label="Average rate" value={num(t.mean_rate_gs, 2)} unit="g/s" />
          <Stat label={<Term term="p90">Busy-moment rate (p90)</Term>} value={num(t.p90_rate_gs, 2)} unit="g/s" />
        </div>
      )}
    </article>
  );
}
