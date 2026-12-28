# Vehicle Fuel and CO₂ Emission Prediction with Ensemble Learning

[![tests](https://github.com/MadhuShevva/fuel-co2-ensemble-prediction/actions/workflows/ci.yml/badge.svg)](https://github.com/MadhuShevva/fuel-co2-ensemble-prediction/actions)
![python](https://img.shields.io/badge/python-3.10%2B-blue) ![license](https://img.shields.io/badge/license-MIT-green)

Machine-learning models that **estimate a vehicle's current fuel and CO₂ rate** and **forecast them five seconds ahead** from on-board (OBD)
and portable-emissions (PEMS) data, a benchmark of 33 models that asks **whether ensembles really win when the evaluation does not leak**, and SHAP and LIME explanations.

> B.Tech final-year project, CSE (Data Science), CVR College of Engineering, Hyderabad. **Stage 1** is the data, models, ensembles, explanations, benchmark and paper.
> **Stage 2** is the web application (eleven modules, specified in [docs/stage2/](docs/stage2/README.md), restored to this branch one at a time and re-tested; the result of each is in [docs/DEVLOG.md](docs/DEVLOG.md)).
> Run it on your computer with `make local` ([docs/RUN_LOCALLY.md](docs/RUN_LOCALLY.md)); the container and CI files are described in [docs/DEPLOY.md](docs/DEPLOY.md) (the image has not been built yet).

**New here?** Read [docs/PROJECT_EXPLAINED.md](docs/PROJECT_EXPLAINED.md) (the project in one document), then [docs/STAGE1_GUIDE.md](docs/STAGE1_GUIDE.md) (how to run everything).

## The folders

```
.
├── src/fuelco2/     the code (models, features, validation, column mapping, diagnosis, chat)
├── backend/         the web API (FastAPI), database migrations, the public sample
├── frontend/        the web app (React, TypeScript, Vite)
├── tests/           unit tests
├── scripts/         one script per experiment
├── notebooks/       CO₂ and fuel notebooks with plots, SHAP and LIME
├── results/         every table and figure behind a number
├── docs/            guides, write-ups, the paper workspace, the Stage 2 plan
├── Dataset/         public data goes here (downloaded, not committed)
└── Models/          trained models go here (created, not committed)
```

## What we found

| R² on held-out data | Fuel rate | CO₂ rate |
|---|---|---|
| Estimate the current second (unseen trips / unseen vehicles) | 0.95 / 0.90 | 0.91 / 0.92 |
| Forecast the mean of the next 5 seconds (unseen trips / unseen vehicles) | 0.63 / 0.65 | 0.65 / 0.59 |

*Forecasting one single second 5 s ahead is much weaker (R² 0.35 to 0.44); see [docs/FORECAST.md](docs/FORECAST.md). R² of different targets cannot be compared.*

The research result, from a pre-registered benchmark of 33 models over four tasks ([docs/paper/findings.md](docs/paper/findings.md)):

* **A random split overstates every model, and not equally.** All 30 models that were scored on all three splits fall in the order random rows > unseen trips > unseen vehicles.
  Flexible models lose about 0.09 R² when whole vehicles are held out; linear models about 0.02. The model ranking changes too (Kendall τ 0.54).
* **Ensembles do not clearly beat the best single model on unseen vehicles.** The best ensemble reaches mean R² 0.79 against 0.78 for Random Forest and for a plain Ridge model;
  the gap is smaller than its bootstrap interval. Tree ensembles do beat non-ensemble models when the split leaks.
* **Why:** the five tree models make nearly the same errors (correlation 0.93 to 0.97 on the forecast tasks), and what they miss is second-to-second variation nobody predicts.
* **Three new ensemble designs did not help** (regime-gated stack, physics-anchored stack: about zero; persistence gate: clearly worse). They are reported as negative results.
* **Explanations:** averaging ensembles (Random Forest, Voting) give steadier SHAP rankings than boosting models; LIME agrees on direction but fits weakly.

## How it works

```mermaid
flowchart LR
    A["34 raw CSV files<br/>(public IMaTS-McGill data)"] --> B["Clean and cut into trips"]
    B --> C["Causal features<br/>dynamics, lags, rolling, air-flow"]
    C --> D["Target: now, 5 s ahead,<br/>or mean of next 5 s"]
    D --> E["Group-aware split<br/>unseen trips / unseen vehicles"]
    E --> F["Base models<br/>RF, ET, XGBoost, LightGBM, CatBoost, ..."]
    F --> G["Voting, Stacking,<br/>new designs N1-N3"]
    G --> H["MAE, MSE, RMSE, R²<br/>SHAP and LIME"]
```

No feature uses a future second or another trip, the CO₂ model never sees a fuel signal, and test data are whole trips or vehicles. Unit tests enforce all three.

## Quick start

**The app (Fuelprint), on any computer with Docker:** `docker compose up --build`, then open http://localhost:8000. Windows, Mac and Linux; no Python, Node, dataset or accounts needed. Step by step: [docs/RUN_WITH_DOCKER.md](docs/RUN_WITH_DOCKER.md). Without Docker: `make local` ([docs/RUN_LOCALLY.md](docs/RUN_LOCALLY.md)).

**The Stage 1 benchmark and notebooks:**

```bash
git clone https://github.com/MadhuShevva/fuel-co2-ensemble-prediction.git
cd fuel-co2-ensemble-prediction
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[explain,dev,notebooks]"
bash scripts/get_public_dataset.sh       # public data into Dataset/Data/
python -m pytest -q                      # 49 tests
```

`make help` lists the shortcuts. On macOS, XGBoost and LightGBM need `brew install libomp` (`bash scripts/setup_mac.sh` does everything).

## Where to look

| I want to | Go to |
|---|---|
| Understand the project | [docs/PROJECT_EXPLAINED.md](docs/PROJECT_EXPLAINED.md) |
| Run or change something | [docs/STAGE1_GUIDE.md](docs/STAGE1_GUIDE.md) |
| See the plots, SHAP and LIME | [notebooks/](notebooks/) |
| Check a number | [results/README.md](results/README.md) |
| Read the research findings | [docs/paper/findings.md](docs/paper/findings.md) |
| See why every change was made | [docs/DEVLOG.md](docs/DEVLOG.md) |
| See the app's design and status | [docs/stage2/README.md](docs/stage2/README.md) |
| Run the app | [docs/RUN_LOCALLY.md](docs/RUN_LOCALLY.md), [docs/DEPLOY.md](docs/DEPLOY.md) |

## Limitations

* The public data is small (25 usable vehicles, 71 trips), from one region; fuel is estimated from sensors, not measured. One repeat of the unseen-vehicle split was run.
* Forecasting a single second 5 s ahead is intrinsically limited, because the driver's next action is not in the past signals.
* SHAP and LIME describe what a model relies on, not physical causation.
* Reported numbers use every 6th second of the training rows (`STRIDE=6`); test sets are complete.

## Team

Shevva Madhusudhan Reddy, Kallu Abhinav Reddy, Modhumpelly Jayavardhan. Guide: Dr. N. Satyanarayana, Professor, CVR College of Engineering, Hyderabad.

## Citation and licence

Code: [MIT](LICENSE). Data: Alakus, C., Miranda-Moreno, L., Labbe, A., Perez Villasenor, A. & Sun, L. (2024),
*Modeling Vehicle CO2 Emissions: Assessing Alternative Methods, Lag Effects, and Internal-External Factors*. To cite this repository, see [CITATION.cff](CITATION.cff).
