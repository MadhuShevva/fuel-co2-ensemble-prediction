import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { Empty, ErrorBox, Loading } from "../components/ui";
import { grams, num, when } from "../format";

export function VehicleDetail() {
  const { vid = "" } = useParams();
  const vehicles = useQuery({ queryKey: ["vehicles"], queryFn: api.vehicles });
  const reports = useQuery({ queryKey: ["reports", vid], queryFn: () => api.reports(vid) });
  const v = vehicles.data?.find((x) => x.id === vid);
  return (
    <main id="main">
      <p className="small"><Link to="/vehicles">← My vehicles</Link></p>
      <h1 style={{ fontSize: "2.2rem" }}>{v ? v.name : "Vehicle"}</h1>
      <p className="cta-row" style={{ marginTop: 0 }}>
        <Link className="btn" to={`/vehicles/${vid}/upload`}>Upload a log</Link>
        {reports.data && reports.data.length >= 2 && <Link className="btn secondary" to={`/vehicles/${vid}/compare`}>Compare trips</Link>}
      </p>
      <h2 className="row-title">Reports</h2>
      {reports.isPending && <Loading what="reports" />}
      {reports.isError && <ErrorBox error={reports.error} retry={() => void reports.refetch()} />}
      {reports.data && reports.data.length === 0 && <Empty title="No reports yet"><p>Upload a driving log and the report appears here.</p></Empty>}
      {reports.data && reports.data.length > 0 && (
        <div className="row wrap">
          {reports.data.map((r) => (
            <Link key={r.id} to={`/reports/${r.id}`} className="tile">
              <span className="kicker">{when(r.created_at)} · {r.target === "co2" ? "CO₂" : "fuel"}</span>
              <span className="big">{grams(r.totals?.estimated_g)}</span>
              <span className="dim small">{num(r.totals?.distance_km, 1)} km</span>
              <span style={{ marginTop: 8 }}>{r.headline}</span>
            </Link>
          ))}
        </div>
      )}
    </main>
  );
}
