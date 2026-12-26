# Scripts

Run from the repository root with the environment active (`pip install -e ".[explain,dev,notebooks]"`).

| Script | Purpose |
|---|---|
| `setup_mac.sh` | One-shot macOS setup: Homebrew tools, virtual environment, all Stage I and Stage II packages, data, tests |
| `get_public_dataset.sh` | Download the public IMaTS-McGill files into `Dataset/Data/` |
| `run_stage1.sh` | Reproduce every Stage I result in order (tune, ablate, compare, robustness, final models, notebooks). `STRIDE=1` for full resolution |
| `tune_models.py` | Randomised search for XGBoost, LightGBM and CatBoost with `GroupKFold` |
| `ablate_features.py` | Base vs extended features |
| `compare_models.py` | Train and score all models and ensembles; supports `--seeds`, `--stride`, `--horizons` |
| `make_tables.py` | Turn the comparison CSV into `results/TABLES.md` |
| `baseline.py` | Simple reference baselines |
| `forecast_experiments.py` | Early forecast experiments (feature sets, losses, targets) that led to the search |
| `forecast_search.py` | The 5-second-average forecast search: grouped CV for selection, test scored once, bootstrap, serving bundles |
| `build_notebooks.py` | Regenerate the two Stage I notebooks from templates (`FUELCO2_DATA` sets the data folder) |
