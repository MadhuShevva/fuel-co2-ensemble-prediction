# Repository guide

One page that explains every part of this repository: what it is, why it exists and whether it is stored in git.

## Suggested reading order

1. [`README.md`](../README.md): what the project does and the headline results.
2. [`Co2_Notebook.ipynb`](../Co2_Notebook.ipynb) (or the fuel one): the whole analysis step by step, with plots, SHAP and LIME.
3. [`docs/RESULTS.md`](RESULTS.md): the numbers in full, with the repeated-split check.
4. [`docs/ARCHITECTURE.md`](ARCHITECTURE.md) and `src/fuelco2/`: how the code works.
5. [`docs/FORECAST.md`](FORECAST.md): how the 5-second forecast was chosen and tested.
6. [`docs/ROADMAP.md`](ROADMAP.md) and [`docs/stage2/`](stage2/README.md): what comes next (Stage II, module by module).

## Map of the repository

Legend: **in git** means the file is committed; **generated** means a script creates it and git ignores it.

### Top level

| Path | What it is | Status |
|---|---|---|
| `README.md` | Front page: summary, results, quick start | in git |
| `Co2_Notebook.ipynb`, `Fuel_Notebook.ipynb` | Stage I analysis, one per target, executed with outputs | in git (rebuilt by `scripts/build_notebooks.py`) |
| `pyproject.toml` | Package definition and optional dependency groups (`explain`, `dev`, `notebooks`, `stage2`) | in git |
| `requirements.txt`, `requirements-stage2.txt` | Flat dependency lists for people who prefer `pip install -r` | in git |
| `Makefile` | Shortcuts: `make install`, `data`, `test`, `stage1`, `notebooks` (`make help` lists them) | in git |
| `LICENSE`, `CITATION.cff` | MIT licence; how to cite the project | in git |
| `.gitignore` | Keeps data, models and caches out of git | in git |
| `.github/workflows/ci.yml` | Runs the tests on every push | in git |

### `src/fuelco2/`: the pipeline

| File | Role |
|---|---|
| `config.py` | Constants: targets, limits, window sizes, lags, seed |
| `data.py` | Load, clean, cut into trips |
| `features.py` | Causal features and the future target |
| `splits.py` | Unseen-trip and unseen-vehicle splits |
| `models.py` | Base learners, Voting, Stacking, group-aware Extension Stacking |
| `evaluate.py` | MAE, MSE, RMSE, R² |
| `train.py` | Train one model from the command line and save it |
| `predict.py` | Forecast from a saved model |
| `facts.py` | Stage II M2: every number about a trip, computed once (`TripFacts`); findings and answers may only quote these |
| `serving.py` | Stage II M1: loads the served bundles, checks them against the manifest, returns estimate and forecast with the 'stays as now' baseline |
| `explain.py` | SHAP and LIME in plain language, plain feature names and driver groups |
| `diagnose.py` | Stage II M4: findings and tips from the trip facts (idling, hard driving, cold start, peers, data quality), thresholds in `config.FINDINGS`, evidence/tip/language lint |
| `chat.py` | Grounded question answering: scope gate, risk check, number guard, facts sanitiser, LLM adapters, rule-based fallback |

### `tests/`

`test_pipeline.py`, `test_report_chat.py`, `test_chat_m5.py` and `conftest.py` (a small fake telemetry file). The tests check that trips are cut correctly, the target lines up with the right second,
no feature can see the future, no fuel signal reaches the CO₂ model, splits never share a trip or vehicle, and the stack's SHAP values add up. Run with `python -m pytest -q`.

### `scripts/`

Command-line experiments and setup helpers; table in [`scripts/README.md`](../scripts/README.md). `run_stage1.sh` runs everything in order.

### `evals/`

Module evaluations (`run_m1.py`, ...), `make_report.py` and the generated `REPORT.md`; raw results in `evals/results/`. Run with `make eval`.

### `results/`

All tables behind the reported numbers; index in [`results/README.md`](../results/README.md). **In git**, so every number can be checked without rerunning anything.

### `docs/`

| File | Content |
|---|---|
| `REPO_GUIDE.md` | This page |
| `RESULTS.md` | Findings, repeated-split check, feature ablation, caveats |
| `ARCHITECTURE.md` | Code structure and design decisions |
| `DEVLOG.md` | Every change in order, with the reason and the check; one entry per module |
| `paper/` | Research paper workspace: pre-registration, outline, evidence ledger, literature check |
| `FORECAST.md` | The search for a stronger 5-second forecast, selected by CV and tested once |
| `ROADMAP.md` | Stage I checklist, Stage II pointer and research track |
| `STAGE2_PLAN.md` | Short pointer to `stage2/` |
| `stage2/` | Stage II specification: overview, modules M1 to M11, privacy and security, evaluation framework, research track |

### `Dataset/`

`README.md` describes the public IMaTS-McGill data. The CSV files go into `Dataset/Data/` via `bash scripts/get_public_dataset.sh`. **Generated, not in git.**

### `Models/`

Saved Extension Stacking models (`Co2/`, `Fuel/`, one file per split) created by training, and the small serving bundles in `Models/serving/` (current-second and 5-second-average LightGBM models used by the app). **Generated, not in git.** The notebooks need them for the SHAP/LIME sections.

### `archive/synthetic_data_run/`

A note explaining that an early run used synthetic data, so its R² of about 0.97 is **not** a result on the public dataset and must not be quoted. In git for the record only.

## Common tasks

| I want to... | Do this |
|---|---|
| Set everything up | `pip install -e ".[explain,dev,notebooks]"`, then `bash scripts/get_public_dataset.sh` |
| Check nothing is broken | `python -m pytest -q` |
| Reproduce all results | `bash scripts/run_stage1.sh` |
| Add a new feature | edit `src/fuelco2/features.py`, add a test in `tests/test_pipeline.py`, rerun `scripts/compare_models.py` |
| Add a new model | add it in `src/fuelco2/models.py` (`make_base` and `DEFAULT_PARAMS`), then rerun the comparison |
| Refresh the notebooks | `python scripts/build_notebooks.py` then execute them (`make notebooks`) |
