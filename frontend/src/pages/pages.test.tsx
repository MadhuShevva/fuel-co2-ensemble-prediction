import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { Landing } from "./Landing";
import { Vehicles } from "./Vehicles";
import { Upload, STAGES, stageIndex } from "./Upload";
import { SignIn } from "./SignIn";
import { AuthProvider } from "../auth/AuthProvider";
import { mockApi, renderAt } from "../test/utils";
import { doneUpload, failedUpload, hybrid, sampleReport, vehicle } from "../test/fixtures";

beforeEach(() => { vi.unstubAllGlobals(); sessionStorage.clear(); });

describe("Landing: loading, error and success states", () => {
  it("shows a loading note, then the real sample numbers", async () => {
    mockApi([{ match: "/sample", body: sampleReport }]);
    renderAt(<AuthProvider><Landing /></AuthProvider>);
    expect(screen.getByText(/Loading the sample/)).toBeInTheDocument();
    expect(await screen.findByText(sampleReport.headline)).toBeInTheDocument();
    expect(screen.getByText("12.35 kg")).toBeInTheDocument();           // 12345.678 g shown as kg (unit conversion only)
    expect(screen.getByRole("link", { name: /Try the sample report/ })).toHaveAttribute("href", "/sample");
  });
  it("shows the server's plain message and a retry when the sample cannot load", async () => {
    mockApi([{ match: "/sample", status: 503, body: { error: { code: "unavailable", message: "The models are still starting. Try again in a minute." } } }]);
    renderAt(<AuthProvider><Landing /></AuthProvider>);
    expect(await screen.findByRole("alert")).toHaveTextContent("The models are still starting");
    expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
  });
});

