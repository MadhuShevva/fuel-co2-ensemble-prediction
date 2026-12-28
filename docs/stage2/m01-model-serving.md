# M1: Model serving (estimate and 5-second forecast)

> **Status of the code (28 Dec 2026):** M1 is back on `main`, restored module by module from the archive branch `archive/stage2-full`. Present on `main`: `src/fuelco2/serving.py`, `Models/serving/manifest.json`, `tests/test_serving.py`, `evals/run_m1.py`, `make serving` and `make eval-m1`. The four bundles are git-ignored; `make serving` trains them in about two minutes (needs the dataset). Modules M2 onward are still only on the archive branch until each is restored and approved.

**Depends on:** nothing (Stage I code). **Used by:** M2, M3, M4, M6.

## Purpose

Turn a cleaned trip into two numbers per second, for fuel and for CO₂:

* **Estimate** (T+0): the rate in the current second from the current signals. Held-out R² about 0.90 (fuel) and 0.91 to 0.92 (CO₂).
* **Forecast** (T+1..T+5 average): the mean rate over the next five seconds. Held-out R² 0.59 to 0.65 on its own target; see [../FORECAST.md](../FORECAST.md).

## Status

**Built and evaluated (see `evals/REPORT.md` and `docs/DEVLOG.md`).**

| Piece | State |
|---|---|
| `ServingModels` (`src/fuelco2/serving.py`): lazy loading, SHA-256 check against the manifest, estimate and forecast frames | done, 8 tests |
| Estimate bundles `Models/serving/{Co2,Fuel}/lgbm_vehicle_h0.joblib` (about 1 MB each) | trained, git-ignored |
| Forecast bundles `.../lgbm_vehicle_h5_win.joblib` (about 3.6 MB each, long context, no GPS) | trained, git-ignored |
| `Models/serving/manifest.json` (hash, task, metrics, size) | written and committed |
| "Stays as now" baseline beside every forecast (measured, else estimated) | done |
| `reliability()` with cautions, `version()`, `model_version()` | done |
| Evaluation `evals/run_m1.py` and `make eval` | all gates pass |
| Extension Stacking as the estimator, with spread and coverage test | not done (tasks 4 and 5); LightGBM stays the default |

## Scope

In: loading bundles once at start-up, batch prediction per trip, the baseline, a per-vehicle-type reliability record, version strings.
Out: training (stays in `fuelco2.train`), retraining from user data (see the research track), GPU use.

## Contract (Python)

```python
class ServingModels:
    def __init__(self, root: Path): ...                      # loads the four bundles lazily, checks feature lists
    def estimate(self, trips: pd.DataFrame, target: Literal["co2","fuel"]) -> pd.DataFrame
        # columns: trip_id, timestamp, estimate_gs, spread_gs (optional), model_version
    def forecast(self, trips: pd.DataFrame, target) -> pd.DataFrame
        # columns: trip_id, timestamp, window_start, window_end, forecast_gs, stays_as_now_gs, model_version
    def reliability(self, target, vehicle_class) -> dict    # held-out R2/MAE per task, n_vehicles_in_class, cautions
    def version(self) -> dict                               # bundle file hashes, package version, training data hash
```

* `spread_gs` is the standard deviation of the stack's member predictions (only when the Extension Stacking bundle is used). It is shown as a
  "model agreement" indicator, not as a confidence interval, until M1's coverage test below says otherwise.
* `stays_as_now_gs` is the current measured rate when the log contains it, otherwise the current estimate. The UI always shows both.
* The fuel model needs the recent fuel rate as an input for the forecast; when the log has no measured fuel rate the app offers the
  estimate only and says why.

## Data and artefacts

`Models/serving/manifest.json`: for every bundle its file name, SHA-256, target, task, feature count, training split, held-out metrics
and the date. The API's `/health` returns the manifest summary so a report can state which model produced it.

## Evaluation (gates in `evals/`)

| Check | Gate |
|---|---|
| Reproduction: score each bundle on the stored held-out vehicles | R² within ±0.005 of the manifest (CO₂ h0 0.892, fuel and forecast values from `results/serving_*.json`) |
| Leakage guard: CO₂ inputs contain no fuel signal; served profile has no GPS | unit tests (exist) |
| Latency: one 60-minute trip (3,600 s) end to end on a 2-core machine | p95 under 2 s for features and both models |
| Memory: all four bundles loaded | under 400 MB resident |
| Baseline comparison reported per vehicle class | table in `evals/REPORT.md`; the model must be shown next to "stays as now", never alone |
| Spread usefulness (reported, not gated) | Spearman correlation of `spread_gs` with absolute error on held-out vehicles; and the share of true values inside estimate ± 2 spread |
| Hybrid check (reported, not gated) | R² of model and of "stays as now" on the HEV test vehicle; feeds the research track |

## Acceptance tests

* `test_serving_reproduces_manifest_metrics` (needs data; marked `slow`, run in `make eval`, not in every CI run).
* `test_estimate_and_forecast_shapes_and_columns` on the synthetic fixture.
* `test_co2_serving_never_requires_fuel_columns`, `test_forecast_without_gps_columns`.
* `test_forecast_baseline_matches_current_rate`.
* `test_manifest_hash_matches_files` (a changed bundle without a new manifest fails).

## Tasks

1. Write `fuelco2/serving.py` with `ServingModels` over the existing `Predictor` (0.5 day).
2. Add the manifest writer to `fuelco2.train` and generate it for the four bundles (0.5 day).
3. Add the baseline column and the reliability records (0.5 day).
4. Decide on Extension Stacking for the estimate: train a vehicle-split bundle at stride 6, measure size and latency; keep LightGBM if the bundle is over 10 MB or latency fails (1 day).
5. Spread and coverage experiment (0.5 day).
6. Tests and the `serving` section of `make eval` (0.5 day).

## Risks

* Free hosts have small memory: keep LightGBM bundles as the default and load lazily.
* A user's vehicle can be unlike the 27 training vehicles: always show the class, the number of training vehicles in it and the held-out score for that class.
* Only one hybrid is in the test set: say so wherever hybrid results are shown.
