# Results folder

Everything here is produced by the scripts in `../scripts/` from the public dataset.

| File | What it is | Made by |
|---|---|---|
| `TABLES.md` | Readable tables: every model, every metric, both splits, both horizons | `scripts/make_tables.py` |
| `public_dataset_comparison.csv` / `.md` | The main comparison (standard split, seed 42): MAE, MSE, RMSE, R² per model | `scripts/compare_models.py` |
| `public_dataset_robustness.csv` / `.md` | Same comparison for the 5 s forecast on three more random grouped splits (seeds 0 to 2) | `scripts/compare_models.py --seeds ...` |
| `public_dataset_baseline.csv` | Simple baselines for reference | `scripts/baseline.py` |
| `feature_ablation.csv` | LightGBM with base vs extended features | `scripts/ablate_features.py` |
| `tuned_params.json` | Best hyperparameters found for XGBoost, LightGBM and CatBoost | `scripts/tune_models.py` |
| `final_<target>_<split>_h5.json` | Metrics of the saved final models (Extension Stacking) | `python -m fuelco2.train` |
| `forecast_experiments.csv` | Early forecast experiments (feature sets, losses, targets) | `scripts/forecast_experiments.py` |
| `forecast_search.csv`, `forecast_search_cv.csv`, `forecast_search_tuning.csv` | Candidates, grouped-CV scores and tuning trials of the 5-second-average search | `scripts/forecast_search.py` |
| `forecast_search_test.csv`, `forecast_search_test_per_vehicle.csv`, `forecast_search_test_bootstrap.csv` | Test-split scores (once), per-vehicle scores and cluster-bootstrap gains | `scripts/forecast_search.py` |
| `forecast_search_cv_vs_test.png` | CV against test scores of the candidates | `scripts/forecast_search.py` |
| `tuned_params_forecast.json` | Tuned hyperparameters of the served window model | `scripts/forecast_search.py` |
| `serving_co2_h5_win_long.json`, `serving_fuel_h5_win_long.json` | Held-out metrics of the served 5-second-average bundles | `scripts/forecast_search.py` |

Summary and interpretation: [`../docs/RESULTS.md`](../docs/RESULTS.md).
