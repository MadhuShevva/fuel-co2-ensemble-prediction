# Pre-registration: Stage I benchmark of model families and ensemble designs

**Written:** 2026-12-27, before any model of this benchmark is run. An entry is not edited after the run it describes; later changes go in the "Amendments" section with a date and a reason. Madhu decided on 27 Dec 2026 that the paper's main claim is both (a) a leakage-controlled benchmark and (b) new ensemble designs, and that published results are cited next to reproduced method families.

## What we have already seen (so this is not a blind test)

All Stage I numbers in `docs/RESULTS.md` and `docs/FORECAST.md`: on one standard split and three random splits, Extension Stacking beat the best single model by +0.000 R² on average (range -0.025 to +0.028); the 5-second-average target gave most of the forecast gain; stacks of the best three stayed within 0.01 of their best member. So we **expect H1c below to come out "equivalent" or "inconclusive", not "ensembles win"**. We register that expectation now. Nothing in this benchmark is designed to make ensembles win; the paper reports what happens.

## Questions and hypotheses

**H1a (leakage).** For every model, R² under random-row splits > unseen-trip splits > unseen-vehicle splits. The drop from random to unseen-vehicle is larger for high-capacity models (RF, ET, kNN, boosting) than for linear models.
**H1b (ranking).** The ranking of models under random splits differs from the ranking under unseen-vehicle splits (Kendall τ below 1; we report τ with a bootstrap interval, no threshold).
**H1c (ensembles).** On unseen vehicles, the best *heterogeneous* ensemble (Voting or Stacking over different model families) improves on the best single model. Three outcomes, fixed now: **supported** if the 95 % interval of the paired R² difference excludes 0 and the point estimate is at least +0.01; **equivalent** if the whole interval lies inside ±0.01; **inconclusive** otherwise.
**H1d (tree ensembles against non-ensembles).** Homogeneous tree ensembles (RF, ET, XGBoost, LightGBM, CatBoost) beat non-ensemble models (Ridge, ElasticNet, kNN, SVR, single tree, MLP) on unseen vehicles. Same three outcomes with the same margin.
**H2 (why ensembles help, mechanism).** The gain of an ensemble over its best member rises with the disagreement between members. Measured by the ambiguity decomposition (below) and the correlation of member errors.
**H3 (novel designs).** Each new design (below) beats the best standard heterogeneous ensemble on unseen vehicles. Claimed as an improvement only if the paired interval excludes 0 with a point estimate of at least +0.01; otherwise reported as a negative result.
**H4 (explanations).** SHAP explanations of ensembles are more stable than those of single models, where stability is the overlap of top features across training-vehicle resamples.

## Data and targets

Public IMaTS-McGill dataset (74 trips, 27 vehicles), cleaned by `src/fuelco2/data.py`, extended causal features (`features.py`, `extended=True`), no GPS coordinates. Four tasks: fuel or CO₂, each for the current second (T+0) and the 5-second window mean (the served target). The fuel forecast uses the fuel-history features as in Stage I. Row stride 6 (every 6th second) for all training and test rows, to keep neighbouring seconds from dominating; a stride sensitivity check is part of the plan (S1).

## Protocols

* **P1 random rows:** 80/20 random split of rows, 5 repeats. Labelled as leaky in the paper.
* **P2 unseen trips:** grouped 5-fold by trip, 3 repeats with different group shuffles.
* **P3 unseen vehicles (primary):** grouped 9-fold by vehicle (3 vehicles per fold), 3 repeats with different vehicle-to-fold assignments, so every vehicle is held out 3 times.

All predictions are out-of-fold; R² is computed on pooled out-of-fold predictions per repeat, then averaged over repeats. Per-vehicle R² and MAE are also reported. **Hyperparameters:** every model uses the fixed settings in `src/fuelco2/models.py` (`DEFAULT_PARAMS`) and the settings listed below, identical across protocols. `results/tuned_params.json` is **not** used in the primary benchmark because it was tuned on Stage I training vehicles that are test vehicles here. A secondary run tunes the top candidates inside each training fold only.

## Models

| Family | Models |
|---|---|
| Linear | Ridge (alpha chosen by inner grouped CV), ElasticNet |
| Instance and kernel | kNN (k = 15, standardised inputs), SVR (RBF) on a random 15,000-row subsample of the training fold |
| Single tree | Decision tree (unlimited depth) |
| Neural | MLP (sklearn, 128-64, early stopping). Sequence network (GRU over the last 30 s) only if PyTorch installs, on P2 and P3 with one repeat |
| Homogeneous tree ensembles | Random Forest, Extra Trees, XGBoost, LightGBM, CatBoost |
| Heterogeneous ensembles | Voting (5 tree ensembles); Voting (extension: 5 + decision tree + linear); Stacking (Ridge meta, group-aware inner folds); Stacking non-negative; Extension Stacking; Extension Stacking non-negative |
| Literature families | Stacking with several meta-regressors (Ridge, Lasso, ElasticNet, kNN, tree, RF, LightGBM, linear), after Moradi and Miranda-Moreno 2022; a broad single-regressor panel in the spirit of Gurcan 2024. These are reproductions of the method family on our data, not of their numbers |

## New ensemble designs (direction b)

