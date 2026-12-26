import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Compare } from "./Compare";
import { Account } from "./Account";
import { Landing } from "./Landing";
import { Vehicles } from "./Vehicles";
import { Upload } from "./Upload";
import { SignIn } from "./SignIn";
import { ReportView } from "./ReportPage";
import { AuthProvider } from "../auth/AuthProvider";
import { sampleSource } from "../data/source";
import { mockApi, renderAt } from "../test/utils";
import { serious } from "../test/axe";
import { failedUpload, hybrid, vehicle } from "../test/fixtures";
import type { CompareRow, Report, ReportSummary, Series } from "../api/types";
import reportJson from "../test/payloads/sample-report.json";
import seriesJson from "../test/payloads/sample-series.json";

beforeEach(() => { vi.unstubAllGlobals(); sessionStorage.clear(); });

const tot = (g: number, km: number) => ({ estimated_g: g, distance_km: km, g_per_km: g / km, mean_rate_gs: 1.5, p90_rate_gs: 3, peak_rate_gs: 5, seconds: 900, measured_g: null });
const mk = (id: string, day: string, g: number, km: number, target = "co2"): ReportSummary => ({ id, vehicle_id: "v1", upload_id: "u", target, created_at: `2026-12-${day}T10:00:00Z`, headline: "h", tone: "mixed", totals: tot(g, km), model_manifest: {} });
const A = mk("a", "01", 3000, 10), B = mk("b", "05", 2000, 10), C = mk("c", "09", 4500, 10), F = mk("f", "09", 800, 10, "fuel");
const cmpRows = (rs: ReportSummary[]): CompareRow[] => rs.map((r) => ({ id: r.id, target: r.target, created_at: r.created_at, headline: r.headline, tone: r.tone, totals: r.totals }));

describe("Compare", () => {
  const route = <Routes><Route path="/vehicles/:vid/compare" element={<Compare />} /></Routes>;
  it("says what is needed when there is only one trip", async () => {
    mockApi([{ match: /\/reports$/, body: [A] }]);
    renderAt(route, "/vehicles/v1/compare");
    expect(await screen.findByText("Not enough trips yet")).toBeInTheDocument();
  });
  it("compares trips of one kind, oldest to newest, naming the lowest and highest per km in words", async () => {
    const calls = mockApi([{ match: /\/reports$/, body: [C, A, B, F] }, { match: /\/compare/, body: cmpRows([A, B, C]) }]);
    renderAt(route, "/vehicles/v1/compare");
    const sec = (await screen.findByRole("heading", { name: /Per kilometre, oldest to newest/ })).closest("section")!;
    const items = within(sec).getAllByRole("listitem");
    expect(items).toHaveLength(3);
    expect(items[0]).toHaveTextContent("300 g/km");      // trip A first
    expect(items[1]).toHaveTextContent("Lowest per km"); // B
    expect(items[2]).toHaveTextContent("Highest per km");// C
    expect(calls.find((c) => /\/compare/.test(c.url))!.url).toMatch(/report_ids=a%2Cb%2Cc/);   // the fuel report was not mixed in
  });
  it("asks for at least two trips when fewer are ticked", async () => {
    mockApi([{ match: /\/reports$/, body: [A, B, C] }, { match: /\/compare/, body: cmpRows([A, B, C]) }]);
    renderAt(route, "/vehicles/v1/compare");
    await screen.findByRole("heading", { name: /Per kilometre/ });
    const boxes = screen.getAllByRole("checkbox");
    await userEvent.click(boxes[0]); await userEvent.click(boxes[1]);
    expect(await screen.findByText("Choose at least two trips.")).toBeInTheDocument();
  });
});

