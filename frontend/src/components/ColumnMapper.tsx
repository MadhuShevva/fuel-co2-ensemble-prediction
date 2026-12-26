import { useMemo, useState } from "react";
import type { MappingChoice, SuggestResponse } from "../api/types";
import type { Peek } from "../lib/csvPeek";

const ASK_BELOW = 0.8;                                           // mirrors the server's rule; the server's own confidence numbers are what is compared
const OPTIONAL_EXTRA = ["fuel_rate", "phi", "temperature"];     // shown, but folded away: the models run without them

const cap = (t: string) => t.charAt(0).toUpperCase() + t.slice(1);

export function unitLabel(signal: string, unit: string): string {
  if (signal === "time") return unit === "datetime" ? "Date and time (like 2022-01-31 08:15:02)" : unit === "s" ? "Seconds since the start" : "Milliseconds since the start";
  return unit;
}

interface Props { peek: Peek; suggest: SuggestResponse; busy?: boolean; fuelNote?: string; onConfirm: (choice: MappingChoice, name: string) => void; onCancel: () => void }

export function ColumnMapper({ peek, suggest, busy, onConfirm, onCancel }: Props) {
  const { catalog } = suggest;
  const [choice, setChoice] = useState<Record<string, { column: string; unit: string }>>(() => {
    const init: Record<string, { column: string; unit: string }> = {};
    for (const s of suggest.suggestions) init[s.signal] = { column: s.column, unit: s.unit_guess ?? (catalog[s.signal]?.units.length === 1 ? catalog[s.signal].units[0] : "") };
    return init;
  });
  const [name, setName] = useState("My log format");
  const bySignal = useMemo(() => Object.fromEntries(suggest.suggestions.map((s) => [s.signal, s])), [suggest]);

  const used = useMemo(() => {
    const seen: Record<string, string[]> = {};
    for (const [sig, c] of Object.entries(choice)) if (c.column) (seen[c.column] ??= []).push(sig);
    return seen;
  }, [choice]);
  const clash = (sig: string) => !!choice[sig]?.column && (used[choice[sig].column]?.length ?? 0) > 1;
  // Needed = required to read the file, or read by the served model: without it the analysis would stop, so we say so here rather than after the upload.
  const needs = (s: string) => catalog[s].required || catalog[s].model_needs;
  const required = Object.keys(catalog).filter(needs);
  const ready = required.every((s) => choice[s]?.column && choice[s]?.unit) && !Object.keys(choice).some((s) => clash(s)) && Object.entries(choice).every(([, c]) => !c.column || c.unit);

  function set(sig: string, patch: Partial<{ column: string; unit: string }>) {
    setChoice((c) => {
      const next = { ...(c[sig] ?? { column: "", unit: "" }), ...patch };
      if (patch.column !== undefined) {
        const only = catalog[sig]?.units.length === 1 ? catalog[sig].units[0] : "";
        const guess = bySignal[sig]?.column === patch.column ? bySignal[sig].unit_guess ?? only : only;
        next.unit = patch.column === "" ? "" : guess || (c[sig]?.unit ?? "");
      }
      return { ...c, [sig]: next };
    });
  }
  function confirm() {
    const out: MappingChoice = {};
    for (const [sig, c] of Object.entries(choice)) if (c.column && c.unit) out[sig] = { column: c.column, unit: c.unit };
    onConfirm(out, name.trim() || "My log format");
  }

  const preview = (col: string) => {
    const i = peek.columns.indexOf(col);
    const vals = i < 0 ? [] : peek.rows.map((r) => r[i] ?? "").filter((v) => v !== "").slice(0, 3);
    return vals.length ? vals.join(", ") : "—";
  };
  const optional = Object.keys(catalog).filter((s) => !needs(s));
  const main = optional.filter((s) => !OPTIONAL_EXTRA.includes(s)), extra = optional.filter((s) => OPTIONAL_EXTRA.includes(s));

  function Row({ sig }: { sig: string }) {
    const c = choice[sig] ?? { column: "", unit: "" }, sg = bySignal[sig], cat = catalog[sig], label = cap(cat.label);
    const matches = sg && sg.column === c.column;
    const sure = matches && sg.confidence >= ASK_BELOW && !!c.unit && !clash(sig);
    const status = !c.column ? (needs(sig) ? "Missing" : "Not mapped") : clash(sig) ? "Used twice" : !c.unit ? "Choose a unit" : sure ? "Looks right" : "Please check";
    const icon = status === "Looks right" ? "✓" : status === "Not mapped" ? "–" : "⚠";
    return (
      <tr>
        <th scope="row">{label}{needs(sig) && <span className="small dim"> (needed)</span>}</th>
        <td>
          <select aria-label={`Column for ${label}`} value={c.column} onChange={(e) => set(sig, { column: e.target.value })}>
            <option value="">{needs(sig) ? "Choose a column…" : "Not in my file"}</option>
            {peek.columns.map((col, i) => <option key={i} value={col}>{col}</option>)}
          </select>
        </td>
        <td>
          <select aria-label={`Unit of ${label}`} value={c.unit} disabled={!c.column || cat.units.length === 1} onChange={(e) => set(sig, { unit: e.target.value })}>
            <option value="">{c.column ? "Choose the unit…" : "—"}</option>
            {cat.units.map((u) => <option key={u} value={u}>{unitLabel(sig, u)}</option>)}
          </select>
        </td>
        <td><span className="small" aria-label={`First values of ${c.column || "no column"}`}>{c.column ? preview(c.column) : "—"}</span></td>
        <td>
          <span className={status === "Looks right" || status === "Not mapped" ? "" : "attention"}><span aria-hidden="true">{icon} </span>{status}</span>
          {matches && sg.confidence < ASK_BELOW && <span className="small dim" style={{ display: "block" }}>{sg.reason}</span>}
        </td>
      </tr>
    );
  }
  const head = <thead><tr><th scope="col">We need</th><th scope="col">Your column</th><th scope="col">Its unit</th><th scope="col">First values in your file</th><th scope="col">Check</th></tr></thead>;

  return (
    <section className="panel" aria-label="Match your columns">
      <h2>Match your columns</h2>
      <p className="dim">Your file uses different column names, so please check what we found. Nothing is analysed until you confirm. The estimate model reads every signal marked “needed”; without one of them we cannot analyse the file.{suggest.detected_app && <> It looks like an export from <strong>{suggest.detected_app}</strong>.</>}</p>
      <div style={{ overflowX: "auto" }}>
        <table className="mapper" aria-label="Columns we need">{head}<tbody>{required.map((s) => <Row key={s} sig={s} />)}</tbody></table>
      </div>
      <details open={main.some((s) => bySignal[s])} style={{ marginTop: 12 }}>
        <summary>More columns (optional) ({main.filter((s) => choice[s]?.column).length} matched)</summary>
        <div style={{ overflowX: "auto" }}><table className="mapper" aria-label="Optional columns">{head}<tbody>{main.map((s) => <Row key={s} sig={s} />)}</tbody></table></div>
      </details>
      <details style={{ marginTop: 8 }}>
        <summary>Fuel rate and other rarely needed columns</summary>
        <div style={{ overflowX: "auto" }}><table className="mapper" aria-label="Rarely needed columns">{head}<tbody>{extra.map((s) => <Row key={s} sig={s} />)}</tbody></table></div>
      </details>
      {Object.keys(choice).some((s) => clash(s)) && <p className="field-error" role="alert">A column can be used for one signal only. Change one of the rows marked “Used twice”.</p>}
      <div style={{ marginTop: 16, maxWidth: 420 }}>
        <label htmlFor="map-name">Name this choice, so you can use it again</label>
        <input id="map-name" value={name} maxLength={80} onChange={(e) => setName(e.target.value)} />
        <p className="hint">We keep column names and units only, never your readings.</p>
      </div>
      <p style={{ marginTop: 16, display: "flex", gap: 12, flexWrap: "wrap" }}>
        <button className="btn" disabled={!ready || busy} onClick={confirm}>{busy ? "Starting…" : "Use these columns and analyse"}</button>
        <button className="btn ghost" onClick={onCancel} disabled={busy}>Cancel</button>
      </p>
      {!ready && <p className="hint" role="status">{required.some((s) => !choice[s]?.column) ? "Choose a column for each needed signal to continue." : "Choose a unit for each chosen column to continue."}</p>}
    </section>
  );
}
