import { api } from "../api/client";
import type { ChatAnswer, Focus, Moment, Report, Series } from "../api/types";

// The sample report and a signed-in user's report share every screen; only the calls differ. A source hides that difference.
export interface ReportSource {
  key: string;
  isSample: boolean;
  report: () => Promise<Report>;
  series: (trip: string | undefined, block: number) => Promise<Series>;
  moment: (trip: string, t: number, lime: boolean) => Promise<Moment & { elapsed_s?: number; time?: string }>;
  ask: (question: string, focus?: Focus) => Promise<ChatAnswer>;
  history?: () => Promise<{ role: string; content: string; source?: string | null }[]>;
}

export const sampleSource: ReportSource = {
  key: "sample", isSample: true,
  report: () => api.sample(),
  series: (trip, block) => api.sampleSeries(trip, block),
  moment: (trip, t, lime) => api.sampleMoment(trip, t, lime),
  ask: (q, focus) => api.sampleChat(q, focus),
};

export const reportSource = (rid: string): ReportSource => ({
  key: rid, isSample: false,
  report: () => api.report(rid),
  series: (trip, block) => api.series(rid, trip, block),
  moment: (trip, t, lime) => api.moment(rid, trip, t, lime),
  ask: (q, focus) => api.chat(rid, q, focus),
  history: () => api.chatHistory(rid) as Promise<{ role: string; content: string; source?: string | null }[]>,
});
