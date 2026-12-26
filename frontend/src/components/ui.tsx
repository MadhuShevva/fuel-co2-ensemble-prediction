import type { ReactNode } from "react";
import { GLOSSARY } from "../glossary";
import { ApiError } from "../api/client";
import type { Severity } from "../api/types";

export function Loading({ what }: { what: string }) {
  return <p role="status" aria-live="polite"><span className="spinner" aria-hidden="true" /> <span className="dim">Loading {what}…</span></p>;
}
export function ErrorBox({ error, retry }: { error: unknown; retry?: () => void }) {
  const msg = error instanceof ApiError ? error.message : error instanceof Error ? error.message : "Something went wrong.";
  return (
    <div className="panel error" role="alert">
      <h3>That did not work</h3>
      <p>{msg}</p>
      {retry && <button className="btn secondary" onClick={retry}>Try again</button>}
    </div>
  );
}
export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return <div className="panel"><h3>{title}</h3>{children}</div>;
}

// Severity is never shown by colour alone: icon + word + colour.
const SEV: Record<Severity | "praise", { icon: string; word: string }> = {
  high: { icon: "▲", word: "High" }, medium: { icon: "◆", word: "Medium" }, low: { icon: "●", word: "Low" }, info: { icon: "ℹ", word: "Note" }, praise: { icon: "✓", word: "Good" },
};
export function SeverityBadge({ level }: { level: Severity | "praise" }) {
  const s = SEV[level] ?? SEV.info;
  return <span className={`sev ${level}`}><span aria-hidden="true">{s.icon}</span> {s.word}</span>;
}

export function Term({ children, term }: { children: ReactNode; term: keyof typeof GLOSSARY | string }) {
  const meaning = GLOSSARY[term];
  if (!meaning) return <>{children}</>;
  return <abbr className="term" title={meaning} tabIndex={0}>{children}</abbr>;
}

export function Stat({ label, value, unit }: { label: ReactNode; value: string; unit?: string }) {
  return <div className="stat"><div className="label">{label}</div><div className="value">{value}{unit && <span className="unit">{unit}</span>}</div></div>;
}