describe("Vehicles", () => {
  it("shows an empty state that explains what to do", async () => {
    mockApi([{ match: "/vehicles", body: [] }]);
    renderAt(<Vehicles />);
    expect(await screen.findByText("No vehicles yet")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Add a vehicle/ })).toBeInTheDocument();
  });
  it("lists vehicles with their warnings", async () => {
    mockApi([{ match: "/vehicles", body: [vehicle, hybrid] }]);
    renderAt(<Vehicles />);
    expect(await screen.findByRole("link", { name: "Family hatchback" })).toBeInTheDocument();
    expect(screen.getByText(/lower bound/)).toBeInTheDocument();
  });
  it("adds a car from the lists: the type and the name follow the car, the year is required, and the request carries exactly what was chosen", async () => {
    const calls = mockApi([{ match: /\/vehicles$/, body: [] }, { match: /\/vehicles$/, method: "POST", status: 201, body: vehicle }]);
    renderAt(<Vehicles />);
    await userEvent.click(await screen.findByRole("button", { name: /Add a vehicle/ }));
    const save = screen.getByRole("button", { name: "Save vehicle" });
    expect(save).toBeDisabled();
    await userEvent.selectOptions(screen.getByLabelText("Make"), "Hyundai");
    await userEvent.selectOptions(screen.getByLabelText("Model"), "Creta");
    expect(screen.getByLabelText("Name")).toHaveValue("Hyundai Creta");
    expect(screen.getByLabelText(/Type of vehicle/)).toHaveValue("Class II");        // an SUV is the larger-vehicle class
    expect(screen.getByRole("option", { name: /hybrid car \(engine plus battery\)/ })).toBeInTheDocument();
    expect(save).toBeDisabled();                                                      // no year yet: not optional
    await userEvent.selectOptions(screen.getByLabelText("Fuel"), "diesel");
    expect(screen.getByRole("note")).toHaveTextContent(/petrol vehicles only/);
    await userEvent.selectOptions(screen.getByLabelText("Model year"), "2021");
    await userEvent.click(save);
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.method === "POST")!.body))).toEqual({ name: "Hyundai Creta", vehicle_class: "Class II", fuel_type: "diesel", model_year: 2021 });
  });
  it("a hybrid model gets the hybrid type; a hand-changed type and name are kept when the car changes", async () => {
    mockApi([{ match: /\/vehicles$/, body: [] }]);
    renderAt(<Vehicles />);
    await userEvent.click(await screen.findByRole("button", { name: /Add a vehicle/ }));
    await userEvent.selectOptions(screen.getByLabelText("Make"), "Toyota");
    await userEvent.selectOptions(screen.getByLabelText("Model"), "Prius");
    expect(screen.getByLabelText("Fuel")).toHaveValue("hybrid");                    // the only fuel the Prius is sold with in the list
    expect(screen.getByLabelText(/Type of vehicle/)).toHaveValue("Class I - HEV");
    await userEvent.clear(screen.getByLabelText("Name")); await userEvent.type(screen.getByLabelText("Name"), "Dad's Prius");
    await userEvent.selectOptions(screen.getByLabelText(/Type of vehicle/), "Class II");
    await userEvent.selectOptions(screen.getByLabelText("Model"), "Camry");
    expect(screen.getByLabelText("Name")).toHaveValue("Dad's Prius");
    expect(screen.getByLabelText(/Type of vehicle/)).toHaveValue("Class II");
  });
  it("a car that is not listed is described by type and fuel", async () => {
    const calls = mockApi([{ match: /\/vehicles$/, body: [] }, { match: /\/vehicles$/, method: "POST", status: 201, body: vehicle }]);
    renderAt(<Vehicles />);
    await userEvent.click(await screen.findByRole("button", { name: /Add a vehicle/ }));
    await userEvent.selectOptions(screen.getByLabelText("Make"), "My car is not listed");
    expect(screen.queryByLabelText("Model")).not.toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText(/Type of vehicle/), "Class I - ICEV");
    await userEvent.selectOptions(screen.getByLabelText("Model year"), "2012");
    await userEvent.type(screen.getByLabelText("Name"), "Old banger");
    await userEvent.click(screen.getByRole("button", { name: "Save vehicle" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.method === "POST")!.body))).toEqual({ name: "Old banger", vehicle_class: "Class I - ICEV", fuel_type: "petrol", model_year: 2012 });
  });
  it("start from a driving log: the file is checked in the browser, the car is still asked for, and saving goes on to the upload with that file", async () => {
    const calls = mockApi([{ match: /\/vehicles$/, body: [] }, { match: /\/vehicles$/, method: "POST", status: 201, body: vehicle }]);
    renderAt(<Vehicles />);
    await userEvent.click(await screen.findByRole("button", { name: /Add a vehicle/ }));
    await userEvent.click(screen.getByRole("radio", { name: /Start from a driving log/ }));
    const save = screen.getByRole("button", { name: /Save vehicle and upload the log/ });
    expect(save).toBeDisabled();
    await userEvent.upload(screen.getByLabelText(/Driving log/), new File(["DateTime,Speed\n2022-01-01 10:00:00,10\n"], "trip.csv", { type: "text/csv" }));
    expect(await screen.findByRole("status")).toHaveTextContent(/trip\.csv .* 2 columns/);
    await userEvent.selectOptions(screen.getByLabelText("Make"), "Maruti Suzuki");
    await userEvent.selectOptions(screen.getByLabelText("Model"), "Swift");
    await userEvent.selectOptions(screen.getByLabelText("Model year"), "2019");
    await userEvent.click(save);
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.method === "POST")!.body))).toEqual({ name: "Maruti Suzuki Swift", vehicle_class: "Class I - ICEV", fuel_type: "petrol", model_year: 2019 });
  });
  it("refuses a log that is not a CSV and keeps the save button off", async () => {
    mockApi([{ match: /\/vehicles$/, body: [] }]);
    renderAt(<Vehicles />);
    await userEvent.click(await screen.findByRole("button", { name: /Add a vehicle/ }));
    await userEvent.click(screen.getByRole("radio", { name: /Start from a driving log/ }));
    await userEvent.upload(screen.getByLabelText(/Driving log/), new File(["x"], "trip.pdf", { type: "application/pdf" }), { applyAccept: false });
    expect(await screen.findByRole("alert")).toHaveTextContent(/CSV/);
    expect(screen.getByRole("button", { name: /Save vehicle and upload the log/ })).toBeDisabled();
  });
  it("asks before deleting", async () => {
    const calls = mockApi([{ match: /\/vehicles$/, body: [vehicle] }, { match: /\/vehicles\/v1$/, method: "DELETE", status: 204 }]);
    renderAt(<Vehicles />);
    await userEvent.click(await screen.findByRole("button", { name: "Delete Family hatchback" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    await userEvent.click(screen.getByRole("button", { name: /Yes, delete it and its reports/ }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE")).toBe(true));
  });
});

describe("Upload", () => {
  const route = <Routes><Route path="/vehicles/:vid/upload" element={<Upload />} /></Routes>;
  const csv = (name = "trip.csv", body = "DateTime,Vehicle Speed [km.h-1],Engine Speed [rpm]\n2022-01-01 10:00:00,10,900\n") => new File([body], name, { type: "text/csv" });
  const saved = { match: /\/vehicles\/v1\/mappings$/, body: [] };                                    // no saved column choices
  const plain = { match: /\/mappings\/suggest$/, method: "POST", body: { suggestions: [
    { signal: "time", column: "DateTime", confidence: 1, reason: "", unit_guess: "datetime" },
    { signal: "speed", column: "Vehicle Speed [km.h-1]", confidence: 1, reason: "", unit_guess: "km/h" },
    { signal: "rpm", column: "Engine Speed [rpm]", confidence: 1, reason: "", unit_guess: "rpm" }], unmapped_columns: [], missing_signals: [], detected_app: null, catalog: {} } };

  it("lists what the file needs before any upload", () => {
    mockApi([]);
    renderAt(route, "/vehicles/v1/upload");
    const need = screen.getByRole("list", { name: "Required columns" });
    expect(within(need).getByText(/Engine speed/)).toBeInTheDocument();
  });
  it("refuses a non-CSV file in the browser, in words, without calling the server", async () => {
    const calls = mockApi([saved]);
    renderAt(route, "/vehicles/v1/upload");
    await userEvent.upload(screen.getByLabelText("Choose a CSV file"), new File(["x"], "photo.png", { type: "image/png" }), { applyAccept: false });
    expect(await screen.findByRole("alert")).toHaveTextContent("Please choose a CSV file");
    expect(calls.filter((c) => c.method !== "GET")).toHaveLength(0);
  });
  it("refuses an oversize file with its size and the limit", async () => {
    const calls = mockApi([saved]);
    renderAt(route, "/vehicles/v1/upload");
    const big = csv("big.csv"); Object.defineProperty(big, "size", { value: 30 * 1048576 });
    await userEvent.upload(screen.getByLabelText("Choose a CSV file"), big);
    expect(await screen.findByRole("alert")).toHaveTextContent(/30 MB.*limit is 25 MB/);
    expect(calls.filter((c) => c.method !== "GET")).toHaveLength(0);
  });
  it("starts on the file carried over from \"Start from a driving log\", once, with no second file choice", async () => {
    const calls = mockApi([saved, plain,
      { match: /\/vehicles\/v1\/uploads$/, method: "POST", status: 202, body: { upload_id: "u1", status: "validating" } },
      { match: /\/uploads\/u1$/, body: doneUpload },
    ]);
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={[{ pathname: "/vehicles/v1/upload", state: { file: csv("carried.csv") } }]}>{route}</MemoryRouter></QueryClientProvider>);
    expect(await screen.findByRole("link", { name: "Open your report" })).toHaveAttribute("href", "/reports/r1");
    expect(calls.filter((c) => c.method === "POST" && /uploads$/.test(c.url))).toHaveLength(1);
  });
  it("uploads, follows the stages and links to the report when done", async () => {
    mockApi([saved, plain,
      { match: /\/vehicles\/v1\/uploads$/, method: "POST", status: 202, body: { upload_id: "u1", status: "validating" } },
      { match: /\/uploads\/u1$/, body: doneUpload },
    ]);
    renderAt(route, "/vehicles/v1/upload");
    await userEvent.upload(screen.getByLabelText("Choose a CSV file"), csv());
    expect(await screen.findByRole("link", { name: "Open your report" })).toHaveAttribute("href", "/reports/r1");
    STAGES.forEach((s) => expect(screen.getByText(new RegExp(s))).toBeInTheDocument());
    expect(screen.getByText(/Removed duplicate rows/)).toBeInTheDocument();
  });
  it("shows what failed and what to do about it", async () => {
    mockApi([saved, plain,
      { match: /\/vehicles\/v1\/uploads$/, method: "POST", status: 202, body: { upload_id: "u2", status: "validating" } },
      { match: /\/uploads\/u2$/, body: failedUpload },
    ]);
    renderAt(route, "/vehicles/v1/upload");
    await userEvent.upload(screen.getByLabelText("Choose a CSV file"), csv());
    const box = await screen.findByRole("alert", { name: /Problems that stopped/ });
    expect(box).toHaveTextContent("We could not find the engine speed column.");
    expect(box).toHaveTextContent("What to do:");
    expect(screen.queryByRole("link", { name: "Open your report" })).not.toBeInTheDocument();
  });
  it("shows the server's own words when the upload itself is refused", async () => {
    mockApi([saved, plain, { match: /\/uploads$/, method: "POST", status: 422, body: { error: { code: "not_csv", message: "That does not look like a CSV file." } } }]);
    renderAt(route, "/vehicles/v1/upload");
    await userEvent.upload(screen.getByLabelText("Choose a CSV file"), csv());
    expect(await screen.findByText("That does not look like a CSV file.")).toBeInTheDocument();
  });
  it("maps server states to stages", () => {
    expect(stageIndex(null)).toBe(0);
    expect(stageIndex({ status: "validating" })).toBe(0);
    expect(stageIndex({ status: "analysing" })).toBe(2);
    expect(stageIndex({ status: "done" })).toBe(3);
  });
});

describe("Sign-in (developer mode)", () => {
  it("needs a name, then signs in and stores only the name in session storage", async () => {
    renderAt(<AuthProvider><Routes><Route path="/sign-in" element={<SignIn />} /><Route path="/vehicles" element={<p>Vehicles page</p>} /></Routes></AuthProvider>, "/sign-in");
    await screen.findByRole("heading", { name: "Developer sign-in" });
    await userEvent.type(screen.getByLabelText("Test user name"), "Alice!");
    await userEvent.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByText("Vehicles page")).toBeInTheDocument();
    expect(sessionStorage.getItem("fuelprint.dev-user")).toBe("alice");
  });
});
