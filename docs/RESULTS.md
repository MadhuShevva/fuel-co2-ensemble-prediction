# Results

All numbers come from the public IMaTS-McGill dataset (74 trips, 27 vehicles) and are reproducible with
`bash scripts/run_stage1.sh`. Raw files: [`results/`](../results/). Every model, every metric (MAE, MSE, RMSE, R²):
[`results/TABLES.md`](../results/TABLES.md).

**How to read this page.** *T+0* means estimating the current second; *T+5* means forecasting five seconds ahead.
*Unseen trips* keeps whole trips out of training; *unseen vehicles* keeps whole vehicles out (stricter).
R² is the share of variance explained (1.0 is perfect).

## Main comparison

R² on held-out data (standard split, seed 42; higher is better).

| Task | Unseen | Best single | Voting | Stacking | Ext. Stacking | Best model |
|---|---|---|---|---|---|---|
| Fuel, forecast 5 s ahead | trips | LightGBM 0.350 | 0.357 | 0.344 | 0.346 | **Voting 0.357** |
| Fuel, forecast 5 s ahead | vehicles | Random Forest 0.384 | 0.388 | 0.397 | 0.412 | **Ext. Stacking 0.412** |
| Fuel, current second | trips | Random Forest 0.955 | 0.938 | 0.948 | 0.946 | **Random Forest 0.955** |
| Fuel, current second | vehicles | XGBoost 0.902 | 0.897 | 0.902 | 0.904 | **Ext. Stacking (non-neg.) 0.908** |
| CO₂, forecast 5 s ahead | trips | LightGBM 0.438 | 0.438 | 0.431 | 0.432 | **Voting 0.438** |
| CO₂, forecast 5 s ahead | vehicles | Random Forest 0.375 | 0.382 | 0.324 | 0.350 | **Voting 0.382** |
| CO₂, current second | trips | LightGBM 0.913 | 0.913 | 0.911 | 0.911 | **Voting 0.913** |
| CO₂, current second | vehicles | Random Forest 0.904 | 0.904 | 0.904 | 0.920 | **Ext. Stacking (non-neg.) 0.924** |

## Findings

1. **Estimating the current second works well; forecasting 5 s ahead is hard.** R² is about 0.90–0.96 for T+0 but only about 0.35–0.44 for T+5, for every model. The next few seconds depend on what the driver does next, which the past signals cannot tell.
2. **Ensembles help only a little, and not always.** Across the 8 settings the best model was a Stacking variant in 3, Voting in 4 and a single model in 1. Extension Stacking vs the best single model: mean +0.000 R² (range -0.025 to +0.028); Voting: mean -0.001.
3. **Where stacking helps most is on unseen vehicles:** Fuel, forecast 5 s ahead +0.028; Fuel, current second +0.002; CO₂, forecast 5 s ahead -0.025; CO₂, current second +0.017 (Extension Stacking minus best single). A plausible reason is that the Linear Regression member extrapolates the physical link between air flow and emissions to vehicles with different operating ranges, which trees cannot.
4. **Repeated random splits (5 s forecast, mean ± sd):**
   - CO₂ unseen trips: Ext. Stacking 0.497 ± 0.030 vs XGBoost 0.486 ± 0.027 and Voting 0.491 ± 0.027 (3 random splits; Ext. Stacking beat the best single in 2/3)
   - CO₂ unseen vehicles: Ext. Stacking 0.443 ± 0.016 vs Random Forest 0.428 ± 0.016 and Voting 0.426 ± 0.026 (3 random splits; Ext. Stacking beat the best single in 3/3)
   - Fuel unseen trips: Ext. Stacking 0.486 ± 0.029 vs Random Forest 0.477 ± 0.031 and Voting 0.481 ± 0.026 (3 random splits; Ext. Stacking beat the best single in 3/3)
   - Fuel unseen vehicles: Ext. Stacking 0.415 ± 0.073 vs Random Forest 0.386 ± 0.043 and Voting 0.386 ± 0.043 (3 random splits; Ext. Stacking beat the best single in 2/3)
5. **Bottom line.** Extension Stacking is a competitive and sometimes best model, but its advantage over Voting or the best single model is small and depends on the setting. The most solid results are the leakage-free evaluation, the extended features and the accurate current-second estimate.

## Do the extended features help?

LightGBM with identical settings, base feature set vs extended feature set (R²,
[`results/feature_ablation.csv`](../results/feature_ablation.csv)):

| Target | Horizon | Unseen | Base features | Extended features | Change |
|---|---|---|---|---|---|
| CO₂ | T+0 | trips | 0.919 | 0.927 | +0.007 |
| CO₂ | T+0 | vehicles | 0.897 | 0.886 | -0.011 |
| CO₂ | T+5 | trips | 0.427 | 0.449 | +0.022 |
| CO₂ | T+5 | vehicles | 0.347 | 0.370 | +0.022 |
| Fuel | T+0 | trips | 0.952 | 0.949 | -0.003 |
| Fuel | T+0 | vehicles | 0.901 | 0.899 | -0.002 |
| Fuel | T+5 | trips | 0.313 | 0.348 | +0.036 |
| Fuel | T+5 | vehicles | 0.358 | 0.371 | +0.013 |

The extended set (air-flow physics, longer rolling windows, exponential averages, longer lags, time and distance since
the last stop) helps the 5-second forecasts and leaves the current-second estimate unchanged within noise.

## The 5-second-average forecast (what the app serves)

The tables above forecast **one second, 5 s ahead**. That is the weakest task, because the driver's next action is not in the
past signals. The application instead forecasts the **average rate over the next 5 seconds**. Full protocol, search tables and
the figure: [FORECAST.md](FORECAST.md). Headline (held-out R² on the 5-second-average target, scored once after selection by
grouped cross-validation on the training split only; [`results/forecast_search_test.csv`](../results/forecast_search_test.csv)):

| Target, unseen | "Stays as now" | Stage I single-second model | Stage I model, window target | Served model |
|---|---|---|---|---|
| CO₂, vehicles | 0.554 | 0.500 | 0.585 | 0.593 |
| CO₂, trips | 0.498 | 0.638 | 0.654 | 0.654 |
| Fuel, vehicles | 0.573 | 0.519 | 0.657 | 0.652 |
| Fuel, trips | 0.378 | 0.550 | 0.614 | 0.634 |

* The gain over the Stage I single-second model is large (+0.09 to +0.13 on vehicles for CO₂ and fuel) and comes mostly from the
  **change of target**. The gain of the searched model over the Stage I model trained on the same target is -0.005 to +0.020 and only
  fuel on unseen trips has a bootstrap interval that excludes zero ([`results/forecast_search_test_bootstrap.csv`](../results/forecast_search_test_bootstrap.csv)).
* A model that only repeats the current rate is a strong baseline on unseen vehicles (0.55 to 0.57). On a plug-in hybrid
  (Chevrolet Volt) it beats the model outright; only one hybrid is in the test set, so this is a lead, not a conclusion.
* R² on different targets (single second, 5-second average, current second) are **not comparable** with each other.

## Caveats

* Only 74 trips and 27 vehicles are available, so one split moves by a few hundredths of R². The repeated-split check above
  is the better guide to the ranking.
* Training used every 6th second of the training rows (neighbouring seconds are near-duplicates); test sets are complete.
  `STRIDE=1 bash scripts/run_stage1.sh` reproduces the results at full resolution (slow).
* SHAP and LIME describe what the model relies on, not physical causation. Engine load and intake manifold pressure are strongly
  correlated, so their attributions partly offset each other and should be read as a group.
