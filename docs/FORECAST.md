# Improving the 5-second forecast

Stage I's 5-second forecast reached R² 0.32-0.44, far below the current-second estimate (0.90-0.96). This page records what we
tried, honestly, and the final forecast model. It has two parts: a first round of target designs, then a protocol-controlled
search for the best model (model selection by cross-validation inside the training split only, test splits scored once).

Reproduce:
* round 1: `python scripts/forecast_experiments.py --data-dir Dataset/Data` (raw numbers `results/forecast_experiments.csv`)
* round 2: library `scripts/forecast_search.py`; every candidate is in `results/forecast_search.csv` (CV and test side by side),
  with `forecast_search_cv.csv`, `forecast_search_tuning.csv`, `forecast_search_test.csv`,
  `forecast_search_test_bootstrap.csv`, `forecast_search_test_per_vehicle.csv`.
* the dataset is not in the repo: pass `--data-dir` to the public IMaTS-McGill data.

## Why it is hard
The value 5 s from now depends on what the driver does in those 5 s (brake, overtake, a light turns green). Nothing in the past
signals contains that. A share of the second-to-second movement is therefore not predictable by any model.
Even the naive rule "it stays as it is now" reaches R² 0.15-0.23 on a single future second, so the models already add real skill.

## Targets
* `y5`: the single second t+5 (Stage I's target, "point").
* `w5`: the **mean of seconds t+1..t+5** ("window"). More predictable, and the target of the final model ("average over the next 5 seconds").

R² values of different targets are not directly comparable: averaging removes noise, so `w5` is easier. Every candidate below is
scored on both targets, and the selection target is `w5`.

## Round 1: target design (LightGBM, same features, same splits)
Variants: direct (Stage I), delta from the current-second estimate, window mean, and two window combinations.
Result: no design rescues the single-second forecast on unseen trips; the gains appear on unseen vehicles and, above all, when the
**target is the 5-second mean**. Details: `results/forecast_experiments.csv`.

## Round 2: search protocol
* Model selection used 5-fold grouped CV inside the training split only (groups = vehicle for the unseen-vehicle protocol, trip for
  unseen-trip). Test splits (vehicle: 246,309 train / 40,291 test rows; trip: 217,439 / 69,161) were scored **once**, at the end.
* Candidates: long-context features, losses and target transforms, tuned LightGBM / XGBoost / CatBoost, ExtraTrees, a small MLP,
  averages and stacks, two labelled extra input modes.
* Uncertainty on the test gain: cluster bootstrap over trips (and over vehicles where a vehicle split is scored).

### What helped (CV, R² on `w5`, unseen vehicles / unseen trips)
| change | CO₂ | fuel |
|---|---|---|
| Stage I features, window target | 0.648 / 0.695 | 0.604 / 0.662 |
| + long-context features, GPS coordinates dropped | 0.665 / 0.703 | 0.613 / 0.664 |
| + tuned LightGBM (winner) | **0.668 / 0.713** | **0.615 / 0.670** |

Long-context features (62 columns, all causal) are rolling max/min over 15/30/60 s, long means and spreads over 90/120 s, speed and
RPM change over 5-30 s, shares of the last 30/60 s spent accelerating, braking, idling or slow, stops and hard events in the last
minute, and altitude change; for the fuel target six fuel-history extras are added. The causality test checks that the first 300 s
of a trip give identical features whether or not the rest of the trip exists. Dropping latitude/longitude cost nothing in CV and
removes a hazard: the data are Montreal-only, so coordinates would be out of range anywhere else.

### What did not help
* Huber and log1p losses were worse than squared error (e.g. CO₂ unseen vehicles 0.629 and 0.620 against 0.665).
* XGBoost (0.659 / 0.702 CO₂), CatBoost (0.650 / 0.710), ExtraTrees (0.653) and the MLP (0.626 CO₂, 0.541 fuel) did not beat tuned
  LightGBM. Averages and stacks of the best three stayed within 0.01 of their best member, usually below it (CO₂ vehicle: average 0.665,
  stack 0.657).
* Fold-to-fold SD of R² is 0.03-0.07, so differences of about 0.01 in CV are within noise.
* No sequence network (1D-CNN/GRU) was trained: PyTorch is not installed in the build environment. The sklearn MLP is the only
  neural model tried and it underperformed.

### Two labelled extra input modes (CV, not part of the headline)
* (a) CO₂ forecast when the log also holds a fuel rate: 0.670 / 0.715 against 0.668 / 0.713 sensor-only. Not worth the extra input.
* (b) Fuel forecast with a per-vehicle ratio correction learned from that vehicle's first trip: R² on later trips 0.628 to 0.637
  (better for 9 of 11 vehicles). Only 11 of the 20 training vehicles have two or more trips, so this is a lead, not a result.

## Final test (scored once; R² on `w5` / on `y5`)
Winner = tuned LightGBM, long-context features, no GPS, window target, fit on stride-2 rows.

| setting | naive "stays as now" | Stage I forecast (single second) | Stage I inputs, window target | **winner** |
|---|---|---|---|---|
| CO₂, unseen vehicles | 0.554 / 0.196 | 0.500 / 0.348 | 0.585 / 0.364 | **0.593 / 0.381** |
| CO₂, unseen trips | 0.498 / 0.154 | 0.638 / 0.444 | 0.654 / 0.407 | **0.654 / 0.407** |
| Fuel, unseen vehicles | 0.573 / 0.233 | 0.519 / 0.375 | 0.657 / 0.435 | **0.652 / 0.438** |
| Fuel, unseen trips | 0.378 / -0.004 | 0.550 / 0.342 | 0.614 / 0.320 | **0.634 / 0.331** |

Gain of the winner on `w5` with 95% bootstrap intervals:
| setting | over Stage I inputs with window target | over Stage I single-second forecast |
|---|---|---|
| CO₂, unseen vehicles | +0.008 (-0.016 to +0.027) | +0.093 (+0.054 to +0.125) |
| CO₂, unseen trips | 0.000 (-0.021 to +0.019) | +0.017 (-0.016 to +0.045) |
| Fuel, unseen vehicles | -0.005 (-0.026 to +0.017) | +0.133 (+0.104 to +0.155) |
| Fuel, unseen trips | +0.020 (+0.002 to +0.038) | +0.084 (+0.022 to +0.149) |

On the single second `y5` the winner is not a clear improvement over the Stage I point model: -0.037 on CO₂ unseen trips
(interval -0.063 to -0.007, i.e. the point-trained model is genuinely better there), +0.063 on fuel unseen vehicles
(+0.016 to +0.112 by trip bootstrap, but the vehicle-level interval includes 0), the rest not distinguishable from 0.

![CV versus test R² per candidate](../results/forecast_search_cv_vs_test.png)

## Honest conclusions
1. **The big gain is the target, not the model.** Forecasting the 5-second average instead of one second lifts R² against its own
   target to 0.59-0.65 and is the more useful quantity for a driver. Compared with Stage I's single-second forecast the winner gains
   +0.09 to +0.13 on unseen vehicles (clear) and +0.02 to +0.08 on unseen trips.
2. **Search and tuning added little.** CV suggested +0.01 to +0.02 over the plain window model; on the test splits it is +0.008,
   0.000, -0.005 and +0.020, significant only for fuel on unseen trips. Do not quote it as an improvement beyond that.
3. **The winner is still the better choice to ship**: no worse than the window baseline, small (3.6 MB per model), and it no longer
   needs GPS coordinates.
4. **Naive persistence is hard to beat on some vehicles.** On the five unseen test vehicles the winner beats the window baseline on 3
   of 5 for both CO₂ and fuel. For the plug-in hybrid (Chevrolet Volt) "it stays as now" beats the model (CO₂ 0.839 vs 0.567; fuel
   0.763 vs 0.672), because its engine switches between long on and off stretches. Lead: blend with persistence for hybrids when a
   measured rate exists.
5. **There is a ceiling.** With 25 vehicles the vehicle-wise scores are noisy, and driver actions are not in the sensors. Further gains
   would need new information (route, traffic, a learned per-vehicle correction), not a bigger model.

## The final forecast model
`python -m fuelco2.train --features long --target-kind window --split vehicle --model lgbm --params results/tuned_params_forecast.json --stride 2 --out-dir Models/forecast`

Final bundles: `Models/forecast/{Co2,Fuel}/lgbm_vehicle_h5_win.joblib` (long-context features, no GPS columns, tuned LightGBM; unseen-vehicle
test R² 0.595 CO₂ and 0.648 fuel against the window target; 206 and 216 input features). These overwrite the earlier, smaller window
bundles of the same name; the bundle records its own `features`, `target_kind` and `drop_geo`, so `Predictor` handles the change. A log
without latitude/longitude is accepted. SHAP works exactly (additivity error about 1e-15), every feature has a plain-language name,
and any application should label the output "average over the next 5 seconds".

## Limits
* 25 vehicles, Montreal, one dataset; conclusions about other cars or cities are untested.
* Test intervals use few clusters (10 test trips for unseen-vehicle splits, 14 for unseen-trip splits); read them as rough.
* A sequence network was not tried (see above).
