# Project walkthrough: what is in this repository and what each part does

Written for the team (Madhu, Abhinav, Jayavardhan) and for the viva. Every number is taken from the files named next to it.

## 1. The idea in one paragraph

A driver uploads an OBD log of a trip. The app **estimates** the fuel rate and the CO₂ rate for every second of the trip from the car's own signals (speed, engine speed, air flow and so on), **forecasts** the average rate for the next 5 seconds, **explains** what drove the numbers (SHAP and LIME), turns that into plain-language **findings** (idling, hard driving, cold start, how the trip compares with similar vehicles), and lets the driver **ask questions** to a chatbot that may only answer from those results.

Data: the public IMaTS-McGill dataset, 74 trips from 27 vehicles at 1 reading per second, in three groups (Class I hybrid, Class I petrol/diesel, Class II).

## 2. Folder structure

```
.
├── Co2_Notebook.ipynb, Fuel_Notebook.ipynb   Stage I analysis with plots, SHAP and LIME
├── src/fuelco2/       the Python package: data, features, models, explanations, diagnosis, chat, upload checks
├── backend/           the web API (FastAPI) and the database scripts
├── frontend/          the web app (React + TypeScript)
├── tests/             Python tests (454), including API and PostgreSQL tests
├── evals/             one evaluation script per module, with results and the generated REPORT.md
├── scripts/           command-line experiments, dataset download, local run
├── results/           every table behind the Stage I and forecast numbers
├── docs/              guides, specs per module (stage2/), DEVLOG (what changed and why), paper workspace
├── Dataset/, Models/  data and trained models (downloaded or generated, large files not in git)
└── archive/           notes on an earlier run that must not be quoted
```

## 3. Stage I: the machine-learning study (done)

**Questions:** can we estimate fuel and CO₂ rates from vehicle signals, and can we forecast them ahead? Do ensembles beat single models?

**Pipeline (`src/fuelco2/`):** `data.py` cleans and cuts logs into trips; `features.py` builds causal features (only past information, with a test that proves nothing leaks from the future); `splits.py` keeps whole trips or whole vehicles out of training; `models.py` holds the models; `evaluate.py` scores them.

**Models tested**
| Group | Models |
|---|---|
| Single models | Random Forest, Extra Trees, XGBoost, LightGBM, CatBoost (plus Decision Tree and Linear Regression as ensemble members) |
| Ensembles | Voting; Stacking (Ridge on top of out-of-fold predictions); **Extension** versions with six members (RF, Decision Tree, XGBoost, LightGBM, CatBoost, Linear Regression); group-aware stacking; non-negative stacking |
| Forecast search (CV only) | tuned LightGBM, XGBoost, CatBoost, Extra Trees, a small MLP (sklearn), averages and stacks of the best three, Huber and log losses, long-context features |
| Not done | a sequence network (1D-CNN or GRU): PyTorch was not available in the build environment |

**Results (R², held-out, `docs/RESULTS.md`)**
- Estimating the current second: about 0.90 to 0.96. Best model by setting: Random Forest (fuel, unseen trips 0.955), Voting (CO₂ trips 0.913), Extension Stacking (CO₂ vehicles 0.924, fuel vehicles 0.908).
- Forecasting one second 5 s ahead: only about 0.35 to 0.44 for every model. The next seconds depend on the driver's next action, which the past signals cannot contain.
- **No ensemble is a clear winner.** Extension Stacking against the best single model: mean +0.000 R², range −0.025 to +0.028. It helps most on unseen vehicles, where its linear member extrapolates physics better. Over repeated splits on the 5 s forecast it beat the best single model in 10 of 12 random splits (`docs/RESULTS.md` finding 4).
- The extended features (air-flow physics, longer windows, longer lags) help the 5 s forecast by about +0.01 to +0.04 and leave the current-second estimate unchanged.

## 4. Which model is final?

Two different answers, and they should not be mixed:

