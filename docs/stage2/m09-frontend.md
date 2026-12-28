# M9: Frontend (React, Vite, TypeScript)

> **Status of the code (28 Dec 2026):** this module's code is not on `main`. It is kept, tested, on the branch `archive/stage2-full` (commit `b2a2d6e`). This file is the specification and the record of what was built and what was left open. Paths such as `src/fuelco2/...`, `backend/...`, `frontend/...`, `evals/...` and `make eval-mN` refer to that branch.

**Depends on:** M6 (OpenAPI client), M7 (auth). **Used by:** end users.

## Purpose

A clear, honest interface: sign in, add a vehicle, upload a log, read a report that says what stands out and why, ask questions, compare trips. It must be useful to someone who knows nothing about machine learning.

## Status

Not started. Design principles and screens are defined here; the API contract comes from M6.

## Scope

In: the screens below, an API client generated from the OpenAPI file, charts, accessibility, mobile layout, error and empty states, a sample report that works without login.
Out: native apps, offline mode, live OBD capture.

## Screens

| Screen | Content |
|---|---|
| Landing | one-sentence purpose, "try the sample" button, sign in |
| Vehicles | list, add (name, class explained in plain words, fuel type), delete |
| Upload | drop zone, checklist of expected signals, progress with stage names (checking, cleaning, estimating, explaining), problems shown with fixes |
| Report | headline and tone, totals (CO₂ or fuel, per km, duration), findings ranked with severity, the time-series chart (estimate, 5-second forecast, "stays as now" line, measured line if available), driver-group bar chart, peer comparison, data-quality box |
| Moment | click on the chart: the clicked second, the plain-language drivers (SHAP groups), optional LIME agreement, "why was this high?" shortcut that sends the question to the chatbot with the moment attached |
| Chat | side panel with the grounded chatbot, source badge (model or rules), suggested questions, "I can only talk about this report" empty-state text |
| Compare | trips of one vehicle over time: totals per trip, trend, best and worst trip |
| Account | profile, delete data, delete account |

Every number on screen comes from the API; the UI formats but never computes new numbers except unit conversion and percentages of two displayed values (tested).

## Design principles

1. Say what the app is not: not a fault diagnosis, estimates not measurements, with a short "How reliable is this?" panel that shows the held-out accuracy of the model for the vehicle class (from `model_manifest`).
2. The report opens with the answer (headline), then the evidence, then the detail.
3. Never colour alone: severity uses icon, label and colour; charts pass a colour-blind check.
4. Plain words: a glossary tooltip for every technical term ("idle", "cold start", "driver group").
5. Fast first view: the sample report loads in under 2 s on a mid-range phone.
6. Honest states: loading skeletons, "this took longer than usual", "we could not read this file because ...".

## Technology

React 18, TypeScript, Vite, TanStack Query for data, a small chart library (uPlot or Recharts) with downsampling to at most 1,500 points per series, Supabase JS for auth only, generated API client, Vitest and React Testing Library, Playwright for end-to-end, ESLint and axe for accessibility checks.

## Evaluation

| Check | Gate |
|---|---|
| Component tests | every screen renders loading, empty, error and success states from fixtures |
| End to end (Playwright) | sign up, add vehicle, upload the sample log, see the report, click a moment, ask three questions, delete the report: all pass in CI against the local stack |
| Accessibility | axe finds no serious or critical issues on every screen; keyboard-only run through the main path; contrast at least 4.5:1 |
| Performance (Lighthouse on the sample report, mobile profile) | performance at least 85, first contentful paint under 2 s on the free host |
| Number integrity | an automated test compares every number rendered on the report screen with the API payload |
| Responsive | no horizontal scroll at 360 px width on all screens |
| Usability | five people who did not build it complete "upload this file and tell me the worst finding" unaided in under 5 minutes; record time and errors (small study; list what confused them and what was changed) |

## Acceptance tests

`report.spec.ts` (renders each finding, severity, tone), `chart.spec.ts` (series lengths, downsampling keeps extremes), `chat.spec.ts` (shows source badge, refusal text), `upload.spec.ts` (problem display), `a11y.spec.ts`, `e2e/main-path.spec.ts`.

## Tasks

1. Scaffold, generated client, auth screens and routing (1 day).
2. Vehicles and upload with problem display (1.5 days).
3. Report screen with chart and findings (2 days).
4. Moment panel and chat panel (1.5 days).
5. Compare and account screens (1 day).
6. Accessibility, responsive pass, performance (1 day).
7. Playwright main path and the usability session (1 day).

## Risks

* Chart performance on long trips: downsample on the server with min-max buckets so extremes are kept.
* Over-explaining: three levels of detail (headline, findings, advanced) with the advanced level collapsed.
* A polished UI can hide model limits: the reliability panel is part of the report, not an optional link.


## As built (slice 1 of 3)

Done: scaffold and tooling, theme, API client and types, sign-in (developer mode and Supabase mode), landing, vehicles, vehicle page, upload with stage progress and problem list, a minimal report headline. See the DEVLOG entry "M9 Frontend, slice 1 of 3" for checks and the two deviations (three upload stages; developer sign-in only outside production builds). Everything else in this spec is still open and is built in slices 2 and 3.

## As built (slice 2 of 3)

Done: report screen, chart with show/hide, zoom and keyboard alternatives, moment panel with the LIME check, chat panel, number-integrity and down-sampling tests, delete report. See the DEVLOG entry "M9 Frontend, slice 2 of 3" for results and the two deviations (driver groups drawn as an accessible list; down-sampling in the browser). Still open: compare, account, axe, 360 px, Playwright main path, Lighthouse, usability study.


## As built (slice 3 of 3)

Done: compare screen (pick trips of one target, per-kilometre bars and a table, lowest and highest named in words), account screen (display name; delete data and account behind a typed word), the accessibility checks (axe, in components and in a real browser, contrast included), the 360 px pass, the Playwright main path, the Lighthouse run and `evals/run_m9.py` (`make eval-m9`). Results: ../../evals/REPORT.md (`evals/REPORT.md` on the archive branch), DEVLOG entry "M9 Frontend, slice 3 of 3".

Acceptance-test names in this spec were written before the code. What exists, honestly mapped:

| Spec name | What it became |
|---|---|
| `report.spec.ts`, `chart.spec.ts`, `chat.spec.ts` | `frontend/src/pages/report.test.tsx` (findings, severity, tone, chart, moment, chat label and refusal, number integrity) and `frontend/src/lib/downsample.test.ts` |
| `upload.spec.ts` | `frontend/src/pages/pages.test.tsx` (upload states and problem display) |
| `a11y.spec.ts` | `frontend/e2e/a11y.spec.ts` (real Chrome, axe on every screen) plus structure checks in `frontend/src/pages/more.test.tsx` |
| `e2e/main-path.spec.ts` | `frontend/e2e/main-path.spec.ts` (3 tests), and `frontend/e2e/responsive.spec.ts` for 360 px |

Still open, by design: the five-person usability study, sign-in with a real Supabase project, Lighthouse on the deployed host, and a manual screen-reader pass (automated checks find only part of what a screen-reader user meets). Run the browser tests with `make eval-m9` (needs `make web-install`, Chrome and the model bundles).
