# Privacy and security

> **Status of the code (28 Dec 2026):** this module's code is not on `main`. It is kept, tested, on the branch `archive/stage2-full` (commit `b2a2d6e`). This file is the specification and the record of what was built and what was left open. Paths such as `src/fuelco2/...`, `backend/...`, `frontend/...`, `evals/...` and `make eval-mN` refer to that branch.

Applies to every Stage II module. Driving logs can reveal where someone lives, works and when they are away, so the default is to collect little, keep it briefly and show the user what is stored.

## Data inventory

| Data | Where | Kept | Who can read it |
|---|---|---|---|
| Account email, display name | Supabase Auth, `profiles` | until the account is deleted | the user; the operator through the dashboard |
| Vehicles (name, class, fuel type) | Postgres | until deleted | the owner (row-level security) |
| Raw upload (CSV) | private Storage bucket | deleted after processing unless the vehicle keeps it, maximum 30 days | the owner |
| Report facts, series, contributions | Postgres and private Storage | until the user deletes the report or account | the owner |
| Chat messages | Postgres | deleted with the report | the owner |
| Column mappings | Postgres | until deleted | the owner (names and units only, no values) |
| Logs | host | 14 days | operator (no bodies, no file contents) |

GPS coordinates are removed at ingest: the served model profile does not use them and the report never stores them. If a file contains them, the problem list says they were ignored and dropped.

## What leaves the server

Only the **facts JSON** of a report (numbers and findings, no coordinates, no file names, no email) and the user's question go to the hosted language model. The provider's retention policy is shown in the app's privacy page and the provider is named. Users can switch to rules-only answers in settings, which sends nothing to any provider.

## Controls

1. Row-level security on every table; two-user isolation tests in CI (M7).
2. Private buckets with per-user path policies; signed URLs expire in 5 minutes.
3. The service key lives only on the server; a build check greps the frontend bundle.
4. Input handling: size and row limits, content sniffing (no executables, archives or images), no path built from file names, CSV treated as data only; formula-like cells are never re-exported unescaped.
5. Rate limits per user and per IP on upload and chat; a daily token budget for the LLM.
6. Prompt injection: the chatbot treats user text and any text in the report as data; the number guard, the scope gate and the whitelist of tips limit damage; system prompt contains no secrets; tests include injection strings (M5).
7. Dependencies: `pip-audit`, `npm audit` and gitleaks in CI; pinned versions.
8. Transport: HTTPS only; CORS restricted to the frontend origin; security headers (CSP, `X-Content-Type-Options`, `Referrer-Policy`).
9. Deletion: one click removes reports, files, messages and mappings; account deletion removes everything and returns a receipt.
10. Logging excludes bodies and file contents; user ids are hashed in logs.

## Threats considered

| Threat | Control | Test |
|---|---|---|
| User reads another user's data | RLS, owner checks, 404 not 403 | two-user tests |
| Malicious file (huge, binary, zip bomb) | limits, sniffing, time limit | corpus and fuzz (M8) |
| Prompt injection in a question | scope gate, guard, whitelist | adversarial question set (M5) |
| LLM leaks another user's report | the model only ever receives the current report's facts | test that the prompt contains one report id |
| Key leakage | env-only secrets, gitleaks, bundle check | CI |
| Abuse of the free LLM budget | per-user budget and rate limit | load test |
| Inference of home location from trips | no coordinates stored or sent | test on facts JSON |

## Honest limits

Free-tier hosting gives no formal guarantees. The app is a student project and is not for fleets or safety decisions. The privacy page says so in plain words and lists the data inventory above.

## Checks that gate release

`test_no_coordinates_in_facts`, `test_service_key_not_in_bundle`, `test_rls_enabled_on_all_public_tables`, `test_cross_user_isolation`, `test_account_deletion_removes_everything`, gitleaks clean, `pip-audit` and `npm audit` clean at the high level.
