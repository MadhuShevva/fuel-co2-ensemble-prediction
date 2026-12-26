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
   ▼
metrics (evaluate.py)  ·  explanations
```

## Modules

| File | Responsibility |
|---|---|
| `config.py` | Constants: targets, limits for impossible values, windows, lags, seed |
| `data.py` | Load, clean (timestamps, duplicates, invalid values, short gaps) and segment into trips |
| `features.py` | Causal features (base and extended) and the future target; guarantees nothing leaks across trips |
| `splits.py` | Group-aware train/test splits |
| `models.py` | Model zoo, default and tuned parameters, `GroupedStacking` (Ridge meta-model on out-of-fold predictions) |
| `evaluate.py` | MAE, MSE, RMSE, R² |
| `train.py` | Command-line training of one model and saving its bundle |
| `predict.py` | Inference from a saved bundle |
| `explain.py` | Exact SHAP contributions (also for the stack), LIME, feature descriptions |

## Design decisions worth knowing

* **Why group-aware everything.** Neighbouring seconds are almost identical, so a random row split would put near-copies of test rows in training and inflate scores. Splits and cross-validation keep whole trips or vehicles together.
* **Why the stack is group-aware.** The meta-model is trained on out-of-fold predictions made by `GroupKFold`, so no trip or vehicle leaks between the base level and the meta level.
* **Why SHAP is exact for the stack.** The meta-model is linear, so the SHAP values of the stack equal the weighted sum of its members' SHAP values.
* **Fuel history.** The 5-second fuel forecast uses the recent fuel history; the current-second fuel model and the CO₂ models never see a fuel signal as input.

## Tests (`tests/test_pipeline.py`)

Trip boundaries, target alignment, feature causality (changing future rows must not change earlier features), no fuel columns in
CO₂ features, split integrity, ensemble construction, stacking training and SHAP additivity.
