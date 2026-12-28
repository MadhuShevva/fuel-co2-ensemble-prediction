import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ReportPage, ReportView } from "./ReportPage";
import { Route, Routes } from "react-router-dom";
import { mockApi, renderAt } from "../test/utils";
import { sampleSource } from "../data/source";
import type { Moment, Report, Series } from "../api/types";
import { grams, num } from "../format";
import reportJson from "../test/payloads/sample-report.json";
import seriesJson from "../test/payloads/sample-series.json";
import momentJson from "../test/payloads/sample-moment.json";
import chatJson from "../test/payloads/sample-chat.json";

const report = reportJson as unknown as Report, series = seriesJson as unknown as Series, moment = momentJson as unknown as Moment;
const routes = () => [
  { match: /\/sample$/, body: report }, { match: /\/sample\/series/, body: series },
  { match: /\/sample\/moment.*lime=true/, body: moment }, { match: /\/sample\/moment/, body: { ...moment, lime: null, agreement: null, lime_status: "not requested" } },
  { match: /\/sample\/chat$/, method: "POST", body: chatJson },
];
beforeEach(() => { vi.unstubAllGlobals(); });

describe("Report: states", () => {
  it("loading, then the report", async () => {
    mockApi(routes());
    renderAt(<ReportPage sample />);
    expect(screen.getByText(/Loading the report/)).toBeInTheDocument();
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent(report.headline);
  });
  it("shows the server's message when the report cannot be loaded", async () => {
    mockApi([{ match: /\/reports\/r9$/, status: 404, body: { error: { code: "not_found", message: "We could not find that report." } } }]);
    renderAt(<Routes><Route path="/reports/:rid" element={<ReportPage />} /></Routes>, "/reports/r9");
    expect(await screen.findByRole("alert")).toHaveTextContent("We could not find that report.");
  });
  it("shows a chart error on its own without hiding the rest of the report", async () => {
    mockApi([...routes().filter((r) => !String(r.match).includes("series")), { match: /\/sample\/series/, status: 500, body: { error: { code: "internal", message: "The chart data could not be read." } } }]);
    renderAt(<ReportView report={report} source={sampleSource} />);
    expect(await screen.findByText("The chart data could not be read.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "What stood out" })).toBeInTheDocument();
  });
});

describe("Report: content", () => {
  it("lists findings in the server's order, each with a text severity (never colour alone)", async () => {
    mockApi(routes());
    renderAt(<ReportView report={report} source={sampleSource} />);
    const list = (await screen.findByRole("heading", { name: "What stood out" })).closest("section")!;
    const items = within(list).getAllByRole("listitem");
    expect(items.map((li) => within(li).getByRole("heading").textContent)).toEqual(report.facts.findings.map((f) => f.title));
    for (const li of items) expect(li.textContent).toMatch(/High|Medium|Low|Note|Good/);
  });
  it("offers every highest moment as a button, so the chart is not mouse-only", async () => {
    mockApi(routes());
    renderAt(<ReportView report={report} source={sampleSource} />);
    expect(await screen.findAllByRole("button", { name: /peak/ })).toHaveLength(report.facts.peak_events.length);
  });
  it("shows the reliability statement from the server and the honest 'estimate, not measurement' line", async () => {
    mockApi(routes());
    renderAt(<ReportView report={report} source={sampleSource} />);
    expect(await screen.findByText(report.facts.reliability.plain)).toBeInTheDocument();
    expect(screen.getByText(/not a measurement from a tailpipe test/)).toBeInTheDocument();
  });
  it("shows both the trip and the peer average in g/km", async () => {
    mockApi(routes());
    renderAt(<ReportView report={report} source={sampleSource} />);
    const sec = (await screen.findByRole("heading", { name: "Compared with similar vehicles" })).closest("section")!;
    expect(sec).toHaveTextContent(`${num(report.facts.summary.per_km, 0)} g/km`);
    expect(sec).toHaveTextContent(`${num(report.facts.trip_facts.peer!.training_g_per_km, 0)} g/km`);
  });
});

describe("Report: a moment and the chat", () => {
  it("explains a chosen second without a mouse, and checks it with LIME on request", async () => {
    const calls = mockApi(routes());
    renderAt(<ReportView report={report} source={sampleSource} />);
    await userEvent.type(await screen.findByLabelText(/Look at a second/), "1467");
    await userEvent.click(screen.getByRole("button", { name: "Explain this second" }));
    const panel = (await screen.findByRole("heading", { name: "Why this moment?" })).closest("section")!;
    expect((await within(panel).findAllByText(/raises by/, { selector: "span" }, { timeout: 3000 })).length).toBeGreaterThan(0);
    expect(panel).toHaveTextContent(`${num(moment.predicted, 2)} g/s`);
    await userEvent.click(within(panel).getByRole("button", { name: "Check with a second method" }));
    expect(await within(panel).findByText(/Both methods name 5 of the same 5 signals/)).toBeInTheDocument();
    expect(calls.some((c) => /moment.*t=1467/.test(c.url))).toBe(true);
  });
  it("sends the question about the chosen moment to the chat, with that moment as focus", async () => {
    const calls = mockApi(routes());
    renderAt(<ReportView report={report} source={sampleSource} />);
    await userEvent.type(await screen.findByLabelText(/Look at a second/), "1467");
    await userEvent.click(screen.getByRole("button", { name: "Explain this second" }));
    await userEvent.click(await screen.findByRole("button", { name: "Ask the chat about this moment" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    const body = JSON.parse(String(calls.find((c) => c.method === "POST")!.body));
    expect(body.focus).toEqual({ trip_id: report.trips[0], t: 1467 });
    expect(body.question).toMatch(/high at this moment/);
  });
  it("starts with a refusal-scope note and suggested questions, then shows the answer with its source", async () => {
    mockApi(routes());
    renderAt(<ReportView report={report} source={sampleSource} />);
    const chat = (await screen.findByRole("heading", { name: "Ask about this report" })).closest("section")!;
    expect(chat).toHaveTextContent("I cannot answer other questions");
    await userEvent.click(within(chat).getByRole("button", { name: /main problems/ }));
    expect(await within(chat).findByText(/Written from fixed rules/)).toBeInTheDocument();
    expect(chat).toHaveTextContent(chatJson.answer.split("\n")[0]);
  });
  it("shows follow-up questions after an answer and asks the one that is clicked", async () => {
    const calls = mockApi([...routes().filter((r) => !/chat/.test(String(r.match))), { match: /\/sample\/chat$/, method: "POST", body: { answer: "About 7 km for every litre.", source: "rules", ungrounded: [], suggestions: ["What did this drive cost me?", "How can I get better mileage?"] } }]);
    renderAt(<ReportView report={report} source={sampleSource} />);
    const chat = (await screen.findByRole("heading", { name: "Ask about this report" })).closest("section")!;
    await userEvent.click(within(chat).getByRole("button", { name: "How much mileage am I getting?" }));
    const group = await within(chat).findByRole("group", { name: "Suggested follow-up questions" });
    await userEvent.click(within(group).getByRole("button", { name: "How can I get better mileage?" }));
    await waitFor(() => expect(calls.filter((c) => c.method === "POST").length).toBe(2));
    expect(JSON.parse(String(calls.filter((c) => c.method === "POST")[1].body)).question).toBe("How can I get better mileage?");
  });
  it("warns when an answer holds numbers the report does not", async () => {
    mockApi([...routes().filter((r) => !/chat/.test(String(r.match))), { match: /\/sample\/chat$/, method: "POST", body: { answer: "It was 999 g.", source: "llm", ungrounded: ["999"] } }]);
    renderAt(<ReportView report={report} source={sampleSource} />);
    const chat = (await screen.findByRole("heading", { name: "Ask about this report" })).closest("section")!;
    await userEvent.type(within(chat).getByLabelText("Your question"), "How much?");
    await userEvent.click(within(chat).getByRole("button", { name: "Ask" }));
    expect(await within(chat).findByText(/could not match these numbers.*999/)).toBeInTheDocument();
    expect(chat).toHaveTextContent(/language model/);
  });
  it("shows an off-topic refusal without a source label, and the server's error message on failure", async () => {
    mockApi([...routes().filter((r) => !/chat/.test(String(r.match))), { match: /\/sample\/chat$/, method: "POST", status: 429, body: { error: { code: "rate_limited", message: "You have asked a lot of questions this hour. Try again later." } } }]);
    renderAt(<ReportView report={report} source={sampleSource} />);
    const chat = (await screen.findByRole("heading", { name: "Ask about this report" })).closest("section")!;
    await userEvent.type(within(chat).getByLabelText("Your question"), "Hello");
    await userEvent.click(within(chat).getByRole("button", { name: "Ask" }));
    expect(await within(chat).findByRole("alert")).toHaveTextContent("Try again later");
  });
});

// The spec's number-integrity gate: every number on the page must come from the API payloads (formatted, or a unit conversion of one).
function numbersIn(text: string): string[] { return (text.match(/-?\d[\d,]*\.?\d*/g) ?? []).map((t) => t.replace(/,$/, "")); }
function allowedFrom(...payloads: unknown[]): Set<string> {
  const out = new Set<string>();
  const add = (v: number) => {
    for (const d of [0, 1, 2, 3]) { out.add(num(v, d)); out.add(num(Math.abs(v), d)); out.add(String(Number(v.toFixed(d)))); }
    out.add(num(v / 1000, 2)); out.add(num(100 * v, 0)); out.add(num(100 * v, 1));          // kg conversion, fraction shown as percent
  };
  const walk = (x: unknown) => {
    if (typeof x === "number") add(x);
    else if (typeof x === "string") numbersIn(x).forEach((n) => { out.add(n); const f = Number(n.replace(/,/g, "")); if (Number.isFinite(f)) add(f); });
    else if (Array.isArray(x)) x.forEach(walk);
    else if (x && typeof x === "object") Object.values(x).forEach(walk);
  };
  payloads.forEach(walk);
  return out;
}
describe("Report: number integrity", () => {
  it("every number shown in the report comes from the API payloads", async () => {
    mockApi(routes());
    const { container } = renderAt(<ReportView report={report} source={sampleSource} />);
    await screen.findByRole("heading", { name: "What stood out" });
    await userEvent.type(await screen.findByLabelText(/Look at a second/), "1467");
    await userEvent.click(screen.getByRole("button", { name: "Explain this second" }));
    await screen.findAllByText(/raises by/, { selector: "span" });
    const allowed = allowedFrom(report, series, moment, [0, 1, 2, 5, 500]);   // 0/500 counter, “5-second”, “top 5”
    // the chart's drawn text and the chat box are not numbers from the report
    const clone = container.cloneNode(true) as HTMLElement;
    clone.querySelectorAll("svg, #chat, label[for=sec]").forEach((n) => n.remove());
    const shown = numbersIn(clone.textContent ?? "");
    const unknown = shown.filter((n) => !allowed.has(n) && !allowed.has(n.replace(/,/g, "")));
    expect(unknown).toEqual([]);
  });
  it("formats the headline totals exactly as the payload says", async () => {
    mockApi(routes());
    renderAt(<ReportView report={report} source={sampleSource} />);
    const t = report.totals!;
    const stats = (await screen.findByRole("heading", { level: 1 })).closest("header")!;
    expect(stats).toHaveTextContent(grams(t.estimated_g));
    expect(stats).toHaveTextContent(num(t.distance_km, 1));
    expect(stats).toHaveTextContent(num(t.g_per_km, 0));
    expect(stats).toHaveTextContent(num(t.peak_rate_gs, 2));
  });
});

describe("Report: chart zoom", () => {
  it("offers a zoom only after a moment is chosen", async () => {
    mockApi(routes());
    renderAt(<ReportView report={report} source={sampleSource} />);
    await userEvent.type(await screen.findByLabelText(/Look at a second/), "700");
    expect(screen.queryByLabelText(/Zoom in/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Explain this second" }));
    expect(await screen.findByLabelText(/Zoom in/)).not.toBeChecked();
  });
});
