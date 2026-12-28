import { useEffect, useRef, useState, type DragEvent } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";
import type { MappingChoice, Problem, SuggestResponse, UploadState } from "../api/types";
import { ColumnMapper } from "../components/ColumnMapper";
import { ErrorBox } from "../components/ui";
import { peekFile, type Peek } from "../lib/csvPeek";
import { num } from "../format";

const MAX_MB = 25;      // mirrors the server's limit; the server still decides
const NEEDED = ["Date and time", "Vehicle speed", "Engine speed (rpm)"];
// What the served estimate model reads besides the three above (config.INPUT_SIGNALS). A file without them is refused with the list of what is missing.
const ALSO = ["Mass air flow", "Intake manifold pressure", "Barometric pressure", "Intake air temperature", "Ambient air temperature", "Engine temperature", "Air-fuel ratio (Phi)", "Acceleration", "Altitude and road slope", "GPS position and GPS speed"];

export const STAGES = ["Checking your file", "Cleaning what we safely can", "Estimating and explaining"] as const;
// The server reports validating / analysing / done; the cleaning log arrives with "analysing", so cleaning is shown done at that point.
export function stageIndex(u: Pick<UploadState, "status"> | null): number {
  if (!u) return 0;
  return u.status === "validating" ? 0 : u.status === "analysing" ? 2 : 3;
}

