# Scripts

Run from the repository root with the environment active (`pip install -e ".[explain,dev,notebooks]"`).

| Script | Purpose |
|---|---|
| `setup_mac.sh` | One-shot macOS setup: Homebrew tools, virtual environment, all packages, data, tests |
| `get_public_dataset.sh` | Download the public IMaTS-McGill files into `Dataset/Data/` |
| `run_stage1.sh` | Reproduce every Stage I result in order (tune, ablate, compare, robustness, final models, notebooks). `STRIDE=1` for full resolution |
| `tune_models.py` | Randomised search for XGBoost, LightGBM and CatBoost with `GroupKFold` |
| `ablate_features.py` | Base vs extended features |
| `compare_models.py` | Train and score all models and ensembles; supports `--seeds`, `--stride`, `--horizons` |
| `make_tables.py` | Turn the comparison CSV into `results/TABLES.md` |
| `baseline.py` | Simple reference baselines |
| `forecast_experiments.py` | Early forecast experiments (feature sets, losses, targets) that led to the search |
| `forecast_search.py` | The 5-second-average forecast search: grouped CV for selection, test scored once, bootstrap, serving bundles |
| `build_notebooks.py` | Regenerate the two notebooks in `notebooks/` from templates (`FUELCO2_DATA` sets the data folder) |
| `paper_benchmark.py` | Paper benchmark: resumable jobs (task, protocol, repeat, fold) that store every model's predictions |
| `paper_derive.py` | Derive voting, stacks and the new designs from stored predictions; write `results/paper/per_vehicle.csv` |
| `paper_stats.py` | Scores and the five registered contrasts with vehicle-cluster bootstrap intervals and Holm p-values |
| `paper_leakage.py` | How much a random split inflates scores, and how much the model ranking changes (Kendall tau) |
| `paper_why.py` | Why ensembles add little: error correlation, ambiguity, regime and vehicle breakdowns |
| `paper_explain.py` | SHAP stability across resampled training vehicles, SHAP against LIME, feature groups |
| `paper_tables.py` | Generate `docs/paper/tables.md` from the committed result files |
| `mirror_push.sh` | Helper that copies the repository history to a second GitHub repository (team mirror) |

Stage II scripts (sample builder, API export, migration and key checks, local runner) are on the branch `archive/stage2-full`.
