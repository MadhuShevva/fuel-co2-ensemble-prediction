# Ensemble Learning Framework for Vehicle Fuel Consumption and CO₂ Emission Prediction

Predicting **fuel rate** and **CO₂ emission rate** 5 seconds ahead from real-world automotive driving data, using tuned tree-based models combined into **Voting** and **Stacking** ensembles, and explained with **SHAP** and **LIME**.

> B.Tech final-year major project — Computer Science (Data Science), CVR College of Engineering, Hyderabad.

---

## Highlights

- **Data:** 34 vehicles, 170 trips, ~105K one-second samples after cleaning, 100+ engineered features.
- **Models:** Random Forest, Extra Trees, XGBoost, LightGBM, CatBoost, plus Voting and Stacking ensembles.
- **Honest evaluation:** every model is tested on **unseen trips** *and* on **unseen vehicles** (grouped splits, grouped CV), not on a random row split.
- **Best result:** the Extension Stacking ensemble reaches **R² = 0.977 (CO₂)** and **R² = 0.966 (fuel)** on unseen trips, and **0.975 / 0.963** on unseen vehicles.
- **Explainability:** SHAP and LIME explanations for the final stacking models.

## Results

Test-set performance of the best single model and the best ensemble (full tables for all models are in [`results/`](results/)).

| Target | Split | Best single model (R²) | Extension Stacking: R² | MAE | RMSE |
|---|---|---|---|---|---|
| CO₂ rate (g/s) | Unseen trips | LightGBM (0.9763) | **0.9770** | 0.2101 | 0.263 |
| CO₂ rate (g/s) | Unseen vehicles | LightGBM (0.9742) | **0.9746** | 0.2068 | 0.261 |
| Fuel rate (g/s) | Unseen trips | LightGBM (0.9655) | **0.9659** | 0.0868 | 0.109 |
| Fuel rate (g/s) | Unseen vehicles | Extra Trees (0.9632) | **0.9633** | 0.0859 | 0.108 |

The ensemble gains over the best single model are small but consistent across both targets and both splits; the larger benefit is robustness (e.g. CO₂ MSE is ~6% lower than Random Forest on unseen trips).

RMSE in `results/*.csv` is computed as `sqrt(MSE)`.

## Problem formulation

| | CO₂ model | Fuel model |
|---|---|---|
| Target | `CO2 Rate [g.s-1]` at *t + 5 s* | `Fuel Rate1 [g.s-1]` at *t + 5 s* |
| Inputs | engine / vehicle signals, engineered features (fuel signals excluded) | same, plus lagged fuel-rate features |
| Notebook | [`Co2_Notebook.ipynb`](Co2_Notebook.ipynb) | [`Fuel_Notebook.ipynb`](Fuel_Notebook.ipynb) |

## Pipeline

1. **Load** 34 per-experiment CSV files (one folder per vehicle class) and tag each row with vehicle, experiment and class.
2. **Clean** — remove physically impossible values (negative / out-of-range speed, rpm, MAF, acceleration, CO₂, fuel), drop duplicate timestamps, interpolate short gaps (≤ 3 s).
3. **Segment trips** — a new trip starts after a gap > 60 s; trips shorter than 30 s are dropped (170 trips remain).
4. **Feature engineering**
   - *Driving dynamics:* engine load, jerk, rpm/speed change, `v·a`, power proxy, rpm-per-speed.
   - *Behavioural flags:* idle, hard acceleration/braking, high speed, stop-and-go.
   - *Trip-level (cumulative):* distance, max/mean speed, mean rpm, idle fraction.
   - *Temporal:* elapsed time, cold start, hour of day, vehicle class one-hot.
   - *Statistical:* lags (1, 2, 3, 5) and rolling mean/std (5, 10) of key signals.
5. **Split** (80/20, stratified by vehicle class)
   - **Trip-wise:** 136 train / 34 test trips.
   - **Vehicle-wise:** 27 train / 7 test vehicles — a harder test of generalization to cars the model has never seen.
6. **Train** each base model with `RandomizedSearchCV` (8 iterations, `GroupKFold(3)`, RMSE scoring).
7. **Ensemble** — Voting and Stacking (Ridge meta-learner) over the tuned models, then an *Extension* version built from RF, Decision Tree, XGBoost, LightGBM, CatBoost and Linear Regression.
8. **Explain** — SHAP and LIME on the final stacking models.

## Repository structure

```
.
├── Co2_Notebook.ipynb        # CO₂ rate prediction: full pipeline, models, ensembles, XAI
├── Fuel_Notebook.ipynb       # Fuel rate prediction: full pipeline, models, ensembles, XAI
├── Dataset/
│   ├── README.md             # dataset description + where to put the files
│   └── Data/                 # place the vehicle CSV files here (git-ignored)
├── Models/
│   ├── Co2/                  # saved CO₂ models (.sav, git-ignored)
│   └── Fuel/                 # saved fuel models (.sav, git-ignored)
├── results/
│   ├── results_co2.csv       # metrics for every model/split (CO₂)
│   ├── results_fuel.csv      # metrics for every model/split (fuel)
│   └── make_tables.py        # regenerates the CSVs
├── docs/
│   └── ROADMAP.md            # Stage 2 plan (API, dashboard, chatbot, deployment)
├── requirements.txt
├── LICENSE
└── README.md
```

The notebooks use relative paths (`Dataset/Data`, `Models/Co2`, `Models/Fuel`), so keep them in the repo root and launch Jupyter from there.

## Getting started

```bash
git clone https://github.com/<your-username>/fuel-co2-ensemble-prediction.git
cd fuel-co2-ensemble-prediction

python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# put the dataset in Dataset/Data/ (see Dataset/README.md), then:
jupyter lab
```

Run `Co2_Notebook.ipynb` and/or `Fuel_Notebook.ipynb` top to bottom. Trained models are written to `Models/Co2/` and `Models/Fuel/`; the XAI sections load them from there.

> Hyperparameter search and the stacking models are CPU-heavy. Expect a long run on a laptop.

## Status and roadmap

| Stage | Scope | Status |
|---|---|---|
| **1** | Data pipeline, models, Voting/Stacking ensembles, evaluation, SHAP/LIME | ✅ Done |
| **2** | FastAPI backend, web dashboard, LLM-powered chatbot, integration and deployment | 🚧 Planned — see [`docs/ROADMAP.md`](docs/ROADMAP.md) |

## Team

- Shevva Madhusudhan Reddy
- Kallu Abhinav Reddy
- Modhumpelly Jayavardhan

**Guide:** Dr. N. Satyanarayana, Professor, CVR College of Engineering, Hyderabad.

## License

Released under the [MIT License](LICENSE).