export function Upload() {
  const { vid = "" } = useParams();
  const qc = useQueryClient();
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false), [localError, setLocalError] = useState<string | null>(null), [uploadId, setUploadId] = useState<string | null>(null);

  const [file, setFile] = useState<File | null>(null), [plan, setPlan] = useState<{ peek: Peek; suggest: SuggestResponse } | null>(null), [saved, setSaved] = useState("");
  const mappings = useQuery({ queryKey: ["mappings", vid], queryFn: () => api.mappings(vid) });
  const start = useMutation({ mutationFn: ({ f, mappingId }: { f: File; mappingId?: string }) => api.upload(vid, f, mappingId), onSuccess: (r) => { setUploadId(r.upload_id); setPlan(null); } });
  const check = useMutation({
    mutationFn: async (f: File) => { const peek = await peekFile(f); return { peek, suggest: await api.suggestMapping(peek.columns, peek.rows) }; },
  });
  const confirm = useMutation({
    mutationFn: async ({ choice, name }: { choice: MappingChoice; name: string }) => (await api.createMapping(vid, name, choice)).mapping_id,
    onSuccess: (mappingId) => { void qc.invalidateQueries({ queryKey: ["mappings", vid] }); start.mutate({ f: file!, mappingId }); },
  });
  const state = useQuery({
    queryKey: ["upload", uploadId], enabled: !!uploadId, queryFn: () => api.getUpload(uploadId!),
    refetchInterval: (q) => (q.state.data && (q.state.data.status === "done" || q.state.data.status === "failed") ? false : 1000),
  });
  const u = state.data ?? null;
  const finished = u?.status === "done" || u?.status === "failed";
  if (u?.status === "done") void qc.invalidateQueries({ queryKey: ["reports", vid] });

  function choose(f: File | undefined | null) {
    setLocalError(null);
    if (!f) return;
    if (!/\.(csv|txt)$/i.test(f.name)) return setLocalError("Please choose a CSV file (it ends in .csv).");
    if (f.size > MAX_MB * 1024 * 1024) return setLocalError(`That file is ${num(f.size / 1048576, 1)} MB. The limit is ${MAX_MB} MB; trim the log to the trip you want.`);
    if (f.size === 0) return setLocalError("That file is empty.");
    setUploadId(null); setPlan(null); setFile(f);
    if (saved) start.mutate({ f, mappingId: saved });                                  // a saved column choice skips the check
    else check.mutate(f, { onSuccess: (p) => (needsConfirmation(p.suggest) ? setPlan(p) : start.mutate({ f })), onError: () => start.mutate({ f }) });   // if the header cannot be read, the server's own checks speak
  }
  // Arriving from "Start from a driving log": the file chosen there is already in hand, so begin on it once and clear it from the history entry.
  const loc = useLocation(), navigate = useNavigate(), carried = useRef(false);
  useEffect(() => {
    const f = (loc.state as { file?: unknown } | null)?.file;
    if (carried.current || !(f instanceof File)) return;
    carried.current = true;
    navigate(loc.pathname, { replace: true, state: null });
    choose(f);
  });
  const onDrop = (e: DragEvent) => { e.preventDefault(); setOver(false); choose(e.dataTransfer.files?.[0]); };

  const busy = start.isPending || check.isPending || confirm.isPending || (!!uploadId && !finished);
  const columnProblem = u?.status === "failed" && u.problems.some((p) => p.code === "missing_columns" || (p.code === "bad_numbers" && /swapped/.test(p.message)));
  const chooseColumns = () => { if (file) { setUploadId(null); check.mutate(file, { onSuccess: setPlan }); } };
  return (
    <main id="main">
      <p className="small"><Link to={`/vehicles/${vid}`}>← Back to the vehicle</Link></p>
      <h1 style={{ fontSize: "2.2rem" }}>Upload a driving log</h1>

      <div className="panel">
        <h2>What the file needs</h2>
        <p className="dim">A CSV with one row per second (or faster; we convert). These three columns are needed to read the file:</p>
        <ul className="checklist" aria-label="Required columns">{NEEDED.map((n) => <li key={n}><span aria-hidden="true">●</span> {n}</li>)}</ul>
        <p className="dim" style={{ marginTop: 12 }}>The current estimate model also reads these. A file without them is stopped, and we list what is missing:</p>
        <ul className="checklist" aria-label="Also needed columns">{ALSO.map((n) => <li key={n}><span aria-hidden="true">●</span> {n}</li>)}</ul>
        <p className="hint">We rename common headers and convert common units (mph, psi, °F) for you. If your columns are named differently, you will be asked to match them. Your file is checked on our server and is not shared.</p>
      </div>

      {mappings.data && mappings.data.length > 0 && (
        <div className="panel">
          <label htmlFor="saved-map">Column choice</label>
          <select id="saved-map" value={saved} onChange={(e) => setSaved(e.target.value)} disabled={busy}>
            <option value="">Check my columns automatically</option>
            {mappings.data.map((m) => <option key={m.id} value={m.id}>{m.name}</option>)}
          </select>
          <p className="hint">Pick one you saved before to skip the matching step. It is kept as column names and units only.</p>
        </div>
      )}

      <div className={`dropzone${over ? " over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={onDrop}>
        <p style={{ fontSize: "1.1rem" }}>Drop a CSV here, or</p>
        <button className="btn" onClick={() => input.current?.click()} disabled={busy}>Choose a file</button>
        <input ref={input} type="file" accept=".csv,.txt,text/csv" className="visually-hidden" aria-label="Choose a CSV file" onChange={(e) => { choose(e.target.files?.[0]); e.target.value = ""; }} />
        <p className="hint">Up to {MAX_MB} MB.</p>
      </div>
      {localError && <p className="field-error" role="alert">{localError}</p>}
      {start.isError && <ErrorBox error={start.error} />}
      {confirm.isError && <ErrorBox error={confirm.error} />}
      {check.isPending && <p role="status" className="dim"><span className="spinner" aria-hidden="true" /> Reading the top of your file…</p>}
      {plan && <ColumnMapper peek={plan.peek} suggest={plan.suggest} busy={confirm.isPending || start.isPending} onConfirm={(choice, name) => confirm.mutate({ choice, name })} onCancel={() => { setPlan(null); setFile(null); }} />}

      {(busy || u) && <Progress u={u} />}
      {u?.reused && <p className="dim" role="status">You uploaded this exact file before, so we opened the existing report instead of analysing it twice.</p>}
      {u && u.problems.length > 0 && <ProblemList problems={u.problems} />}
      {u && u.cleaning_log.length > 0 && (
        <details className="panel"><summary>What we changed in your file ({u.cleaning_log.length})</summary>
          <ul>{u.cleaning_log.map((c, i) => <li key={i}>{c.what}{c.rows ? ` (${num(c.rows, 0)} rows)` : ""}{c.how ? `: ${c.how}` : ""}</li>)}</ul>
        </details>
      )}
      {u?.status === "done" && u.report_ids.length > 0 && (
        <p style={{ marginTop: 16 }}>
          <Link className="btn" to={`/reports/${u.report_ids[0]}`}>Open your report</Link>
          {u.report_ids.length > 1 && <> <span className="dim">Your file produced {u.report_ids.length} reports (CO₂ and fuel). </span><Link to={`/vehicles/${vid}`}>See them all</Link></>}
        </p>
      )}
      {u?.status === "failed" && (
        <p style={{ marginTop: 16, display: "flex", gap: 12, flexWrap: "wrap" }}>
          {columnProblem && file && <button className="btn" onClick={chooseColumns}>Match the columns myself</button>}
          <button className="btn secondary" onClick={() => { setUploadId(null); input.current?.click(); }}>Choose another file</button>
        </p>
      )}
    </main>
  );
}

/** Show the matching step unless every required signal was found at full confidence under the models' own column name (then nothing needs checking). */
export function needsConfirmation(s: SuggestResponse): boolean {
  const canonical: Record<string, string[]> = { time: ["DateTime"], speed: ["Vehicle Speed [km.h-1]"], rpm: ["Engine Speed [rpm]"] };
  return Object.entries(canonical).some(([sig, names]) => { const g = s.suggestions.find((x) => x.signal === sig); return !g || g.confidence < 0.8 || !names.includes(g.column); });
}

export function Progress({ u }: { u: UploadState | null }) {
  const at = stageIndex(u);
  const failed = u?.status === "failed";
  return (
    <section className="panel" aria-label="Progress" aria-live="polite">
      <ol className="stages">
        {STAGES.map((s, i) => {
          const done = i < at && !(failed && i === at), current = i === at && !failed && at < STAGES.length;
          return (
            <li key={s} className={done ? "done" : ""} aria-current={current ? "step" : undefined}>
              <span className="mark" aria-hidden="true">{done ? "✓" : current ? <span className="spinner" style={{ width: 12, height: 12, borderWidth: 2 }} /> : i + 1}</span>
              <span>{s}{done ? " (done)" : current ? " (now)" : ""}</span>
            </li>
          );
        })}
      </ol>
      {failed && <p role="alert"><strong>We stopped at “{STAGES[Math.min(at, 2)]}”.</strong> Your file was not analysed. The reasons and fixes are below.</p>}
    </section>
  );
}

export function ProblemList({ problems }: { problems: Problem[] }) {
  const errors = problems.filter((p) => p.severity === "error"), warns = problems.filter((p) => p.severity !== "error");
  return (
    <>
      {errors.length > 0 && (
        <section className="panel error" role="alert" aria-label="Problems that stopped the analysis">
          <h2>Why it did not work</h2>
          <ul>{errors.map((p, i) => <ProblemItem key={i} p={p} />)}</ul>
        </section>
      )}
      {warns.length > 0 && (
        <section className="panel notice" aria-label="Things to know">
          <h2>Things to know</h2>
          <ul>{warns.map((p, i) => <ProblemItem key={i} p={p} />)}</ul>
        </section>
      )}
    </>
  );
}
function ProblemItem({ p }: { p: Problem }) {
  return <li style={{ marginBottom: 10 }}><span className="visually-hidden">{p.severity === "error" ? "Error: " : "Warning: "}</span>{p.message}{p.fix && <><br /><strong>What to do:</strong> {p.fix}</>}</li>;
}
