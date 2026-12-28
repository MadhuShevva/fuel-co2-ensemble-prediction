import { useEffect, useRef, useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import type { Focus } from "../api/types";
import type { ReportSource } from "../data/source";
import { ErrorBox } from "./ui";

interface Msg { role: "user" | "assistant"; content: string; source?: string | null; ungrounded?: string[]; suggestions?: string[] }
export const SUGGESTED = ["How much mileage am I getting?", "What did this drive cost me?", "What are the main problems with this trip?", "Why was the highest moment so high?", "How can I drive to cut fuel and CO₂?", "How reliable is this report?"];

export function sourceLabel(source: string | null | undefined): string | null {
  if (!source || source === "off_topic") return null;
  return source === "rules" ? "Written from fixed rules" : "Written by a language model, numbers checked against your report";
}

export function ChatPanel({ source, focus, pending, onPendingDone }: { source: ReportSource; focus: Focus | null; pending: string | null; onPendingDone: () => void }) {
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const hist = useQuery({ queryKey: ["chat", source.key], enabled: !!source.history, queryFn: () => source.history!() });
  const loaded = useRef(false);
  useEffect(() => {
    if (hist.data && !loaded.current) { loaded.current = true; setMsgs(hist.data.map((m) => ({ role: m.role as Msg["role"], content: m.content, source: m.source }))); }
  }, [hist.data]);
  const ask = useMutation({
    mutationFn: ({ q, f }: { q: string; f?: Focus }) => source.ask(q, f),
    onMutate: ({ q }) => setMsgs((m) => [...m, { role: "user", content: q }]),
    onSuccess: (a) => setMsgs((m) => [...m, { role: "assistant", content: a.answer, source: a.source, ungrounded: a.ungrounded, suggestions: a.suggestions }]),
  });
  useEffect(() => { bottom.current?.scrollIntoView?.({ block: "nearest" }); }, [msgs.length]);
  useEffect(() => { if (pending && !ask.isPending) { ask.mutate({ q: pending, f: focus ?? undefined }); onPendingDone(); } }, [pending]); // eslint-disable-line react-hooks/exhaustive-deps

  function submit(e: FormEvent, q = text) {
    e.preventDefault();
    const clean = q.trim();
    if (!clean || ask.isPending) return;
    setText(""); ask.mutate({ q: clean, f: focus ?? undefined });
  }
  return (
    <section className="panel" aria-labelledby="chat-title" id="chat" style={{ display: "flex", flexDirection: "column" }}>
      <h2 id="chat-title">Ask about this report</h2>
      <div role="log" aria-live="polite" aria-label="Conversation" style={{ minHeight: 120, maxHeight: 420, overflowY: "auto", marginBottom: 12 }}>
        {msgs.length === 0 && !hist.isLoading && (
          <div className="dim">
            <p>Ask about your mileage, what a drive cost, why fuel use or CO₂ was high or low, how reliable the report is and how to drive better. Short or misspelt questions are fine. I cannot answer other questions.</p>
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              {SUGGESTED.map((s) => <button key={s} className="btn ghost" style={{ minHeight: 36, padding: "6px 12px", fontWeight: 400 }} onClick={(e) => submit(e as unknown as FormEvent, s)}>{s}</button>)}
            </div>
          </div>
        )}
        {msgs.map((m, i) => (
          <div key={i} style={{ marginBottom: 14 }}>
            <div className="small dim">{m.role === "user" ? "You" : "Fuelprint"}</div>
            <div style={{ whiteSpace: "pre-wrap" }}>{m.content}</div>
            {m.role === "assistant" && sourceLabel(m.source) && <div className="small dim" style={{ marginTop: 4 }}><span aria-hidden="true">ⓘ</span> {sourceLabel(m.source)}</div>}
            {m.role === "assistant" && i === msgs.length - 1 && !ask.isPending && m.suggestions && m.suggestions.length > 0 && (
              <div role="group" aria-label="Suggested follow-up questions" style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
                {m.suggestions.map((s) => <button key={s} type="button" className="btn ghost" style={{ minHeight: 32, padding: "4px 10px", fontWeight: 400 }} onClick={(e) => submit(e as unknown as FormEvent, s)}>{s}</button>)}
              </div>
            )}
            {m.ungrounded && m.ungrounded.length > 0 && <div className="small" role="note" style={{ color: "var(--medium)" }}>▲ We could not match these numbers to your report: {m.ungrounded.join(", ")}.</div>}
          </div>
        ))}
        {ask.isPending && <p role="status" className="dim"><span className="spinner" aria-hidden="true" /> Thinking…</p>}
        <div ref={bottom} />
      </div>
      {ask.isError && <ErrorBox error={ask.error} />}
      {focus && <p className="hint">Questions will be about the moment you chose ({Math.round(focus.t)} s).</p>}
      <form onSubmit={submit}>
        <label htmlFor="chat-q" className="visually-hidden">Your question</label>
        <textarea id="chat-q" rows={2} maxLength={500} value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask about this report…" />
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginTop: 8 }}>
          <span className="hint">{text.length}/500</span>
          <button className="btn" type="submit" disabled={ask.isPending || !text.trim()}>Ask</button>
        </div>
      </form>
    </section>
  );
}
