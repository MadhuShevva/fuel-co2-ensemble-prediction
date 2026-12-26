import type { ChatAnswer, CompareRow, Focus, Me, MappingChoice, Moment, Report, ReportSummary, SavedMapping, Series, SuggestResponse, UploadState, Vehicle, VehicleIn } from "./types";

// One small place for every call to the server. Errors always come back as ApiError with the server's plain-language message.
export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string, public details?: unknown) { super(message); this.name = "ApiError"; }
}

export type TokenProvider = () => Promise<string | null>;
let tokenProvider: TokenProvider = async () => null;
export function setTokenProvider(p: TokenProvider) { tokenProvider = p; }
let onUnauthorised: () => void = () => {};
export function setUnauthorisedHandler(f: () => void) { onUnauthorised = f; }

export const BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "") + "/api/v1";

async function request<T>(path: string, init: RequestInit = {}, authed = true): Promise<T> {
  const headers = new Headers(init.headers);
  if (authed) {
    const token = await tokenProvider();
    if (token) headers.set("Authorization", `Bearer ${token}`);
  }
  if (init.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  let res: Response;
  try { res = await fetch(BASE + path, { ...init, headers }); }
  catch { throw new ApiError(0, "network", "We could not reach the server. Check your connection and try again."); }
  if (res.status === 204) return undefined as T;
  let body: unknown = null;
  try { body = await res.json(); } catch { /* not JSON */ }
  if (!res.ok) {
    const e = (body as { error?: { code?: string; message?: string; details?: unknown } } | null)?.error;
    if (res.status === 401 && authed) onUnauthorised();
    throw new ApiError(res.status, e?.code ?? "error", e?.message ?? `The server answered ${res.status}.`, e?.details);
  }
  return body as T;
}

const json = (body: unknown) => ({ body: JSON.stringify(body) });
const qs = (o: Record<string, string | number | boolean | undefined>) => {
  const p = new URLSearchParams();
  Object.entries(o).forEach(([k, v]) => v !== undefined && p.set(k, String(v)));
  const s = p.toString();
  return s ? "?" + s : "";
};

export const api = {
  health: () => request<{ status: string }>("/health", {}, false),
  // public sample (no sign-in)
  sample: () => request<Report>("/sample", {}, false),
  sampleSeries: (trip_id?: string, downsample = 1) => request<Series>("/sample/series" + qs({ trip_id, downsample }), {}, false),
  sampleMoment: (trip_id: string, t: number, lime = false) => request<Moment>("/sample/moment" + qs({ trip_id, t, lime }), {}, false),
  sampleChat: (question: string, focus?: Focus) => request<ChatAnswer>("/sample/chat", { method: "POST", ...json({ question, focus }) }, false),
  // account
  me: () => request<Me>("/me"),
  updateMe: (display_name: string) => request<Me>("/me", { method: "PATCH", ...json({ display_name }) }),
  deleteAccount: () => request<{ deleted: Record<string, number>; sign_in_account_deleted?: boolean }>("/account", { method: "DELETE" }),
  // vehicles
  vehicles: () => request<Vehicle[]>("/vehicles"),
  addVehicle: (v: VehicleIn) => request<Vehicle>("/vehicles", { method: "POST", ...json(v) }),
  deleteVehicle: (id: string) => request<void>(`/vehicles/${id}`, { method: "DELETE" }),
  // column mapping
  suggestMapping: (columns: string[], sample_rows: string[][]) => request<SuggestResponse>("/mappings/suggest", { method: "POST", ...json({ columns, sample_rows }) }),
  createMapping: (vehicle_id: string, name: string, mapping: MappingChoice) => request<SavedMapping & { mapping_id: string }>("/mappings", { method: "POST", ...json({ vehicle_id, name, mapping }) }),
  mappings: (vid: string) => request<SavedMapping[]>(`/vehicles/${vid}/mappings`),
  deleteMapping: (id: string) => request<void>(`/mappings/${id}`, { method: "DELETE" }),
  // uploads and reports
  upload: (vid: string, file: File, mappingId?: string) => { const f = new FormData(); f.append("file", file); if (mappingId) f.append("mapping_id", mappingId); return request<{ upload_id: string; status: string; reused?: boolean }>(`/vehicles/${vid}/uploads`, { method: "POST", body: f }); },
  getUpload: (id: string) => request<UploadState>(`/uploads/${id}`),
  reports: (vid: string) => request<ReportSummary[]>(`/vehicles/${vid}/reports`),
  report: (id: string) => request<Report>(`/reports/${id}`),
  deleteReport: (id: string) => request<void>(`/reports/${id}`, { method: "DELETE" }),
  series: (rid: string, trip_id?: string, downsample = 1) => request<Series>(`/reports/${rid}/series` + qs({ trip_id, downsample })),
  moment: (rid: string, trip_id: string, t: number, lime = false) => request<Moment>(`/reports/${rid}/moment` + qs({ trip_id, t, lime })),
  chat: (report_id: string, question: string, focus?: Focus) => request<ChatAnswer>("/chat", { method: "POST", ...json({ report_id, question, focus }) }),
  chatHistory: (rid: string) => request<{ id: string; role: string; content: string; source: string | null; created_at: string }[]>(`/reports/${rid}/chat`),
  compare: (vehicle_id: string, report_ids: string[]) => request<CompareRow[]>("/compare" + qs({ vehicle_id, report_ids: report_ids.join(",") })),
};