* **N1 regime-gated stacking.** Meta-weights depend on the operating regime (speed band, absolute acceleration, idle indicator) through a depth-3 tree fitted on out-of-fold member errors.
* **N2 physics-anchored stacking.** One extra base member that is linear on the air-flow physics features only, so the ensemble contains a member that extrapolates by physics. Compared with the same stack without it.
* **N3 persistence-gated ensemble** (direction 2 of `preregistration.md`, window target only): per-second choice between "stays as now" and the ensemble, gate fitted on training vehicles only.

## Metrics, uncertainty and decisions

R² (primary), MAE, RMSE. Uncertainty: **cluster bootstrap over vehicles**, 2,000 resamples, paired when comparing two models. Primary contrasts (Holm correction across them): H1c, H1d, H3 on P3, all four tasks pooled and also each task alone (the latter labelled exploratory). Everything else is exploratory and labelled so in the paper. Mean rank over the four tasks is reported for every protocol.

## Analyses of why ensembles help (H2)

* **A1 ambiguity decomposition.** For squared error, ensemble error = mean member error - mean ambiguity (exact for weighted averages with weights that sum to 1; for stacks with an intercept or weights not summing to 1 we report the residual).
* **A2 error correlation** between members, and its relation to the stack's gain over its best member across tasks, vehicles and regimes.
* **A3 learning curve over the number of training vehicles** (4, 8, 12, 16, 20) for LightGBM, Random Forest, Ridge, Voting and Stacking on P3.
* **A4 regime and class breakdown:** idle, acceleration, cruise, deceleration; vehicle class; wins per vehicle.
* **A5 bias-variance by vehicle bootstrap** (20 resamples of the training vehicles) for Ridge, Random Forest, LightGBM, Voting and Stacking on one task. Exploratory.

## Explanation analyses (after the benchmark)

* **E1 across-model agreement:** Spearman correlation of grouped global mean absolute SHAP between LightGBM, XGBoost, Random Forest, the stack and (via KernelSHAP with 100 background rows) the MLP.
* **E2 stability (H4):** top-8 feature overlap of per-trip SHAP across 20 resamples of the training vehicles, for single models against Voting and the stack; paired bootstrap over trips.
* **E3 SHAP and LIME agreement and LIME local-fit quality** per moment.
* **E4 physical sanity check:** whether the top-ranked groups are the physical drivers (air flow, engine speed, speed, acceleration), written as a table with its sources.

## Sensitivity checks

* **S1 stride:** P1 against P3 for LightGBM at strides 1, 3 and 6, to show how leakage grows with sampling density.
* **S2 tuned versus fixed settings** for the top three models inside training folds only.
* **S3 external check:** VED (see `evidence.md`), fuel target only, trained on Stage I data and scored on VED vehicles, and the reverse, using only the signals both datasets share. Its own dated entry is written before any VED model is fitted.

## Compute rule and what is cut first

The sandbox has 2 CPU cores and no GPU. If the full grid does not fit, parts are cut **in this order, decided now and not after seeing results**: (1) the sequence network, (2) SVR, (3) repeats from 3 to 1 in P2 and P3, (4) A5, (5) the Gurcan-style panel beyond 12 regressors. Anything cut is listed in the paper.

## Reporting rules

Every table in the paper is produced by a script from a committed result file. All outcomes, including "equivalent" and "inconclusive", are reported. Numbers from other papers are shown in a separate table with their data, split and target, and are never mixed into our tables.

## Amendments

**2026-12-27 (before any benchmark run; made after timing one model fit on the sandbox, no scores seen).**

1. **Data size.** After the Stage I cleaning the usable frame has **25 vehicles and 71 trips** (not 27 and 74); 47,826 rows at stride 6 for the CO₂ current-second task. P3 is grouped 9-fold by vehicle with 2 or 3 vehicles per fold. Every statement above that says 27 vehicles means 25.
2. **Random Forest and Extra Trees settings (compute only).** One Random Forest fit with the Stage I settings (`max_features=0.4`) took 178 s on 2 cores, which makes the nested design (about 4 fits per outer fold) impossible here. Benchmark members use RF and ET with 100 trees, depth 14 (RF) or 16 (ET), minimum leaf 5 and `max_features=0.15`. Not tuned. To avoid handicapping the single-model side of H1c, **RF-full** (Stage I settings, not a stack member) is run on P3, repeat 1, and belongs to the set of single models from which the "best single model" is taken.
3. **Repeats.** The sandbox run starts with 1 repeat of P2 and P3 and 5 repeats of P1 (cheap); more repeats are added as compute allows and each added repeat is listed. This is cut 3 in the order above, after the sequence network, which is dropped because PyTorch is not installed.
4. **Stored predictions.** Each (task, protocol, repeat, fold) job stores the test-row predictions of every base model and the inner out-of-fold predictions of the stack members, so every ensemble variant and every analysis can be computed afterwards without refitting. Ensemble variants are derived from these stored predictions by code that is committed before the first full run.
5. **Inner folds for the stacks** use the same unit as the protocol: random rows (P1), trips (P2), vehicles (P3), 3 inner folds, so a stack is never trained on out-of-fold predictions that leaked across the unit the protocol holds out.
6. **No GPS coordinates** are used as features (`drop_geo`), as in the served models, so that the models are not tied to Montreal. Protocol and models are otherwise as registered.

