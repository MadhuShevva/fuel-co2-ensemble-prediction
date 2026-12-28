# M6: Backend API and report store

> **Status of the code (28 Dec 2026):** M6 is back on `main`, restored from its own commit on the archive branch (`4e2f760`), not from the final integrated version, so it stands alone: `backend/fuelco2_api/` (settings, errors, auth, local store, pipeline, app, sample), `src/fuelco2/ingest.py` (the interim ingest described below), `tests/api/`, `tests/test_ingest.py`, `evals/run_m6.py`, `backend/openapi.json`, `make api`, `make eval-m6`, `make install-stage2`. Accounts and vehicles with Supabase (M7), the fuller upload validator (M8), column mapping (M10) and the frontend (M9) are still only on `archive/stage2-full`.

**Depends on:** M1 to M5, M7, M8. **Used by:** M9.

## Purpose

A FastAPI service that owns the pipeline: it accepts an uploaded log for one of the user's vehicles, runs it through validation, analysis, models,
explanations and diagnosis, stores a report, and serves the report, its time series, per-moment explanations and chat. It is also the **single source of truth for the contract** (OpenAPI).

## Status

Built and evaluated (see [DEVLOG](../DEVLOG.md) and `evals/REPORT.md`). Code: `backend/fuelco2_api/` (settings, errors, auth, store, pipeline, app, sample), `src/fuelco2/ingest.py`, tests in `tests/api/` and `tests/test_ingest.py`. Run it with `make api`.

What differs from the first draft of this spec, and why:

* **Local store.** `LocalStore` (SQLite plus files, owner-scoped on every query) implements the `Store` interface for development and for a single-container deployment. The Supabase implementation, its row-level security and the two-real-user isolation test are **M7**; they cannot run here.
* **Development auth.** `AUTH_MODE=dev` accepts `Bearer dev:<user>`; the settings refuse it when `ENVIRONMENT=production`. `AUTH_MODE=jwt` verifies HS256 or JWKS tokens (PyJWT). The JWKS path is tested only with locally signed tokens.
* **Ingest is interim.** `ingest.py` does container checks, delimiter, BOM, encoding, decimal commas, row and size limits, required columns and sampling rate. Resampling, range and gap reports and the 40-file corpus are **M8**.
* **Idempotence returns 200.** Uploading the same bytes again for the same vehicle returns 200 with `reused: true` and the same upload and reports (first upload is 202).
* **Added endpoints.** `POST /sample/chat`, `/sample/series`, `/sample/moment`, vehicle CRUD and `DELETE /account` (removes every row and file of the user).
* **Moment endpoint** explains the *estimate* model only: exact SHAP of one stored feature row (float64 features are kept per report in `features.npz`; this is the storage cost for a 200,000-row file). Forecast explanations stay out of the click path because of the M3 runtime result.
* **Limits.** Upload and chat rate limits are environment variables (`UPLOAD_RATE_PER_HOUR`, `CHAT_RATE_PER_HOUR`, `SAMPLE_CHAT_RATE_PER_HOUR`). The job limit is soft (120 s, checked between steps; a running thread cannot be killed). Raw uploads are deleted after processing unless the vehicle sets `keep_raw_days`.
* **A fuel report needs a fuel column** for the forecast model; when it is missing the CO₂ report is stored and the response carries a `no_fuel_report` warning.
* **Not done here:** Supabase store and isolation test (M7), TypeScript client generation (M9), expiry job for kept uploads, uploads inside the load test, a memory measurement for a 512 MB host.

## Scope

In: REST endpoints below, JWT verification of Supabase tokens, owner-scoped queries, background processing of uploads, report storage, OpenAPI file, request limits, structured logs.
Out: user management (Supabase), the frontend, column mapping (M10; the API accepts an optional `mapping_id` from the start).

## Contract (v1)

All paths start with `/api/v1`. All except `/health` and `/sample` need `Authorization: Bearer <Supabase access token>`.

