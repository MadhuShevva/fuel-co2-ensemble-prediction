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
