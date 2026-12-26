import { describe, expect, it } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router-dom";
import { Upload, needsConfirmation } from "./Upload";
import { ColumnMapper } from "../components/ColumnMapper";
import { renderAt, mockApi } from "../test/utils";
import { catalog, doneUpload, failedUpload, torqueCsv, torqueSuggest } from "../test/fixtures";
import { serious } from "../test/axe";
import { parseCsvHead } from "../lib/csvPeek";
import type { MappingChoice, SuggestResponse } from "../api/types";

const route = <Routes><Route path="/vehicles/:vid/upload" element={<Upload />} /></Routes>;
const file = (body = torqueCsv) => new File([body], "torque.csv", { type: "text/csv" });
const noneSaved = { match: /\/vehicles\/v1\/mappings$/, body: [] };
const suggest = (body: unknown = torqueSuggest) => ({ match: /\/mappings\/suggest$/, method: "POST", body });
const create = { match: /\/api\/v1\/mappings$/, method: "POST", status: 201, body: { mapping_id: "m1", id: "m1", vehicle_id: "v1", name: "My log format", mapping: {}, created_at: "2026-12-26T10:00:00Z" } };
const upload = { match: /\/vehicles\/v1\/uploads$/, method: "POST", status: 202, body: { upload_id: "u1", status: "validating" } };

describe("needsConfirmation", () => {
  const ok = (over: Partial<Record<string, [string, number]>> = {}): SuggestResponse => {
    const base: Record<string, [string, number]> = { time: ["DateTime", 1], speed: ["Vehicle Speed [km.h-1]", 1], rpm: ["Engine Speed [rpm]", 1], ...over } as never;
    return { ...torqueSuggest, suggestions: Object.entries(base).map(([signal, [column, confidence]]) => ({ signal, column, confidence, reason: "", unit_guess: null })) };
  };
  it("skips the screen only for the models' own names at full confidence", () => {
    expect(needsConfirmation(ok())).toBe(false);
    expect(needsConfirmation(ok({ speed: ["Speed (OBD)(mph)", 0.95] }))).toBe(true);        // different name: units may differ, so check
    expect(needsConfirmation(ok({ rpm: ["Engine Speed [rpm]", 0.6] }))).toBe(true);
    expect(needsConfirmation({ ...ok(), suggestions: ok().suggestions.slice(0, 2) })).toBe(true);
  });
});

