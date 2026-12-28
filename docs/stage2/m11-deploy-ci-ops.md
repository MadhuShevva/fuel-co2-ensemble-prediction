# M11: Deployment, CI and operations

> **Status of the code (28 Dec 2026):** this module's code is not on `main`. It is kept, tested, on the branch `archive/stage2-full` (commit `b2a2d6e`). This file is the specification and the record of what was built and what was left open. Paths such as `src/fuelco2/...`, `backend/...`, `frontend/...`, `evals/...` and `make eval-mN` refer to that branch.

**Depends on:** M6, M9 (and M7 for the database). **Used by:** everyone.

## Purpose

Make the project reproducible, tested on every change, runnable with one command locally, and live on free hosting with a public URL, without secrets in the repository.

## Status

Stage I has tests and scripts but no CI or container. Nothing of this module exists yet.

## Scope

In: one Docker image (backend plus built frontend), `docker compose` for local use with a Supabase test project or the local Supabase stack, GitHub Actions CI, release tags, a free host (Hugging Face Spaces, Render or Fly.io free tier; decide at build time), model bundles shipped as release assets (not in git), health checks, structured logs, basic uptime check, backup and retention notes.
Out: paid infrastructure, autoscaling, Kubernetes, a custom domain (optional).

## Pipeline (GitHub Actions)

| Job | Runs | Gate |
|---|---|---|
| lint | ruff, mypy on `src/` and `backend/`, ESLint and `tsc` on the frontend | no errors |
| unit | `pytest -q` (library and API with fake auth) | all pass; coverage on `src/fuelco2/chat.py`, `diagnose.py`, `report.py`, `ingest.py` at least 85 % |
| contract | export OpenAPI, regenerate TypeScript client, fail if the committed client differs | no diff |
| frontend | Vitest, build, axe | pass |
| e2e | Playwright against the compose stack with a test Supabase project | main path passes |
| evals | `make eval` on the small fixture set (not the full data): writes `evals/REPORT.md` and fails if a gate in [evals.md](evals.md) is missed | pass |
| security | `pip-audit`, `npm audit` (high only), gitleaks on the repository, check that the frontend bundle holds no service key | no findings |
| image | build the Docker image, run it, hit `/health` and `/sample` | pass |
| release (tags only) | push image, attach model bundles and `evals/REPORT.md` to the GitHub release | tag built from a green main |

Secrets (Supabase service key, LLM key) are repository or host secrets, never files in the repo; `.env.example` lists names only.

## Runtime

* Image contains the package, the backend, the built frontend and the serving model bundles (about 10 MB).
* `GET /health` returns status, package version, model manifest summary (training date, data hash, held-out R² per class), database reachability and whether an LLM key is configured (boolean only).
* Logs are JSON lines with request id, route, status, duration; no request bodies, no file contents, no user ids beyond a hashed form.
* Free hosts sleep: the frontend shows a "waking up" state and the first request waits up to 30 s.
* Data retention: raw uploads deleted after processing unless the vehicle setting keeps them (maximum 30 days); reports stay until the user deletes them; Supabase backups are those of the free tier and are not relied on.

## Evaluation

| Check | Gate |
|---|---|
| Fresh clone to running app | `git clone`, copy `.env.example`, `docker compose up`: sample report visible in under 10 minutes (timed on a clean machine or container) |
| Reproducibility | `make eval` twice gives identical `evals/REPORT.md` numbers (seeded) |
| Rollback | redeploy of the previous tag works and the API version header is correct |
| Availability | uptime monitor on `/health` for 14 days after launch: at least 95 % excluding free-tier sleep (report honestly) |
| Cold start | first request after sleep under 40 s, later requests median under 1 s for the sample |
| Secret hygiene | gitleaks clean on the full history; frontend bundle check passes |
| Cost | the monthly bill is 0 (record each service and its free limit) |

## Acceptance tests

CI itself, plus `scripts/smoke.sh` (health, sample, upload of the sample log with a test token, report fetch, delete) run after every deploy.

## Tasks

1. Makefile targets: `setup`, `test`, `eval`, `lint`, `build`, `up` (0.5 day).
2. Dockerfile (multi-stage: frontend build, Python runtime) and compose file (1 day).
3. CI workflows for the jobs above (1 day).
4. Free host setup, secrets, health check, smoke script (1 day).
5. Release process: tag, image, model assets, evals report (0.5 day).
6. README "Run it yourself" and "Deploy it yourself" sections tested by someone else (0.5 day).

## Risks

* Free tiers change: keep the Docker image portable between hosts and document the two alternatives.
* Model bundles in git bloat the repository: they live in release assets and are fetched at image build by hash.
* CI minutes and the 2-core machine: the full-data evaluation never runs in CI; it runs locally and its output is committed under `results/`.
