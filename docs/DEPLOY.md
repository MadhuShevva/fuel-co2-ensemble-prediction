# Deploy it yourself

One image holds everything: the API, the built web app and the serving models. It listens on `$PORT` (default 8000), writes only to `/data`, runs as a non-root user and answers `GET /api/v1/health`.

**Two ways to run the one image.** (1) A personal install on your own computer or a friend's: sign-in is just a name, no passwords, nothing to set up: see [RUN_WITH_DOCKER.md](RUN_WITH_DOCKER.md) (`docker compose up --build`). (2) A shared or public site with real accounts (Supabase): `docker-compose.supabase.yml` and the settings below. The two differ only in the sign-in the web app is built with (`VITE_AUTH_MODE=local` or `supabase`) and the API's `AUTH_MODE`.

What was and was not checked is in [DEVLOG.md](DEVLOG.md) ("M11" and "Docker for everyone"). In short: every step the Dockerfile runs was run here by hand and the result smoke-tested with a real driving log, but the **Docker image itself has not been built on a machine with Docker Hub access**: the first real build is the first run of the `image` job in CI or `docker compose up --build` on a computer.

## 1. The serving models (not in git)

The four `Models/serving/**/*.joblib` files (about 9 MB in all, trained from the public dataset by `make serving`) **are committed** (an exception in `.gitignore`), so a plain clone has everything the app runs on and the image builds with nothing to download. `Models/serving/manifest.json` holds the SHA-256 of every file, and `python scripts/fetch_models.py --check-local` (run by CI) fails if a file is missing, swapped or damaged. To retrain: `make serving DATA=<path to Dataset/Data>` (about 2 minutes), then commit the four files and the manifest together.

(`scripts/package_models.sh` and `fetch_models.py <url>` still exist for anyone who prefers to keep models out of git; CI no longer needs them.)

## 2. Run the image on your computer

```
docker compose up --build           # personal install, http://localhost:8000, sign-in is a name (docs/RUN_WITH_DOCKER.md)
```

For the public variant with Supabase sign-in: `cp backend/.env.example .env`, fill it in (never commit it), then `docker compose -f docker-compose.supabase.yml up --build`. Without Supabase settings the public sample report works and sign-in says "not configured". Without Docker, `make local` runs the app with development sign-in.

**About `AUTH_MODE=local`.** It has no passwords: the browser sends `Bearer local:<name>` and the API trusts the name. That is right for one computer or a trusted home network and wrong for the internet, because anyone could type another person's name and read that person's cars. So the API **refuses to start** with `ENVIRONMENT=production` and `AUTH_MODE=local` unless `ALLOW_LOCAL_AUTH=1` is also set (only `docker-compose.yml` sets it), the compose file publishes the port on `127.0.0.1` only, the API logs a warning at start, and CI checks that the refusal works. If you want one shared copy for the whole group on the internet, use the Supabase setup, which has real accounts and row-level security.

## 3. Free hosting

Use the public variant here (`VITE_AUTH_MODE=supabase`), never the personal install. The image is portable: any host that runs a container and gives it a port works (Hugging Face Spaces with the Docker SDK, Render, Fly.io; decide on the day, free tiers change). Set the environment variables below as the host's **secrets**, deploy the image, then:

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