| Method | Path | Purpose | Success |
|---|---|---|---|
| GET | `/health` | liveness, model manifest summary, package version | 200 |
| GET | `/vehicles`, POST `/vehicles`, PATCH/DELETE `/vehicles/{id}` | vehicle CRUD (M7) | 200/201/204 |
| POST | `/vehicles/{id}/uploads` | multipart CSV (max 25 MB, 200,000 rows), optional `mapping_id` | 202 `{upload_id, status}` |
| GET | `/uploads/{id}` | status `queued | validating | analysing | done | failed` with `problems[]` | 200 |
| GET | `/vehicles/{id}/reports` | list with headline, tone, totals, date | 200 |
| GET | `/reports/{id}` | full `facts` JSON (M2 to M4) plus model manifest | 200 |
| GET | `/reports/{id}/series?trip_id=&downsample=` | arrays: time, estimate, forecast, stays_as_now, measured (if any), speed | 200 |
| GET | `/reports/{id}/moment?trip_id=&t=&lime=` | M3 payload | 200 |
| POST | `/chat` | M5 request and response | 200 |
| GET | `/reports/{id}/chat` | stored conversation | 200 |
| DELETE | `/reports/{id}` | delete report, series, contributions, messages | 204 |
| GET | `/sample` | cached report of the bundled sample trip, no login | 200 |
| GET | `/compare?vehicle_id=&report_ids=` | trip-by-trip comparison of totals (M9 chart) | 200 |

Errors use one shape: `{"error": {"code": "unsupported_columns", "message": "...plain words...", "details": {...}}}` with codes
`unauthorised`, `not_found`, `too_large`, `not_csv`, `missing_columns`, `bad_sampling_rate`, `too_few_rows`, `unsupported_vehicle_class`, `rate_limited`, `internal`, and since M8 `bad_numbers`, `too_many_out_of_range`, `no_movement`, `constant_signal`.
Plain-language messages are part of the contract and tested.

## Data

Tables are defined in [m07-auth-and-vehicles.md](m07-auth-and-vehicles.md) (users, vehicles) and here:

```
uploads  (id, owner_id, vehicle_id, storage_path, original_name_hash, sha256, rows, status, problems jsonb, mapping_id, created_at, expires_at)
reports  (id, owner_id, vehicle_id, upload_id, target, model_manifest jsonb, facts jsonb, series_path, contrib_path, created_at)
```

Series and contributions are files in Storage (Parquet or npz), not rows. Processing runs in a background task with a hard 120 s limit; a failed run stores `problems`, never a half report.
Raw uploads are deleted after processing by default (setting per vehicle; maximum 30 days).

## Evaluation

| Check | Gate |
|---|---|
| Contract: OpenAPI schema validated; frontend client generated from it; contract tests for every endpoint | 100 % of endpoints have a success and a failure test |
| Isolation: user A's token against user B's vehicle, upload, report, chat and sample deletes | always 404, never 403 or data; tested with two real Supabase test users |
| End to end on the held-out trips as uploads (5 files, 10 trips by segmentation; the first draft's 14 was an estimate) | all produce a report; totals equal the library result exactly |
| Latency: 60-minute log from upload to `done` on the 2-core container | p95 under 30 s |
| Limits: 26 MB file, 200,001 rows, wrong delimiter, binary file, empty file, BOM, semicolons, decimal commas | each gives the specified error code and message |
| Load: 20 concurrent users with the sample | no 5xx, memory under the container limit |
| Idempotence: same file uploaded twice | second upload reuses the sha256 and returns the same report |

## Acceptance tests

`tests/api/` with FastAPI `TestClient` and a fake JWT verifier for unit runs; a separate `make test-integration` runs against a Supabase test project (see M7). Includes
`test_every_endpoint_requires_auth_except_health_and_sample`, `test_cross_user_access_returns_404`, `test_errors_have_plain_messages`, `test_upload_too_large`, `test_report_roundtrip_matches_library`, `test_delete_removes_files`.

## Tasks

1. Project layout `backend/` with settings, dependency-injected `ServingModels`, report builder using the library (1 day).
2. Auth dependency: verify Supabase JWT (JWKS), extract user id (0.5 day).
3. Upload endpoint and background pipeline with status and problems (1.5 days).
4. Report, series, moment and chat endpoints (1.5 days).
5. Report store: Postgres rows plus Storage files, deletion, expiry job (1 day).
6. Error model, OpenAPI export, generated TypeScript client (0.5 day).
7. Contract, isolation and limit tests; load test (1.5 days).

## Risks

* Long requests on free hosts: use background tasks and polling, keep the pipeline under 30 s for typical logs.
* Free hosts restart often: keep no state in memory except the loaded models.
* Row-level security mistakes are silent: the two-user isolation test is mandatory, not optional.
