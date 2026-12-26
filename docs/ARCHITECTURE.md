# How the code fits together

The package `src/fuelco2/` holds one pipeline that is used by the notebooks, the command-line scripts and (in Stage II) the web
app, so a model is always given features built exactly the way it was trained.

```
raw CSV files
   │  data.py        load files, clean, cut into trips
   ▼
trips (one row per second, with trip_id and vehicle_id)
   │  features.py    causal features + the target h seconds ahead
   ▼
model frame (X, y, groups)
   │  splits.py      unseen-trip or unseen-vehicle split, stratified by vehicle class
   ▼
train / test
   │  models.py      base learners, Voting, Stacking, Extension Stacking (group-aware)
   │  train.py       fit, evaluate, save a bundle
   ▼
bundle (.joblib: model, feature list, background rows, reference statistics)
   │  predict.py     raw telemetry in, forecast out
   │  explain.py     SHAP / LIME contributions in plain language
   │  facts.py       trip numbers (TripFacts), computed once
   │  diagnose.py    trip report: findings, drivers, reliability, data warnings (JSON "facts")
   │  chat.py        grounded chatbot: answers only from the facts, number guard, scope gate
   ▼
metrics (evaluate.py)  ·  explanations  ·  trip report  ·  chat
```

## Modules

| File | Responsibility |
|---|---|
| `config.py` | Constants: targets, limits for impossible values, windows, lags, seed |
| `data.py` | Load, clean (timestamps, duplicates, invalid values, short gaps) and segment into trips |
| `features.py` | Causal features (base, extended and long-context profiles) and the future target (single second or 5-second average); guarantees nothing leaks across trips |
| `splits.py` | Group-aware train/test splits |
| `models.py` | Model zoo, default and tuned parameters, `GroupedStacking` (Ridge meta-model on out-of-fold predictions) |
| `evaluate.py` | MAE, MSE, RMSE, R² |
| `train.py` | Command-line training of one model and saving its bundle |
| `predict.py` | Inference from a saved bundle |
| `explain.py` | Exact SHAP contributions (also for the stack), LIME, plain-language feature names and cause groups |
| `facts.py` | Every number about a trip, computed once (`TripFacts`): totals, idle, events, peaks, peer comparison, data quality; findings and answers quote only these |
| `diagnose.py` | Turns `TripFacts` and SHAP into a JSON report ("facts"): `build_findings` (peer comparison, idling, hard driving, cold start, speed, measured-versus-model, data warnings; thresholds from `config.FINDINGS`), `check_findings` (evidence and language lint), reliability |
| `mapping.py` | Stage II M10: matches an upload's columns to the signals the models read. `suggest` reads names (tokens, header units) and then values and never applies anything; `validate` keeps only names and units; `apply` renames and converts units before `ingest` checks the numbers; `catalog` tells the screen which signals the served model needs |
| `chat.py` | Grounded chat over that report: plug-in LLM clients, rule-based fallback, number guard (`ungrounded_numbers`), scope gate (`scope_check`), injection and fault-request refusal (`risk_check`), honest not-in-report answers, facts sanitiser (`sanitise_facts`) |

## Frontend (`frontend/`, Stage II M9)

React 18, TypeScript and Vite; TanStack Query for server data; React Router; Recharts for the one chart. It talks only to the API under `/api/v1` through `src/api/client.ts`; `src/api/schema.d.ts` is generated from `backend/openapi.json`.

| Where | Role |
|---|---|
| `src/pages/` | Landing, Sign-in, Vehicles, Vehicle, Upload, Report, Compare, Account |
| `src/components/` | `TimeChart` (four lines, show/hide, zoom, keyboard path), `MomentPanel` (SHAP drivers of one second, optional LIME check), `ChatPanel`, `ReportSections` |
| `src/auth/AuthProvider.tsx` | Supabase sign-in when built with a public URL and key (lazy chunk); a development sign-in only outside production builds |
| `src/data/source.ts` | One interface over the public sample and signed-in reports, so every screen works for both |
| `src/components/ColumnMapper.tsx`, `src/lib/csvPeek.ts` | M10: reads the header and first rows of the chosen file in the browser, asks the server for suggestions, and shows the table the person confirms; a saved choice skips it |
| `src/lib/downsample.ts` | At most 1,500 points per line, keeping each bucket's lowest and highest point |
| `e2e/` | Playwright in real Chrome: main path, axe on every screen, 360 px |

Rules the code follows: the screens never compute new figures (they format, convert grams to kilograms and draw shares of two displayed values); severity is shown as icon, word and colour; every state has its own text; every chart interaction has a keyboard path; the build must not contain a service-role key (`make check-key`).

## Design decisions worth knowing

* **Why group-aware everything.** Neighbouring seconds are almost identical, so a random row split would put near-copies of test rows in training and inflate scores. Splits and cross-validation keep whole trips or vehicles together.
* **Why the stack is group-aware.** The meta-model is trained on out-of-fold predictions made by `GroupKFold`, so no trip or vehicle leaks between the base level and the meta level.
* **Why SHAP is exact for the stack.** The meta-model is linear, so the SHAP values of the stack equal the weighted sum of its members' SHAP values.
* **Two serving models.** The current-second estimate is the Extension Stacking bundle (R² about 0.9). The forecast is a tuned LightGBM on long-context features that predicts the 5-second average; the choice and its limits are in [FORECAST.md](FORECAST.md).
* **The chatbot never computes.** It reads a fixed report; every number in a reply is checked against that report, and a failing reply is replaced by a rule-based answer.
* **Fuel history.** The 5-second fuel forecast uses the recent fuel history; the current-second fuel model and the CO₂ models never see a fuel signal as input.

## Tests (`tests/`)

454 Python tests plus 70 component tests and 13 browser tests in `frontend/` (the 454 include `tests/test_mapping.py`, 57 tests of the M10 column suggester, units and mapping application, and `tests/api/test_mappings.py`) (including `tests/test_ingest_m8.py`: the 45-kind damaged-file corpus on a synthetic trip, repair fidelity, escaping, random corruptions, a 200,000-row speed check; `tests/pg`: the SQL schema, constraints and cascades, a 63-attempt row-level-security attack matrix, both stores under one contract test, the Supabase storage client on a mocked transport; and including `tests/api`: contract, authentication, isolation between users, upload limits and error messages, chat and sample; a coverage test fails if any endpoint lacks a success and a failure test): trip boundaries, target alignment (single-second and window targets), feature causality (changing future rows must not
change earlier features, long-context features included), no fuel columns in CO₂ features, no GPS in the served profile, split integrity,
ensemble construction, stacking training, SHAP additivity (stack and the four served bundles), plain names for every feature, explanation payloads (LIME timeout, failure, weak fit), the contribution cache, findings on constructed trips with injected behaviour and the evidence/tip/language lint, report generation, the number guard and the scope gate.