describe("Account", () => {
  it("saves a display name", async () => {
    const calls = mockApi([{ match: /\/me$/, body: { id: "u", display_name: "Old", created_at: "2026-12-01T00:00:00Z" } }, { match: /\/me$/, method: "PATCH", body: { id: "u", display_name: "New name", created_at: "2026-12-01T00:00:00Z" } }]);
    renderAt(<AuthProvider><Account /></AuthProvider>);
    const input = await screen.findByLabelText("Display name");
    await userEvent.clear(input); await userEvent.type(input, "New name");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(JSON.parse(String(calls.find((c) => c.method === "PATCH")!.body))).toEqual({ display_name: "New name" }));
  });
  it("will not delete the account until the word is typed, then deletes and returns home", async () => {
    const calls = mockApi([{ match: /\/me$/, body: { id: "u", display_name: "x", created_at: "2026-12-01T00:00:00Z" } }, { match: /\/account$/, method: "DELETE", body: { deleted: { vehicles: 1 } } }]);
    renderAt(<AuthProvider><Routes><Route path="/account" element={<Account />} /><Route path="/" element={<p>Home page</p>} /></Routes></AuthProvider>, "/account");
    const btn = await screen.findByRole("button", { name: "Delete everything" });
    expect(btn).toBeDisabled();
    await userEvent.type(screen.getByLabelText(/Type/), "delete");
    expect(btn).toBeEnabled();
    await userEvent.click(btn);
    expect(await screen.findByText("Home page")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "DELETE")).toBe(true);
  });
  it("shows the server's message if the deletion fails and stays on the page", async () => {
    mockApi([{ match: /\/me$/, body: { id: "u", display_name: "x", created_at: "2026-12-01T00:00:00Z" } }, { match: /\/account$/, method: "DELETE", status: 500, body: { error: { code: "internal", message: "We could not delete everything. Nothing was removed; try again." } } }]);
    renderAt(<AuthProvider><Account /></AuthProvider>);
    await userEvent.type(await screen.findByLabelText(/Type/), "delete");
    await userEvent.click(screen.getByRole("button", { name: "Delete everything" }));
    expect(await screen.findByText(/Nothing was removed/)).toBeInTheDocument();
  });
});

describe("Accessibility (structure and names; contrast is checked in the browser)", () => {
  it("landing page", async () => {
    mockApi([{ match: /\/sample$/, body: reportJson }]);
    const { container } = renderAt(<AuthProvider><Landing /></AuthProvider>);
    await screen.findByText((reportJson as unknown as Report).headline);
    expect(await serious(container)).toEqual([]);
  });
  it("sign-in", async () => {
    const { container } = renderAt(<AuthProvider><SignIn /></AuthProvider>);
    await screen.findByRole("heading", { name: "Developer sign-in" });
    expect(await serious(container)).toEqual([]);
  });
  it("vehicles with warnings and the add form", async () => {
    mockApi([{ match: /\/vehicles$/, body: [vehicle, hybrid] }]);
    const { container } = renderAt(<Vehicles />);
    await userEvent.click(await screen.findByRole("button", { name: /Add a vehicle/ }));
    expect(await serious(container)).toEqual([]);
  });
  it("upload with a failed file", async () => {
    mockApi([{ match: /\/uploads$/, method: "POST", status: 202, body: { upload_id: "u2", status: "validating" } }, { match: /\/uploads\/u2$/, body: failedUpload }]);
    const { container } = renderAt(<Routes><Route path="/vehicles/:vid/upload" element={<Upload />} /></Routes>, "/vehicles/v1/upload");
    await userEvent.upload(screen.getByLabelText("Choose a CSV file"), new File(["a,b\n1,2\n"], "t.csv", { type: "text/csv" }));
    await screen.findByRole("alert", { name: /Problems that stopped/ });
    expect(await serious(container)).toEqual([]);
  });
  it("the full report with a moment, the chat and the second-opinion block open", async () => {
    mockApi([{ match: /\/sample\/series/, body: seriesJson as unknown as Series }, { match: /\/sample\/moment/, body: { predicted: 4.6, typical_prediction: 1.1, drivers: [{ feature: "f", meaning: "air intake flow", group: "g", value: 1, effect: 0.5, direction: "raises" }], lime: { local_r2: 0.2, items: [{ feature: "f", meaning: "air intake flow", effect: 0.4 }], weak: true }, agreement: { n_shared: 1, n_lime: 1, shared_features: ["f"] }, elapsed_s: 700, time: "13:50:00" } }]);
    const { container } = renderAt(<ReportView report={reportJson as unknown as Report} source={sampleSource} />);
    await userEvent.type(await screen.findByLabelText(/Look at a second/), "700");
    await userEvent.click(screen.getByRole("button", { name: "Explain this second" }));
    await userEvent.click(await screen.findByRole("button", { name: "Check with a second method" }));
    await screen.findByText(/LIME’s local fit here is weak/);
    expect(await serious(container)).toEqual([]);
  });
});
