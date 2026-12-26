# Vehicle Fuel and CO₂ Emission Estimation and Forecasting

[![tests](https://github.com/MadhuShevva/fuel-co2-ensemble-prediction/actions/workflows/ci.yml/badge.svg)](https://github.com/MadhuShevva/fuel-co2-ensemble-prediction/actions)
![python](https://img.shields.io/badge/python-3.10%2B-blue) ![license](https://img.shields.io/badge/license-MIT-green)

Machine-learning models that **estimate a vehicle's current fuel rate and CO₂ emission rate** and **forecast them 5 seconds ahead**
from on-board (OBD) and portable-emissions (PEMS) telemetry. Five tree-based regressors are combined into Voting and Stacking
ensembles and explained with SHAP and LIME.

> B.Tech final-year project, CSE (Data Science), CVR College of Engineering, Hyderabad.
> **Stage I (data, models, ensembles, explainability, the 5-second-average forecast and the grounded explanation/chat layer) is complete.**
> **Stage II** (accounts, vehicle logs, API, dashboard, chatbot, deployment) is specified module by module in [docs/stage2/](docs/stage2/README.md); see also [docs/ROADMAP.md](docs/ROADMAP.md).

## Results at a glance

| | Fuel rate | CO₂ rate |
|---|---|---|
| **Estimate the current second** (R², unseen trips / unseen vehicles) | 0.95 / 0.90 | 0.91 / 0.92 |
| **Forecast 5 seconds ahead** (R², unseen trips / unseen vehicles) | 0.35 / 0.41 | 0.43 / 0.35 |

*The forecast row is the Stage I single-second target. The app forecasts the **average of the next 5 seconds** (R² 0.59-0.65 on its own target); see the next section and [docs/FORECAST.md](docs/FORECAST.md).*

*Best model in the Stage I comparison: Extension Stacking. The app currently serves tuned LightGBM models (stacking for the current-second estimate is not served yet; see [docs/DEVLOG.md](docs/DEVLOG.md), M1). Ensembles beat the best single model only slightly (about +0.01 to +0.03 R², mostly on unseen vehicles); see the table below and [docs/RESULTS.md](docs/RESULTS.md).*

## The 5-second-average forecast (what the app serves)

A single second 5 s ahead depends on a driver action that is not in the past signals, so it is a poor target. The app forecasts the **mean rate over the next 5 seconds** instead. Models were chosen by 5-fold grouped cross-validation inside the training split and scored **once** on the held-out data ([docs/FORECAST.md](docs/FORECAST.md), [results/forecast_search_test.csv](results/forecast_search_test.csv)).

R² on the 5-second-average target, held-out data (cluster-bootstrap CIs in [docs/FORECAST.md](docs/FORECAST.md)):

| Target, unseen | "Stays as now" | Stage I single-second model | Stage I model, window target | **Served model** (tuned LightGBM, long context, no GPS) |
|---|---|---|---|---|
| CO₂, vehicles | 0.554 | 0.500 | 0.585 | **0.593** |
| CO₂, trips | 0.498 | 0.638 | 0.654 | **0.654** |
| Fuel, vehicles | 0.573 | 0.519 | 0.657 | **0.652** |
| Fuel, trips | 0.378 | 0.550 | 0.614 | **0.634** |

Most of the gain over the Stage I model comes from changing the target; the search over losses, features, model families and blends added at most +0.02 and only one of the four gains is statistically clear. On a plug-in hybrid (Chevrolet Volt) simply persisting the current rate beats the model, which is the starting point of the planned regime-aware work.

## How it works

```mermaid
flowchart LR
    A["34 raw CSV files<br/>(public IMaTS-McGill data)"] --> B["Clean and cut into trips"]
    B --> C["Causal features<br/>dynamics, lags, rolling, air-flow"]
    C --> D["Target: value h seconds ahead<br/>(h = 0 or 5)"]
    D --> E["Group-aware split<br/>unseen trips / unseen vehicles"]
    E --> F["5 base models<br/>RF, ET, XGBoost, LightGBM, CatBoost"]
    F --> G["Voting, Stacking,<br/>Extension Stacking"]
    G --> H["MAE, MSE, RMSE, R²<br/>SHAP and LIME"]
```

1. **Data.** The public IMaTS-McGill on-road dataset ([source](https://github.com/IMaTS-McGill/Vehicle-CO2-emissions)): 1 Hz measurements, 34 experiments, 27 vehicles, three vehicle classes. After cleaning: **74 trips, 287,718 rows**.
2. **No leakage.** Every feature uses only the current and past seconds of the same trip, and the CO₂ model never sees a fuel signal. Unit tests enforce both.
3. **Features.** 102 (CO₂) / 106 (fuel) base features plus an extended set (146 / 150): air-flow physics, longer rolling windows, exponential averages, longer lags, time and distance since the last stop.
4. **Honest evaluation.** 20 % of the *trips* or of the *vehicles* are held out, never random rows.
5. **Models.** XGBoost, LightGBM and CatBoost are tuned with `RandomizedSearchCV` and `GroupKFold`; Random Forest and Extra Trees use fixed regularised settings. Extension Stacking adds a Decision Tree and Linear Regression and combines everything with a Ridge meta-model trained on group-aware out-of-fold predictions.
6. **Explainability.** SHAP (exact for the stack) and LIME, shown in the notebooks.

## Results (standard split, R², higher is better)

| Task | Unseen | Best single | Voting | Stacking | Ext. Stacking | Best model |
|---|---|---|---|---|---|---|
| Fuel, forecast 5 s ahead | trips | LightGBM 0.350 | 0.357 | 0.344 | 0.346 | **Voting 0.357** |
| Fuel, forecast 5 s ahead | vehicles | Random Forest 0.384 | 0.388 | 0.397 | 0.412 | **Ext. Stacking 0.412** |
| Fuel, current second | trips | Random Forest 0.955 | 0.938 | 0.948 | 0.946 | **Random Forest 0.955** |
| Fuel, current second | vehicles | XGBoost 0.902 | 0.897 | 0.902 | 0.904 | **Ext. Stacking (non-neg.) 0.908** |
| CO₂, forecast 5 s ahead | trips | LightGBM 0.438 | 0.438 | 0.431 | 0.432 | **Voting 0.438** |
| CO₂, forecast 5 s ahead | vehicles | Random Forest 0.375 | 0.382 | 0.324 | 0.350 | **Voting 0.382** |
| CO₂, current second | trips | LightGBM 0.913 | 0.913 | 0.911 | 0.911 | **Voting 0.913** |
| CO₂, current second | vehicles | Random Forest 0.904 | 0.904 | 0.904 | 0.920 | **Ext. Stacking (non-neg.) 0.924** |

More: [all models and metrics](results/TABLES.md), [findings, repeated-split check and feature ablation](docs/RESULTS.md).

## Where to look

| I want to... | Go to |
|---|---|
| See the analysis with plots, SHAP and LIME | [`Co2_Notebook.ipynb`](Co2_Notebook.ipynb), [`Fuel_Notebook.ipynb`](Fuel_Notebook.ipynb) |
| Read the code | [`src/fuelco2/`](src/fuelco2/) (guide: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)) |
| Check every number | [`results/`](results/) (index: [results/README.md](results/README.md)) |
| Rerun an experiment | [`scripts/`](scripts/) (index: [scripts/README.md](scripts/README.md)) |
| Understand the data | [`Dataset/README.md`](Dataset/README.md) |
| Get a guide to every file in the repo | [`docs/REPO_GUIDE.md`](docs/REPO_GUIDE.md) |
| Understand the 5-second forecast and how it was chosen | [`docs/FORECAST.md`](docs/FORECAST.md) |
| See what is next (Stage II specs) | [`docs/stage2/`](docs/stage2/README.md), [`docs/ROADMAP.md`](docs/ROADMAP.md) |

```
.
├── Co2_Notebook.ipynb          Stage I notebook for the CO₂ target (executed)
├── Fuel_Notebook.ipynb         Stage I notebook for the fuel target (executed)
├── src/fuelco2/                the pipeline: data, features, splits, models, evaluate, explain, diagnose, chat, train, predict
├── tests/                      unit tests: trips, target alignment, no-leakage, splits, stacking, SHAP
├── scripts/                    command-line experiments and setup helpers
├── results/                    every table behind the numbers above
├── docs/                       REPO_GUIDE, ARCHITECTURE, RESULTS, FORECAST, ROADMAP, stage2/ (module specs)
├── Dataset/                    data folder (files downloaded by a script, not committed)
├── Models/                     saved models (created by training, not committed)
└── archive/                    notes on an earlier run that must not be quoted
```

## Quick start

```bash
git clone https://github.com/MadhuShevva/fuel-co2-ensemble-prediction.git
cd fuel-co2-ensemble-prediction
python3.12 -m venv .venv && source .venv/bin/activate     # Python 3.10-3.12 recommended
pip install -e ".[explain,dev,notebooks]"

bash scripts/get_public_dataset.sh     # download the public data into Dataset/Data/
python -m pytest -q                    # 387 tests
```

**Run the whole app locally with one command:** `make local`, then open http://localhost:5173 ([docs/RUN_LOCALLY.md](docs/RUN_LOCALLY.md) has the one-time setup and a guided tour).

**Run the API locally** (development sign-in only; needs the served models in `Models/serving/`):

```bash
pip install -e ".[stage2]"      # FastAPI, uvicorn, PyJWT
make api                        # http://localhost:8000/docs ; sign in with the header  Authorization: Bearer dev:alice
curl localhost:8000/api/v1/sample    # public example report, no sign-in
make test-pg                    # the API tests again on the Postgres store (starts a throwaway PostgreSQL if its binaries are installed)
```

**Run the web app locally** (node 20+; the API above must be running):

```bash
make web-install                # once
make web-dev                    # http://localhost:5173 ; "Try the sample" needs no sign-in; a development sign-in appears only outside production builds
make web-test                   # type-check, lint, 70 component tests
make eval-m9                    # 13 browser tests in real Chrome (axe, 360 px, main path, column matching), Lighthouse, key scan; needs the model bundles
```

Accounts, row-level security and storage rules are SQL in `backend/migrations/`; `backend/.env.example` lists the settings for a Supabase deployment (keys go in `backend/.env`, never in chat or git).

On macOS, XGBoost and LightGBM need `brew install libomp`. For everything including Stage II tools: `bash scripts/setup_mac.sh`.

**Reproduce all results** (about an hour on a laptop; `STRIDE=1` for full resolution, slower):

```bash
bash scripts/run_stage1.sh
```

**Train and use one model:**

```bash
python -m fuelco2.train --data-dir Dataset/Data --target co2 --horizon 5 --split vehicle \
       --model ext_grouped_stacking --params results/tuned_params.json
```

`make help` lists the shortcuts.

## Limitations

* The public data is small (74 trips, 27 vehicles), so single-split scores move by a few hundredths; the ranking of the ensembles should be read from the repeated-split check.
* Forecasting 5 s ahead is intrinsically limited: the driver's next actions are not in the past signals. A search of target designs, long-context features, tuning, blends and a small MLP found the gain comes from the 5-second-average target, not the model ([docs/FORECAST.md](docs/FORECAST.md)).
* SHAP and LIME describe what the model relies on, not physical causation.
* The app can match differently named columns and units (mph, psi, °F, ...), but the served model reads 15 signals; a log with only speed, engine speed and a few more is refused with the list of what is missing. A model for such logs is not built yet.
* Reported numbers use every 6th second of the training rows (`STRIDE=6`); test sets are complete.

## Team

Shevva Madhusudhan Reddy, Kallu Abhinav Reddy, Modhumpelly Jayavardhan.
Guide: Dr. N. Satyanarayana, Professor, CVR College of Engineering, Hyderabad.

## Citation and licence

Code: [MIT](LICENSE). Data: Alakus, C., Miranda-Moreno, L., Labbe, A., Perez Villasenor, A. & Sun, L. (2024),
*Modeling Vehicle CO2 Emissions: Assessing Alternative Methods, Lag Effects, and Internal-External Factors*.
To cite this repository, see [CITATION.cff](CITATION.cff).
