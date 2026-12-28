# Deploy it yourself

One image holds everything: the API, the built web app and the serving models. It listens on `$PORT` (default 8000), writes only to `/data`, runs as a non-root user and answers `GET /api/v1/health`.

What was and was not checked is in [DEVLOG.md](DEVLOG.md) ("M11"). In short: the pieces were run and tested here (the API serving the built web app, the smoke script, the model download check, the key scan); the **Docker image itself was never built**, because the machine that made this module has no Docker daemon. The first `make docker-build` on your computer or in CI is the first real build.

## 1. The serving models (not in git)

`Models/serving/*.joblib` are ignored by git on purpose (about 4 MB, trained from the public dataset by `make serving`). Either train them (`make serving DATA=<path to Dataset/Data>`, about 2 minutes) or copy the folder from where you trained them. `Models/serving/manifest.json` **is** in git and holds the SHA-256 of every file, so `python scripts/fetch_models.py --check-local` tells you whether the folder is the right one.

For CI and releases, put the models in one file and attach it to a GitHub release:

```
bash scripts/package_models.sh          # makes fuelco2-serving-models.tar.gz and prints its hash
```

Then in the repository settings add the variable `MODELS_URL` (the asset's download address). CI downloads it with `scripts/fetch_models.py`, which refuses anything whose files do not match the manifest, or whose archive holds a path outside `serving/`. With no `MODELS_URL`, CI still runs lint, the tests that need no models, the contract check, the frontend job and the security job; the e2e and image jobs are skipped.

## 2. Run the image on your computer

```
cp backend/.env.example .env        # fill in; see "Settings" below. Never commit .env.
docker compose up --build           # http://localhost:8000
```

Without Supabase settings the public sample report works and sign-in says "not configured". For a quick look with no account at all, use `make local` (development sign-in, no Docker).

## 3. Free hosting

The image is portable: any host that runs a container and gives it a port works (Hugging Face Spaces with the Docker SDK, Render, Fly.io; decide on the day, free tiers change). Set the environment variables below as the host's **secrets**, deploy the image, then:

```
make smoke URL=https://your.host                                  # no sign-in needed: health, web app, sample, private routes refuse strangers
SMOKE_TOKEN=<a bearer token> make smoke URL=https://your.host LOG=trip.csv      # also adds a vehicle, uploads, reads the report, deletes everything it made
```

Free hosts sleep. The first request after a sleep can take about 30 seconds; `smoke.py` waits for it and prints how long it took.

## Settings

Server side (host secrets or `.env`; names only here, see `backend/.env.example`): `ENVIRONMENT=production`, `AUTH_MODE` (`jwks` for Supabase), `SUPABASE_URL`, `STORE` (`local` = SQLite and a folder in the `/data` volume, or `postgres`), `DATABASE_URL`, `BLOBS`, `SUPABASE_SERVICE_KEY` (server only, bypasses row-level security), `CORS_ORIGINS`, and optionally one language-model key (`GROQ_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY` or `ANTHROPIC_API_KEY`). Without a model key the chat answers from fixed rules and says so.

Browser side, passed as **build arguments** because they end up in files anyone can download: `VITE_AUTH_MODE=supabase`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_ANON_KEY` (the anon key only). The image build runs `scripts/check_no_service_key.py` on the built web app and fails if it finds a service-role key. `AUTH_MODE=dev` is refused when `ENVIRONMENT=production`.

## Database

Apply `backend/migrations/0001_schema.sql`, `0002_storage.sql`, `0003_column_mappings.sql` in order to the Supabase project (SQL editor or `psql`). `make check-sql` fails if any table lacks row-level security. The attack matrix in `make eval-m7` has so far only been run against the local PostgreSQL stand-in; run it against the real project once (listed as open in the M7 DEVLOG entry).

## What the host and the monitor should know

* **Health.** `/api/v1/health` returns `status` (`ok` or `degraded`), `database` (`ok` or `unreachable`), the model bundle hashes, and a yes or no for whether a language-model key is configured. It never returns a key and never raises. Point an uptime monitor (UptimeRobot, Better Stack, the host's own check) at it; a regular check of this kind may also keep a free database project from being paused for inactivity (check the host's current rules).
* **Logs.** One JSON line per request: request id, method, route pattern, status, milliseconds. No file names, no questions, no tokens, no bodies, no user ids.
* **Retention.** Raw uploads are deleted after processing unless the vehicle keeps them (at most 30 days); reports stay until the person deletes them; "delete my data and account" removes everything including stored files (tested, `make eval-m7`). Free-tier backups are not relied on.
* **Cost.** The target is 0. Before launch write down each service and its current free limit in this file; free tiers change and these were not looked up when this page was written.

## CI and releases

`.github/workflows/ci.yml`: `lint` (ruff, frontend type-check and lint; mypy is reported, not yet a gate), `unit` (all tests, API and database tests on PostgreSQL, coverage of `chat.py`, `diagnose.py`, `ingest.py`, `facts.py` at least 85 %), `contract` (OpenAPI file and TypeScript client must equal what the code produces: `make contract`), `frontend` (component tests, build, key scan), `e2e` (Playwright, axe, 360 px; needs models), `security` (`pip-audit`, `npm audit` at high, gitleaks over the whole history), `image` (build, run, `scripts/smoke.py`; needs models). A tag `vX.Y.Z` on a green main pushes the image to `ghcr.io/<owner>/<repo>` and attaches `evals/REPORT.md` to the GitHub release. Rollback: redeploy the previous tag's image.

The full-data evaluations (`make eval-m1` to `eval-m10`) need the dataset and run locally; their results are committed under `evals/results/`. They are not run in CI.
