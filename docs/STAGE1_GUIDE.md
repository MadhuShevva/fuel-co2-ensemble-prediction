# Stage 1 guide

Stage 1 is the whole project on this branch: a pipeline that estimates a vehicle's fuel and CO₂ rate from OBD/PEMS data, forecasts
it five seconds ahead, compares ensembles with other models, and explains the predictions with SHAP and LIME. This page tells you
where everything is and how to run it. For the story of the project, read [PROJECT_EXPLAINED.md](PROJECT_EXPLAINED.md).

## The folder tree

```
.
├── README.md             start here
├── src/fuelco2/          the code (one small package, 11 files)
├── tests/                49 unit tests, run on small synthetic data
├── scripts/              command-line experiments (one script = one experiment)
├── notebooks/            two executed notebooks (CO₂ and fuel) with plots, SHAP and LIME
├── results/              every table and figure behind a number; results/paper/ is the paper benchmark
├── docs/                 guides, results write-ups, the paper workspace, the Stage 2 plan
├── Dataset/              where the public data is downloaded (not committed)
├── Models/               where trained models are saved (not committed)
├── Makefile              shortcuts: make help
└── pyproject.toml, requirements.txt, LICENSE, CITATION.cff
```

## The code in `src/fuelco2/`

The pipeline reads left to right; each file does one job.

| Step | File | What it does |
|---|---|---|
| 1 | `config.py` | Constants: signal names, limits for impossible values, windows, lags, the random seed |
| 2 | `data.py` | Load the CSV files, clean them, cut each file into trips |
| 3 | `features.py` | Build features from the current and past seconds only, and the target (current second, or the value 5 s ahead, or the mean of the next 5 s) |
| 4 | `splits.py` | Hold out whole trips or whole vehicles, never random rows |
| 5 | `models.py` | The five tree models, Voting, Stacking, Extension Stacking |
| 6 | `train.py` | Command-line training of one model; saves it under `Models/` |
| 7 | `predict.py` | Load a saved model and predict from raw telemetry |
| 8 | `evaluate.py` | MAE, MSE, RMSE, R² |
| 9 | `explain.py` | SHAP values (exact, also for stacks), LIME, plain-language names for every feature |
| 10 | `benchmark.py` | The paper benchmark: 33 models, three split protocols, the three new ensemble designs |

Two rules the code enforces and the tests check: **no leakage** (a feature never uses a future second or another trip; the CO₂ model
never sees a fuel signal) and **grouped evaluation** (test data are whole trips or whole vehicles).

## Set up

```bash
python3.12 -m venv .venv && source .venv/bin/activate     # Python 3.10 to 3.13
pip install -e ".[explain,dev,notebooks]"                  # make install does the same
bash scripts/get_public_dataset.sh                         # downloads the public data into Dataset/Data/
python -m pytest -q                                        # 49 tests, about half a minute
```

On macOS, XGBoost and LightGBM need `brew install libomp`; `bash scripts/setup_mac.sh` does the whole setup.

## What to run for what

| I want to | Command | Time |
|---|---|---|
| Check that the code works | `python -m pytest -q` | 30 s |
| Look at the analysis, plots, SHAP and LIME | open `notebooks/Co2_Notebook.ipynb` or `notebooks/Fuel_Notebook.ipynb` | reading |
| Train one model | `python -m fuelco2.train --data-dir Dataset/Data --target co2 --horizon 5 --split vehicle --model ext_grouped_stacking --params results/tuned_params.json` | minutes |
| Reproduce the first-round results (tables in `results/`) | `bash scripts/run_stage1.sh` (or `make stage1`) | about an hour |
| Re-run the paper benchmark | see below | many hours, resumable |
| Rebuild the paper tables from the committed results | `make paper` | seconds |
| Rebuild and re-run the notebooks | `make notebooks` | about 30 min |

### Re-running the paper benchmark

The benchmark is split into small jobs (task, protocol, repeat, fold). Each finished job is saved in `results/paper/jobs/` and skipped next
time, so you can stop and resume, and several machines can share the work. Run these from the repository root with `PYTHONPATH=src`:

```bash
python scripts/paper_benchmark.py --data-dir Dataset/Data --list                      # what is done and what is left
python scripts/paper_benchmark.py --data-dir Dataset/Data --protocols P3 --max-seconds 540   # run jobs for 9 minutes
python scripts/paper_derive.py        # derive all ensembles from the stored predictions; writes results/paper/per_vehicle.csv
python scripts/paper_stats.py --protocol P3    # scores and the registered contrasts (also P1, P2)
python scripts/paper_leakage.py       # how much a random split inflates scores; ranking changes (Kendall tau)
python scripts/paper_why.py           # why ensembles add little: error correlation, ambiguity, regimes
python scripts/paper_explain.py --data-dir Dataset/Data --stage fit --max-seconds 400    # SHAP stability resamples (resumable)
python scripts/paper_explain.py --data-dir Dataset/Data --stage report
python scripts/paper_tables.py        # docs/paper/tables.md from the result files
```

The three split protocols: **P1** random rows (leaky on purpose, to measure the inflation), **P2** unseen trips, **P3** unseen vehicles (the primary one).
Design, hypotheses and decision rules were written before any run: [paper/stage1-benchmark-prereg.md](paper/stage1-benchmark-prereg.md).

## Where each result lives

| Question | File |
|---|---|
| Every model, every metric, first round | `results/TABLES.md` and `docs/RESULTS.md` |
| The 5-second-average forecast and how it was chosen | `docs/FORECAST.md`, `results/forecast_search_*.csv` |
| The paper benchmark in words | `docs/paper/findings.md` |
| The paper benchmark in numbers | `docs/paper/tables.md`, `results/paper/*.csv` |
| What changed and why, step by step | `docs/DEVLOG.md` |
| What each folder in `results/` is | `results/README.md` |

## How to read a number

* **T+0** estimates the current second; **T+5** forecasts one second 5 s ahead; **W5** (also "window") forecasts the mean of the next 5 s.
* R² compares a model with always predicting the average (1 is perfect). R² on different targets cannot be compared with each other.
* **Unseen trips** keeps whole trips out of training. **Unseen vehicles** keeps whole vehicles out and is stricter, because a model can
  recognise a car it has seen before.
* Compare two models only through their uncertainty interval (a vehicle-cluster bootstrap in the paper tables). Differences of a few
  hundredths of R² are usually inside it.

## Adding a model

1. Add it to `make_model` in `src/fuelco2/benchmark.py` (name → scikit-learn style estimator) and to the model list in the same file.
2. Run `python scripts/paper_benchmark.py ... --protocols P3` for the new name, then `paper_derive.py` and `paper_stats.py`.
3. Add a test in `tests/test_benchmark.py`; run `python -m pytest -q`.

## Where Stage 2 went

The web application (accounts, upload, dashboard, grounded chatbot) was built up to its tenth module and then moved off this branch to keep
Stage 1 simple. The code is on the branch `archive/stage2-full`; its specifications and status are in [stage2/README.md](stage2/README.md).
