// Hand-written shapes for the API's payloads. The OpenAPI file types the request bodies (see schema.d.ts) but the responses are free-form
// dictionaries on the server side, so the shapes the screens rely on are written here from the real responses (checked in src/api/contract.test.ts).

export type Severity = "high" | "medium" | "low" | "info";
export type Tone = "praise" | "mixed" | "concern" | string;
export type VehicleClass = "Class I - HEV" | "Class I - ICEV" | "Class II";
export type FuelType = "petrol" | "diesel" | "hybrid" | "other";

export interface Me { id: string; display_name: string | null; created_at: string }

export interface Vehicle {
  id: string; name: string; vehicle_class: VehicleClass; fuel_type: FuelType; model_year: number | null;
  notes: string; keep_raw_days: number; created_at: string; warnings: string[];
}
export interface VehicleIn { name: string; vehicle_class: VehicleClass; fuel_type: FuelType; model_year?: number | null; notes?: string; keep_raw_days?: number }

export interface Problem { code: string; severity: "error" | "warning" | string; message: string; fix?: string; rows?: number[] | string; count?: number }
export interface CleaningStep { what: string; rows?: number; how?: string }
export interface Preview {
  rows: number; duration_s: number;
  columns_understood?: Record<string, boolean>;
  columns_found_as?: Record<string, string>;
  checklist?: { signal: string; present: boolean; required?: boolean }[];
  example_values?: Record<string, unknown>;
}
export type UploadStatus = "validating" | "analysing" | "done" | "failed";
export interface UploadState {
  upload_id: string; vehicle_id: string; status: UploadStatus; problems: Problem[]; cleaning_log: CleaningStep[];
  preview: Preview | Record<string, never>; report_ids: string[]; rows: number | null; created_at: string; reused?: boolean;
}

export interface Totals {
  estimated_g: number; mean_rate_gs: number; p90_rate_gs: number; peak_rate_gs: number; distance_km: number | null; g_per_km: number | null;
  seconds: number; measured_g: number | null;
}
export interface Finding { id: string; title: string; severity: Severity; detail: string; tip?: string; evidence?: Record<string, unknown> }
export interface Driver { feature: string; meaning: string; group: string; value: number | string | null; effect: number; direction: string }
export interface Reliability { model: string; evaluated_on: string; r2: number | null; mae: number | null; class_seen_in_training: boolean; plain: string }
export interface Facts {
  headline: string; tone: Tone;
  summary: { target: string; unit: string; horizon_s: number; meaning: string; seconds_analysed: number; trips: number; distance_km: number | null; total_g: number; mean_rate: number; peak_rate: number; per_km: number | null; typical_prediction: number };
  reliability: Reliability; findings: Finding[]; peak_events: PeakEvent[]; driver_groups: { group: string; mean_effect: number }[];
  global_importance: { feature: string; meaning: string; mean_abs_effect: number; share: number }[];
  measured_vs_predicted?: { rows: number; r2: number | null; mae: number | null; bias_vs_measured: number | null };
  how_to_read?: string; highest_moment?: Moment & { trip_id: string; elapsed_s: number; time: string };
  trip_facts: TripFacts; thresholds?: Record<string, unknown>;
}
export interface PeakEvent {
  trip_id: string; start_elapsed_s: number; time: string; duration_s: number; peak: number; mean: number; extra_g_vs_median: number;
  context: { speed_kmh: number; rpm: number; acceleration: number; hard_accel_share: number; idle_share: number }; drivers: Driver[]; main_cause: string;
}
export interface TripFacts {
  unit: string; totals: Record<string, number | null>; idle: { seconds: number; share: number; estimated_g_while_idle: number };
  peer?: { class: string; training_mean_rate_gs: number; training_p90_rate_gs: number; training_g_per_km: number | null; vs_peer_ratio_rate: number | null; vs_peer_ratio_per_km: number | null };
  quality: { rows_uploaded: number; rows_used: number; share_used: number; median_step_s: number; missing_share: Record<string, number>; out_of_range: Record<string, number> };
  [k: string]: unknown;
}
export interface ReportSummary {
  id: string; vehicle_id: string; upload_id: string; target: string; created_at: string; headline: string; tone: Tone; totals: Totals | null;
  model_manifest: Record<string, unknown>;
}
export interface Report extends ReportSummary { facts: Facts; trips: string[] }

export interface Series {
  trip_id: string; downsample: number; baseline_source: string; trips: string[];
  estimate: number[]; forecast: number[]; stays_as_now: number[]; measured: (number | null)[]; speed: number[]; time: number[];
}
export interface LimeItem { feature: string; meaning: string; rule: string; value: number | string | null; effect: number; direction: string }
export interface Moment {
  predicted: number; typical_prediction: number; drivers: Driver[]; caveat?: string;
  lime?: { local_r2: number | null; items: LimeItem[]; weak?: boolean } | null; lime_status?: string;
  agreement?: { shared_features: string[]; n_shared: number; n_lime: number } | null;
}
export interface ChatAnswer { answer: string; source: string; ungrounded: string[]; first_attempt_ok?: boolean | null; attempts?: number; message_id?: string; suggestions?: string[] }
export interface Focus { trip_id: string; t: number }

export interface CompareRow { id: string; target: string; created_at: string; headline: string; tone: Tone; totals: Totals | null }

// Column mapping (module 10). `catalog` comes from the server so the screen never keeps its own list of signals or units.
export interface Suggestion { signal: string; column: string; confidence: number; reason: string; unit_guess: string | null }
export interface CatalogEntry { label: string; required: boolean; model_needs: boolean; units: string[] }
export interface SuggestResponse { suggestions: Suggestion[]; unmapped_columns: string[]; missing_signals: string[]; detected_app: string | null; catalog: Record<string, CatalogEntry> }
export type MappingChoice = Record<string, { column: string; unit: string }>;
export interface SavedMapping { id: string; vehicle_id: string; name: string; mapping: MappingChoice; created_at: string }
