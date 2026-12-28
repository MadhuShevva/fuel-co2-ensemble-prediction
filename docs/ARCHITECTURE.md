# How the code fits together

The package `src/fuelco2/` holds one pipeline used by the notebooks, the command-line scripts and the paper benchmark, so a model is always
given features built exactly the way it was trained. Reading guide for running things: [STAGE1_GUIDE.md](STAGE1_GUIDE.md).

```
raw CSV files
   │  data.py        load files, clean, cut into trips
   ▼
trips (one row per second, with trip_id and vehicle_id)
   │  features.py    causal features + the target (now, 5 s ahead, or mean of the next 5 s)
   ▼
model frame (X, y, groups)
   │  splits.py      unseen-trip or unseen-vehicle split, stratified by vehicle class
   ▼
train / test
   │  models.py      base learners, Voting, Stacking, Extension Stacking (group-aware)
   │  train.py       fit, evaluate, save a bundle
   │  benchmark.py   33 models x 3 split protocols x 4 tasks, resumable jobs (paper)
   ▼
bundle (.joblib: model, feature list, background rows)
   │  predict.py     raw telemetry in, prediction out
   │  explain.py     SHAP and LIME contributions with plain-language feature names
   ▼
metrics (evaluate.py)  ·  explanations
```

## Files

| File | Responsibility |
|---|---|
| `config.py` | Constants: targets, limits for impossible values, windows, lags, seed |
| `data.py` | Load, clean (timestamps, duplicates, invalid values, short gaps) and segment into trips |
| `features.py` | Causal features (base, extended and long-context profiles) and the future target; guarantees nothing leaks across trips |
| `splits.py` | Group-aware train/test splits |
| `models.py` | Model zoo, default and tuned parameters, `GroupedStacking` (Ridge meta-model on out-of-fold predictions) |
| `evaluate.py` | MAE, MSE, RMSE, R² |
| `train.py` | Command-line training of one model and saving its bundle |
| `predict.py` | Inference from a saved bundle |
| `explain.py` | Exact SHAP contributions (also for the stack), LIME, plain-language feature names and cause groups, SHAP/LIME agreement |
| `benchmark.py` | Paper benchmark: fold design for the three protocols (random rows P1, unseen trips P2, unseen vehicles P3), the 33 models, derived ensembles (voting, stacks, meta-regressor stacks, N1 regime-gated, N2 physics-anchored, N3 persistence gate) |

## Design decisions worth knowing

* **Group-aware everything.** Neighbouring seconds are almost identical, so a random row split puts near-copies of test rows in training and inflates scores. Splits and cross-validation keep whole trips or vehicles together. The random split is still run, deliberately, as protocol P1, to measure the inflation.
* **The stack is group-aware.** The meta-model trains on out-of-fold predictions made by `GroupKFold`, so no trip or vehicle leaks between the base level and the meta level.
* **SHAP is exact for the stack.** The meta-model is linear, so the SHAP values of the stack equal the weighted sum of its members' SHAP values.
* **Predictions are stored, ensembles derived.** The benchmark saves each base model's test and out-of-fold predictions once per job and builds every ensemble afterwards from them, so a new ensemble does not need a re-fit of its members.
* **Uncertainty from vehicles, not rows.** Per-vehicle sufficient statistics (n, sum of y, sum of y², squared and absolute error) are committed in `results/paper/per_vehicle.csv`; every R², MAE, RMSE and bootstrap interval is computed from that small file (resampling vehicles, 2,000 times).
* **Fuel history.** The 5-second fuel forecast uses recent fuel history; the current-second fuel model and the CO₂ models never see a fuel signal as input.

## Tests (`tests/`, 49)

Trip boundaries, target alignment (single-second and window targets), feature causality (changing future rows must not change earlier features, long-context features included),
no fuel columns in CO₂ features, no GPS in the long-context profile, split integrity, ensemble construction, stacking training, SHAP additivity (boosting, forest and linear models),
plain names for every feature in every profile, SHAP/LIME agreement, the benchmark's folds and ensembles (no group appears on both sides), and the statistics (cluster bootstrap, per-vehicle R², Holm).
