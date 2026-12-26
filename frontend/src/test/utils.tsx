import type { ReactElement } from "react";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { vi } from "vitest";

export function renderAt(ui: ReactElement, path = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter></QueryClientProvider>);
}

type Route = { match: RegExp | string; method?: string; status?: number; body?: unknown; delayed?: boolean };
/** Replace fetch with canned answers. Anything unmatched fails loudly so a test never silently hits a network. */
export function mockApi(routes: Route[]) {
  const calls: { url: string; method: string; body?: unknown }[] = [];
  const f = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input), method = (init?.method ?? "GET").toUpperCase();
    calls.push({ url, method, body: init?.body });
    const r = routes.find((x) => (x.method ?? "GET") === method && (typeof x.match === "string" ? url.includes(x.match) : x.match.test(url)));
    if (!r) throw new Error(`unmocked request: ${method} ${url}`);
    if (r.delayed) await new Promise(() => {});
    return new Response(r.status === 204 ? null : JSON.stringify(r.body ?? {}), { status: r.status ?? 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", f);
  return calls;
}