describe("ColumnMapper", () => {
  const peek = parseCsvHead(torqueCsv);
  const mount = (over: Partial<SuggestResponse> = {}, onConfirm: (c: MappingChoice, n: string) => void = () => {}) =>
    renderAt(<ColumnMapper peek={peek} suggest={{ ...torqueSuggest, ...over }} onConfirm={onConfirm} onCancel={() => {}} />);

  it("pre-fills the suggestions, shows first values, and says which rows need a look", () => {
    mount();
    const table = screen.getByRole("table", { name: "Columns we need" });
    expect(within(table).getByLabelText("Column for Vehicle speed")).toHaveValue("Speed (OBD)(mph)");
    expect(within(table).getByLabelText("Unit of Vehicle speed")).toHaveValue("mph");
    expect(within(table).getByLabelText("First values of Speed (OBD)(mph)")).toHaveTextContent("0, 12");
    expect(within(table).getAllByText("Looks right").length).toBe(2);
    expect(within(table).getByText("Please check")).toBeInTheDocument();                    // rpm at 0.55
    expect(screen.getByText(/export from/)).toHaveTextContent("Torque");
  });
  it("sends only names and units when confirmed", async () => {
    let got: unknown = null, name = "";
    mount({}, (c, n) => { got = c; name = n; });
    await userEvent.click(screen.getByRole("button", { name: /Use these columns/ }));
    expect(got).toEqual({ time: { column: "Device Time", unit: "datetime" }, speed: { column: "Speed (OBD)(mph)", unit: "mph" }, rpm: { column: "Engine RPM(rpm)", unit: "rpm" } });
    expect(name).toBe("My log format");
  });
  it("cannot be confirmed with a required row empty, and says why", async () => {
    mount();
    await userEvent.selectOptions(screen.getByLabelText("Column for Engine speed"), "");
    expect(screen.getByRole("button", { name: /Use these columns/ })).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent(/Choose a column for each needed signal/);
  });
  it("refuses one column used for two signals", async () => {
    mount();
    await userEvent.selectOptions(screen.getByLabelText("Column for Engine speed"), "Speed (OBD)(mph)");
    expect(screen.getByRole("alert")).toHaveTextContent(/one signal only/);
    expect(screen.getByRole("button", { name: /Use these columns/ })).toBeDisabled();
  });
  it("makes the person choose a unit when the column has several and none is guessed", async () => {
    mount({ suggestions: torqueSuggest.suggestions.map((s) => (s.signal === "speed" ? { ...s, unit_guess: null } : s)) });
    expect(screen.getByLabelText("Unit of Vehicle speed")).toHaveValue("");
    expect(screen.getByRole("button", { name: /Use these columns/ })).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText("Unit of Vehicle speed"), "km/h");
    expect(screen.getByRole("button", { name: /Use these columns/ })).toBeEnabled();
  });
  it("lets optional columns be added from the file, with their own units", async () => {
    let got: MappingChoice = {};
    mount({}, (c) => { got = c; });
    await userEvent.selectOptions(screen.getByLabelText("Column for Air flow"), "Trip Distance(km)");
    await userEvent.selectOptions(screen.getByLabelText("Unit of Air flow"), "kg/h");
    await userEvent.click(screen.getByRole("button", { name: /Use these columns/ }));
    expect(got.maf.unit).toBe("kg/h");
  });
  it("treats a signal the served model reads as needed: confirm stays off until it is matched, and the row says so", async () => {
    mount({ catalog: { ...catalog, maf: { ...catalog.maf, model_needs: true } } });
    const table = screen.getByRole("table", { name: "Columns we need" });
    expect(within(table).getByLabelText("Column for Air flow")).toHaveValue("");
    expect(within(table).getByText("Missing")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Use these columns/ })).toBeDisabled();
    await userEvent.selectOptions(within(table).getByLabelText("Column for Air flow"), "Trip Distance(km)");
    await userEvent.selectOptions(within(table).getByLabelText("Unit of Air flow"), "g/s");
    expect(screen.getByRole("button", { name: /Use these columns/ })).toBeEnabled();
  });
  it("has no serious accessibility problems and keeps a real table with header cells", async () => {
    const { container } = mount();
    expect(await serious(container)).toEqual([]);
    expect(screen.getAllByRole("columnheader").length).toBeGreaterThan(4);
    expect(Object.keys(catalog).length).toBe(5);
  });
});

