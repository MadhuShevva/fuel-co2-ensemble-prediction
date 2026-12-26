# Repository guide

One page that explains every part of this repository: what it is, why it exists and whether it is stored in git.

## Suggested reading order

0. [`PROJECT_WALKTHROUGH.md`](PROJECT_WALKTHROUGH.md): the whole project in one read (folders, models tested, final model, modules, limits).
1. [`README.md`](../README.md): what the project does and the headline results.
2. [`Co2_Notebook.ipynb`](../Co2_Notebook.ipynb) (or the fuel one): the whole analysis step by step, with plots, SHAP and LIME.
3. [`docs/RESULTS.md`](RESULTS.md): the numbers in full, with the repeated-split check.
4. [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) and `src/fuelco2/`: how the code works.
5. [`docs/FORECAST.md`](FORECAST.md): how the 5-second forecast was chosen and tested.
6. [`docs/ROADMAP.md`](ROADMAP.md) and [`docs/stage2/`](stage2/README.md): what comes next (Stage II, module by module).

## Map of the repository

Legend: **in git** means the file is committed; **generated** means a script creates it and git ignores it.

### Top level

| Path | What it is | Status |
|---|---|---|
| `README.md` | Front page: summary, results, quick start | in git |
| `Co2_Notebook.ipynb`, `Fuel_Notebook.ipynb` | Stage I analysis, one per target, executed with outputs | in git (rebuilt by `scripts/build_notebooks.py`) |
| `pyproject.toml` | Package definition and optional dependency groups (`explain`, `dev`, `notebooks`, `stage2`) | in git |
| `requirements.txt`, `requirements-stage2.txt` | Flat dependency lists for people who prefer `pip install -r` | in git |
| `Makefile` | Shortcuts: `make install`, `data`, `test`, `stage1`, `notebooks` (`make help` lists them) | in git |
| `LICENSE`, `CITATION.cff` | MIT licence; how to cite the project | in git |
| `.gitignore` | Keeps data, models and caches out of git | in git |
| `.github/workflows/ci.yml` | Runs the tests on every push | in git |

### `src/fuelco2/`: the pipeline

| File | Role |
|---|---|
| `config.py` | Constants: targets, limits, window sizes, lags, seed |
| `data.py` | Load, clean, cut into trips |
| `features.py` | Causal features and the future target |
| `splits.py` | Unseen-trip and unseen-vehicle splits |
| `models.py` | Base learners, Voting, Stacking, group-aware Extension Stacking |
| `evaluate.py` | MAE, MSE, RMSE, R² |
| `train.py` | Train one model from the command line and save it |
| `predict.py` | Forecast from a saved model |
| `facts.py` | Stage II M2: every number about a trip, computed once (`TripFacts`); findings and answers may only quote these |
| `serving.py` | Stage II M1: loads the served bundles, checks them against the manifest, returns estimate and forecast with the 'stays as now' baseline |
| `explain.py` | SHAP and LIME in plain language, plain feature names and driver groups |
| `diagnose.py` | Stage II M4: findings and tips from the trip facts (idling, hard driving, cold start, peers, data quality), thresholds in `config.FINDINGS`, evidence/tip/language lint |
| `ingest.py` | Stage II M6 and M8: the upload front door. Staged validation (file, shape, columns and aliases, numbers and units, time and resampling to 1 Hz, ranges, gaps, stuck signals) that returns a cleaned table, a `cleaning_log`, warnings with a fix, a preview, or a plain-language refusal with a stable code |
| `mapping.py` | Stage II M10: which column of an upload is which signal, in which unit. Suggestions from names (tokens, header units) and values, `validate` (names and units only), unit conversions, `apply`; presets for the Torque app and the carOBD set |
| `corpus.py` | Stage II M8: the fault corpus (45 kinds of damaged upload made from one clean log, each with its expected outcome) and a random corrupter for fuzzing; used by the tests and by `evals/run_m8.py` |
| `chat.py` | Grounded question answering: scope gate, risk check, number guard, facts sanitiser, LLM adapters, rule-based fallback |

### `backend/`: the API (Stage II M6)