1. **Best model in the Stage I comparison:** Extension Stacking (competitive, sometimes best, small margins).
2. **What the app serves today:** four tuned **LightGBM** models (`Models/serving/`): estimate and forecast, for each of CO₂ and fuel.
   - The forecast target was changed to the **average of the next 5 seconds** (`docs/FORECAST.md`). That change gave most of the gain (CO₂ unseen vehicles 0.500 to 0.585); the model search added at most +0.02.
   - Served forecast, scored once on held-out data: CO₂ vehicles 0.593, CO₂ trips 0.654, fuel vehicles 0.652, fuel trips 0.634. The naive "stays as it is now" baseline gets 0.554, 0.498, 0.573 and 0.378.
   - In the forecast search, stacks and averages stayed within 0.01 of their best member and were usually below it.
   - **Open item:** serving Extension Stacking for the current-second estimate (with a model-agreement spread) is not done. It is the one place where the app does not use your Stage I headline model.

## 5. Stage II: the application, module by module

| Module | What it does | Where | Status |
|---|---|---|---|
| M1 Model serving | Loads the four LightGBM bundles, checks them against a manifest, returns estimate, forecast and the naive baseline | `serving.py` | built; stacking not served |
| M2 Analysis service | Cuts a log into trips, computes every number about a trip once (totals, idling, events, peaks, peer comparison) | `facts.py` | built; distance gate not met (documented) |
| M3 Explanations | SHAP (exact for the stack) and LIME in plain feature names, grouped into causes | `explain.py` | built; SHAP forecast runtime gate not met |
| M4 Diagnosis | Turns the facts into findings and tips with evidence | `diagnose.py` | built; human plausibility review open |
| M5 Grounded chatbot | Answers only from the report; number guard, scope check, injection refusal, rule-based fallback, optional hosted model | `chat.py` | built; hosted model never run |
| M6 Backend API | All routes under `/api/v1`, rate limit, logging, security headers | `backend/fuelco2_api/app.py` | built |
| M7 Accounts and vehicles | Sign-in, vehicles, row-level security so users see only their data; local SQLite store or Postgres (Supabase) | `store.py`, `pgstore.py`, `backend/migrations/` | built; real Supabase run open |
| M8 Upload and validation | Staged checks of any file (shape, columns, numbers, time, gaps, stuck sensors) with plain-language errors; 45-kind damaged-file corpus | `ingest.py`, `corpus.py` | built |
| M9 Frontend | Landing, sign-in, vehicles, upload, report with chart and "why this second" panel, chat, compare, account | `frontend/src/` | built; usability study open |
| M10 Column mapping | Matches other apps' column names and units, saves the choice | `mapping.py`, `ColumnMapper.tsx` | built; 3 of 6 gates not met |
| M11 Deploy and CI | Docker, CI, free host | `docs/stage2/m11-*.md` | deferred until after the paper |

Each module has a spec (`docs/stage2/`), an evaluation script (`evals/run_mN.py`) with gates fixed before the run, and an entry in `docs/DEVLOG.md`. `evals/REPORT.md` shows the latest results.

## 6. Known limits (say these before a reviewer does)

- The served estimate model reads 15 signals. A log with only time, speed and engine speed is refused with a list of what is missing.
- The data are Montreal-only, 74 trips; single-split scores move by a few hundredths.
- Plug-in hybrids: persisting the current rate beats the model on the Chevrolet Volt.
- SHAP and LIME describe what the model uses, not physical cause.
- The hosted chatbot model has never been called; the rule-based answerer is what has been tested.

## 7. Research paper track (`docs/paper/`)

Possible contributions: a leakage-controlled benchmark (random rows against unseen trips against unseen vehicles), regime-aware choice between "stays as now" and the model for short forecasts, and a measured test of how faithfully an LLM explains per-trip SHAP. Details in `docs/stage2/research-track.md`.
