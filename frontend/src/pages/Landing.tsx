import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import { ErrorBox, Loading, Stat, Term } from "../components/ui";
import { grams, num } from "../format";
import { useAuth } from "../auth/AuthProvider";

export function Landing() {
  const { user } = useAuth();
  return (
    <main className="wide" id="main">
      <section className="hero" aria-labelledby="hero-title">
        <div className="hero-inner">
          <h1 id="hero-title">Where your fuel and <Term term="CO₂">CO₂</Term> really go.</h1>
          <p className="lead">Upload the driving log from a car and get a plain-language report: how much it emitted, which moments stood out, why, and what to try next.</p>
          <div className="cta-row">
            <Link className="btn" to="/sample">Try the sample report</Link>
            {user ? <Link className="btn secondary" to="/vehicles">Go to my vehicles</Link> : <Link className="btn secondary" to="/sign-in">Sign in to upload your own</Link>}
          </div>
        </div>
      </section>
      <div style={{ padding: "0 clamp(16px, 4vw, 48px) 64px", maxWidth: 1180, margin: "0 auto" }}>
        <h2 className="row-title">How it works</h2>
        <div className="row wrap">
          <div className="tile hoverable"><div className="poster" /><span className="kicker">1</span><h3>Add your car</h3><p className="dim small">Pick its type and fuel so the right model is used.</p></div>
          <div className="tile hoverable"><div className="poster hev" /><span className="kicker">2</span><h3>Upload a log</h3><p className="dim small">A CSV from an <Term term="OBD">OBD</Term> reader. We check it and fix what we safely can.</p></div>
          <div className="tile hoverable"><div className="poster big" /><span className="kicker">3</span><h3>Read the report</h3><p className="dim small">Totals, the moments that stood out and why, in words.</p></div>
          <div className="tile hoverable"><div className="poster" /><span className="kicker">4</span><h3>Ask questions</h3><p className="dim small">A chat that only talks about your report, with its sources shown.</p></div>
        </div>
        <SampleTeaser />
      </div>
    </main>
  );
}

function SampleTeaser() {
  const q = useQuery({ queryKey: ["sample"], queryFn: api.sample });
  return (
    <section aria-labelledby="teaser-title">
      <h2 id="teaser-title" className="row-title">A real example</h2>
      {q.isPending && <Loading what="the sample" />}
      {q.isError && <ErrorBox error={q.error} retry={() => void q.refetch()} />}
      {q.data && (
        <div className="panel">
          <h3>{q.data.headline}</h3>
          {q.data.totals && (
            <div className="stats">
              <Stat label="Estimated total" value={grams(q.data.totals.estimated_g)} />
              <Stat label="Distance" value={num(q.data.totals.distance_km, 1)} unit="km" />
              <Stat label={<Term term="g/km">Per kilometre</Term>} value={num(q.data.totals.g_per_km, 0)} unit="g/km" />
            </div>
          )}
          <p style={{ marginTop: 16 }}><Link className="btn" to="/sample">Open the full sample report</Link></p>
        </div>
      )}
    </section>
  );
}