| File | Role |
|---|---|
| `fuelco2_api/app.py` | FastAPI app and every route under `/api/v1`, rate limiter, request logging, security headers |
| `fuelco2_api/pipeline.py` | Upload to report: validation, trips, models, facts, findings, series; one worker, stored only when complete |
| `fuelco2_api/store.py`, `pgstore.py`, `stores.py` | `Store` interface; the local SQLite and file implementation; the Postgres implementation (runs each statement under the user's role so row-level security applies); the factory that picks one from the settings |
| `fuelco2_api/blobs.py` | Where uploads and report arrays live: a folder or Supabase Storage; the Auth admin call that deletes the sign-in user |
| `fuelco2_api/migrations_lint.py`, `rls_probe.py` | Static row-level-security check of the SQL files; the attack matrix used by tests and `evals/run_m7.py` |
| `migrations/` | `0001_schema.sql`, `0002_storage.sql`, `0003_column_mappings.sql` (run on Supabase, in order); `_test/supabase_shim.sql` is a test stand-in, never a migration |
| `fuelco2_api/auth.py`, `settings.py`, `errors.py` | Token verification (HS256, JWKS, development), environment settings, one error shape |
| `fuelco2_api/sample.py`, `sample/` | Builds and holds the public sample report (`scripts/build_sample.py`; rebuild after retraining) |
| `openapi.json` | The contract, generated by `scripts/export_openapi.py` |

### `frontend/`: the web app (Stage II M9)

| Path | Role |
|---|---|
| `src/pages/`, `src/components/` | The eight screens and the chart, moment, chat and report parts (see [ARCHITECTURE.md](ARCHITECTURE.md)) |
| `src/api/` | `client.ts` (the only place that calls the server), `types.ts`, `schema.d.ts` (generated from `backend/openapi.json`) |
| `src/theme.css` | The dark, red-accent theme; contrast of text at least 4.5:1 |
| `src/test/` | Test helpers and `payloads/` (real API responses for the public sample, used as fixtures) |
| `e2e/`, `playwright.config.ts` | Browser tests (they start the API and the dev server unless already running) |
| `.env.example` | The two public settings for Supabase sign-in; never a service key |

Run: `make web-install`, `make web-dev`, `make web-test`, `make web-build` (also scans the build for a service key), `make eval-m9`.

### `tests/`

`tests/api/` holds the API tests (`test_auth`, `test_contract`, `test_upload`, `test_isolation`, `test_account`, `test_chat_sample`, `test_zz_coverage`; set `FUELCO2_TEST_STORE=postgres` to run them on the Postgres store); `tests/pg/` the database tests (`pgcluster.py` starts a throwaway PostgreSQL); `test_ingest.py` and `test_ingest_m8.py` the file reader and its damaged-file corpus. The rest is described below.

`test_pipeline.py`, `test_report_chat.py`, `test_chat_m5.py` and `conftest.py` (a small fake telemetry file). The tests check that trips are cut correctly, the target lines up with the right second,
no feature can see the future, no fuel signal reaches the CO₂ model, splits never share a trip or vehicle, and the stack's SHAP values add up. Run with `python -m pytest -q`.

### `scripts/`

Command-line experiments and setup helpers; table in [`scripts/README.md`](../scripts/README.md). `run_stage1.sh` runs everything in order.

### `evals/`

Module evaluations (`run_m1.py`, ...), `make_report.py` and the generated `REPORT.md`; raw results in `evals/results/`. Run with `make eval`.

### `results/`

All tables behind the reported numbers; index in [`results/README.md`](../results/README.md). **In git**, so every number can be checked without rerunning anything.

### `docs/`

| File | Content |
|---|---|
| `REPO_GUIDE.md` | This page |
| `RESULTS.md` | Findings, repeated-split check, feature ablation, caveats |
| `ARCHITECTURE.md` | Code structure and design decisions |
| `DEVLOG.md` | Every change in order, with the reason and the check; one entry per module |
| `paper/` | Research paper workspace: pre-registration, outline, evidence ledger, literature check |
| `FORECAST.md` | The search for a stronger 5-second forecast, selected by CV and tested once |
| `ROADMAP.md` | Stage I checklist, Stage II pointer and research track |
| `STAGE2_PLAN.md` | Short pointer to `stage2/` |
| `stage2/` | Stage II specification: overview, modules M1 to M11, privacy and security, evaluation framework, research track |

### `Dataset/`

`README.md` describes the public IMaTS-McGill data. The CSV files go into `Dataset/Data/` via `bash scripts/get_public_dataset.sh`. **Generated, not in git.**

### `Models/`

Saved Extension Stacking models (`Co2/`, `Fuel/`, one file per split) created by training, and the small serving bundles in `Models/serving/` (current-second and 5-second-average LightGBM models used by the app). **Generated, not in git.** The notebooks need them for the SHAP/LIME sections.

### `archive/synthetic_data_run/`

A note explaining that an early run used synthetic data, so its R² of about 0.97 is **not** a result on the public dataset and must not be quoted. In git for the record only.

## Common tasks

| I want to... | Do this |
|---|---|
| Set everything up | `pip install -e ".[explain,dev,notebooks]"`, then `bash scripts/get_public_dataset.sh` |
| Check nothing is broken | `python -m pytest -q` |
| Reproduce all results | `bash scripts/run_stage1.sh` |
| Add a new feature | edit `src/fuelco2/features.py`, add a test in `tests/test_pipeline.py`, rerun `scripts/compare_models.py` |
| Add a new model | add it in `src/fuelco2/models.py` (`make_base` and `DEFAULT_PARAMS`), then rerun the comparison |
| Refresh the notebooks | `python scripts/build_notebooks.py` then execute them (`make notebooks`) |