describe("Upload with column matching", () => {
  it("shows the screen for a file with other names, then saves the choice and uploads with its id", async () => {
    const calls = mockApi([noneSaved, suggest(), create, upload, { match: /\/uploads\/u1$/, body: doneUpload }]);
    renderAt(route, "/vehicles/v1/upload");
    await userEvent.upload(screen.getByLabelText("Choose a CSV file"), file());
    await screen.findByRole("heading", { name: "Match your columns" });
    expect(calls.some((c) => /\/uploads$/.test(c.url))).toBe(false);                           // nothing is analysed before confirming
    const sent = calls.find((c) => /suggest/.test(c.url))!;
    expect(String(sent.body)).toContain("Device Time");
    await userEvent.click(screen.getByRole("button", { name: /Use these columns/ }));
    expect(await screen.findByRole("link", { name: "Open your report" })).toBeInTheDocument();
    const up = calls.find((c) => /\/uploads$/.test(c.url))!;
    expect((up.body as FormData).get("mapping_id")).toBe("m1");
    const made = calls.find((c) => c.method === "POST" && /\/api\/v1\/mappings$/.test(c.url))!;
    expect(JSON.parse(String(made.body))).toMatchObject({ vehicle_id: "v1", name: "My log format" });
    expect(String(made.body)).not.toContain("17:07");                                         // names and units only, never readings
  });
  it("goes straight through when the file already uses the models' own names", async () => {
    const own = { ...torqueSuggest, detected_app: null, suggestions: [
      { signal: "time", column: "DateTime", confidence: 1, reason: "", unit_guess: "datetime" },
      { signal: "speed", column: "Vehicle Speed [km.h-1]", confidence: 1, reason: "", unit_guess: "km/h" },
      { signal: "rpm", column: "Engine Speed [rpm]", confidence: 1, reason: "", unit_guess: "rpm" }] };
    const calls = mockApi([noneSaved, suggest(own), upload, { match: /\/uploads\/u1$/, body: doneUpload }]);
    renderAt(route, "/vehicles/v1/upload");
    await userEvent.upload(screen.getByLabelText("Choose a CSV file"), file("DateTime,Vehicle Speed [km.h-1],Engine Speed [rpm]\n2022-01-01 10:00:00,1,800\n"));
    expect(await screen.findByRole("link", { name: "Open your report" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Match your columns" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && /\/api\/v1\/mappings$/.test(c.url))).toBe(false);
  });
  it("uses a saved column choice without reading the file", async () => {
    const calls = mockApi([{ match: /\/vehicles\/v1\/mappings$/, body: [{ id: "m9", vehicle_id: "v1", name: "My Torque log", mapping: {}, created_at: "2026-12-01T10:00:00Z" }] },
      upload, { match: /\/uploads\/u1$/, body: doneUpload }]);
    renderAt(route, "/vehicles/v1/upload");
    await userEvent.selectOptions(await screen.findByLabelText("Column choice"), "My Torque log");
    await userEvent.upload(screen.getByLabelText("Choose a CSV file"), file());
    expect(await screen.findByRole("link", { name: "Open your report" })).toBeInTheDocument();
    expect(calls.some((c) => /suggest/.test(c.url))).toBe(false);
    expect((calls.find((c) => /\/uploads$/.test(c.url))!.body as FormData).get("mapping_id")).toBe("m9");
  });
  it("opens the screen empty when nothing could be matched, and cancelling uploads nothing", async () => {
    const own = { ...torqueSuggest, suggestions: [] as never[], detected_app: null };
    const calls = mockApi([noneSaved, suggest(own), upload, { match: /\/uploads\/u1$/, body: failedUpload }]);
    renderAt(route, "/vehicles/v1/upload");
    await userEvent.upload(screen.getByLabelText("Choose a CSV file"), file("a,b\n1,2\n"));
    await screen.findByRole("heading", { name: "Match your columns" });
    expect(screen.getByRole("button", { name: /Use these columns/ })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("heading", { name: "Match your columns" })).not.toBeInTheDocument();
    expect(calls.some((c) => /\/uploads$/.test(c.url))).toBe(false);
  });
  it("after a failed upload for missing columns, 'Match the columns myself' reopens the screen with the same file", async () => {
    const own = { ...torqueSuggest, detected_app: null, suggestions: [
      { signal: "time", column: "DateTime", confidence: 1, reason: "", unit_guess: "datetime" },
      { signal: "speed", column: "Vehicle Speed [km.h-1]", confidence: 1, reason: "", unit_guess: "km/h" },
      { signal: "rpm", column: "Engine Speed [rpm]", confidence: 1, reason: "", unit_guess: "rpm" }] };
    const calls = mockApi([noneSaved, suggest(own), upload, { match: /\/uploads\/u1$/, body: failedUpload }]);
    renderAt(route, "/vehicles/v1/upload");
    await userEvent.upload(screen.getByLabelText("Choose a CSV file"), file("DateTime,Vehicle Speed [km.h-1],Engine Speed [rpm]\n2022-01-01 10:00:00,1,800\n"));
    await userEvent.click(await screen.findByRole("button", { name: "Match the columns myself" }));
    await screen.findByRole("heading", { name: "Match your columns" });
    expect(calls.filter((c) => /suggest/.test(c.url)).length).toBe(2);
    await waitFor(() => expect(screen.getByLabelText("Column for Vehicle speed")).toHaveValue("Vehicle Speed [km.h-1]"));
  });
  it("says in words that only names and units are kept", async () => {
    mockApi([noneSaved, suggest(), create, upload]);
    renderAt(route, "/vehicles/v1/upload");
    await userEvent.upload(screen.getByLabelText("Choose a CSV file"), file());
    await screen.findByRole("heading", { name: "Match your columns" });
    expect(screen.getByText(/column names and units only, never your readings/)).toBeInTheDocument();
  });
});
