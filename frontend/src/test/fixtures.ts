import type { Report, Vehicle, UploadState } from "../api/types";

export const vehicle: Vehicle = { id: "v1", name: "Family hatchback", vehicle_class: "Class I - ICEV", fuel_type: "petrol", model_year: 2016, notes: "", keep_raw_days: 30, created_at: "2026-12-01T10:00:00Z", warnings: [] };
export const hybrid: Vehicle = { ...vehicle, id: "v2", name: "Hybrid", vehicle_class: "Class I - HEV", fuel_type: "hybrid", warnings: ["For hybrids the model often under-estimates emissions because the engine is off for long stretches. Read the totals as a lower bound."] };

export const sampleReport = {
  id: "sample", vehicle_id: "x", upload_id: "x", target: "co2", created_at: "2026-12-01T10:00:00Z", headline: "2 main issues: Long idling and hard accelerations",
  tone: "mixed",
  totals: { estimated_g: 12345.678, mean_rate_gs: 2.4567, p90_rate_gs: 3.9876, peak_rate_gs: 6.1, distance_km: 41.23, g_per_km: 299.4, seconds: 5000, measured_g: null },
  model_manifest: {}, trips: ["t1"], facts: {} as never,
} as unknown as Report;

export const doneUpload: UploadState = { upload_id: "u1", vehicle_id: "v1", status: "done", problems: [], cleaning_log: [{ what: "Removed duplicate rows", rows: 3, how: "kept the first" }], preview: { rows: 400, duration_s: 399 }, report_ids: ["r1"], rows: 400, created_at: "2026-12-26T10:00:00Z" };
export const failedUpload: UploadState = { ...doneUpload, status: "failed", report_ids: [], cleaning_log: [], problems: [{ code: "missing_columns", severity: "error", message: "We could not find the engine speed column.", fix: "Add a column named “Engine Speed [rpm]”, or rename yours." }] };

// Column mapping (module 10): a catalog like the server's, and the answer for a Torque-style file with its own column names.
export const catalog = {
  time: { label: "Time", required: true, model_needs: true, units: ["datetime", "s", "ms"] },
  speed: { label: "Vehicle speed", required: true, model_needs: true, units: ["km/h", "mph", "m/s"] },
  rpm: { label: "Engine speed", required: true, model_needs: true, units: ["rpm"] },
  maf: { label: "Air flow", required: false, model_needs: false, units: ["g/s", "kg/h", "lb/min"] },
  fuel_rate: { label: "Fuel rate", required: false, model_needs: false, units: ["g/s", "L/h"] },
};
export const torqueSuggest = {
  suggestions: [
    { signal: "time", column: "Device Time", confidence: 0.93, reason: "Name says device time.", unit_guess: "datetime" },
    { signal: "speed", column: "Speed (OBD)(mph)", confidence: 0.95, reason: "Name says speed, in mph.", unit_guess: "mph" },
    { signal: "rpm", column: "Engine RPM(rpm)", confidence: 0.55, reason: "Name looks like engine speed but is not exact.", unit_guess: "rpm" },
  ],
  unmapped_columns: ["Trip Distance(km)"], missing_signals: [], detected_app: "Torque", catalog,
};
export const torqueCsv = "Device Time,Speed (OBD)(mph),Engine RPM(rpm),Trip Distance(km)\n18-Feb-2022 17:07:52.743,0,850,0\n18-Feb-2022 17:07:53.743,12,1500,0.01\n";
