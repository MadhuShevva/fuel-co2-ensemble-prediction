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

**2026-12-28 (all 36 P3 repeat-1 jobs are fitted and stored; no benchmark score has been analysed. One fold of one task, CO₂ current second, fold 0, was printed once as a pipeline check; the best models there were within 0.005 R² of each other and nothing below was chosen from it).**

7. **Model sets for the contrasts (fixed now).**
   * *Single models:* Ridge, ElasticNet, kNN, SVR, Decision tree, MLP, linear regression (stack member), RF, ET, XGBoost, LightGBM, CatBoost, RF-full. The physics-only linear member is a design component and not counted as a single model.
   * *Non-ensemble models (H1d):* Ridge, ElasticNet, kNN, SVR, Decision tree, MLP, linear regression. *Homogeneous tree ensembles (H1d):* RF, ET, XGBoost, LightGBM, CatBoost, RF-full.
   * *Standard heterogeneous ensembles (H1c and comparator for H3):* Voting5, Voting-ext, Stack5, Stack5-positive, Stack-ext, Stack-ext-positive, and the literature stacks with Lasso, ElasticNet, linear, kNN, tree, RF and LightGBM meta-regressors (the Ridge meta-regressor is identical to Stack-ext and is not counted twice).
   * *New designs:* **N1** = `gated_stack`; **N2** = `stack_ext_phys_pos` (compared with the same stack without the physics member, `stack_ext_pos`, as a secondary contrast; the unconstrained variant is exploratory); **N3** = `persistence_gate` (window tasks only; the gate is a depth-3 classifier on regime features, fitted on training rows to pick the member with the smaller error between "stays as now" and the positive extension stack's out-of-fold prediction).
8. **How "best" is decided.** The statistic of a contrast is the mean over the four tasks of the pooled out-of-fold R² (for N3 the two window tasks). "Best" in each set is the model with the highest statistic **recomputed inside every bootstrap resample** (so choosing the best is part of the procedure and its optimism is inside the interval); the same contrast with the winners of the full sample held fixed is reported next to it. Per-task contrasts are exploratory.
9. **Decision rule with Holm.** The five primary contrasts are H1c, H1d, N1, N2, N3 against their comparators (Holm family of five, two-sided bootstrap p-values from 2,000 vehicle-cluster resamples). The registered outcomes (supported / equivalent / inconclusive) are read from the 95 % percentile interval; **supported additionally needs a Holm-adjusted p below 0.05**, which only makes a positive claim harder.
10. **P1 and P2 cost.** Amendment 3 called P1 cheap; it is not: each P1 repeat is one full fit set (about 3.5 minutes per task here). The sandbox run therefore uses **P1: 3 repeats, P2: 1 repeat** (5 folds), with P1 repeats 4 and 5 added if compute allows. P3 stays at 1 repeat; more repeats are added as compute allows.

**2026-12-28 (benchmark finished and scored; written before any explanation analysis was run).**

11. **Explanation analyses E1-E4: fixed design.** Task **CO₂ current second (`co2_h0`)** (the quantity the app explains and the one whose drivers have a physical reading; the 5-second forecast task is added only if compute allows and is then labelled as such). Explained rows: 400 rows drawn at random (seed 20261228) from the test vehicles of P3 fold 0 (`Kia_Rio_2013`, `Nissan_Micra_2019`, `Nissan_Rouge_2020`). Training pool: the other 22 vehicles.
    * **E1 (agreement).** One fit of each model on the whole pool: LightGBM, XGBoost, CatBoost, RF, ET (benchmark settings), Voting5 (mean of the five SHAP matrices, exact because SHAP is linear in the prediction) and Ridge (exact linear attributions). Spearman correlation of mean |SHAP| per feature and top-8 overlap, pairwise. MLP (KernelSHAP) and the stack are **not** explained (compute: the stack needs nested fits per resample); this is a cut and is listed in the paper.
    * **E2 (stability, H4).** 20 resamples, each a random 80 % of the 22 pool vehicles (without replacement; 18 vehicles). Per resample each model is refitted and its mean |SHAP| on the same 400 rows ranked. Stability of a model = mean pairwise top-8 overlap (|A∩B|/8) over the 190 pairs of resamples (feature level), also at the level of the cause groups of `explain.group_of`. H4 contrast: Voting5 minus the **most stable single model**, bootstrap over resamples (2,000). Registered outcome: *supported* if the 95 % interval excludes 0 and the difference is at least +0.05; *equivalent* if the interval lies inside ±0.05; else *inconclusive*. The difference to the mean of the single models is reported next to it.
    * **E3 (SHAP and LIME).** LightGBM on 100 of the 400 rows (first 100 after the seeded shuffle), LIME with 1,000 samples, 6 features, as in the app (`explain.lime_explain`): number of shared features and shared directions with SHAP's top 6, and the distribution of LIME's local R².
    * **E4 (physical reading).** Share of mean |SHAP| by cause group for LightGBM and Voting5, and the ten most important features with their plain-language meaning from `explain.describe_feature`; judged against the air-flow and engine physics, not against the scores.



## Amendment 12 (28 Dec 2026): S3 external check closed, no model fitted

Written before any VED model exists. A coverage audit of the Vehicle Energy Dataset (`docs/paper/ved-feasibility.md`) shows that only 13 of its vehicles report a fuel rate (12 plug-in hybrids and one conventional car), none of them with air-flow or load signals, and that fuel for the other vehicles is computed from air flow and fuel trims. The S3 design (fuel target, shared signals, VED vehicles held out) therefore cannot be run as written, and the computed-fuel alternative would make the target a function of an input. S3 is withdrawn. Nothing was fitted or scored on VED, so no rule was changed after seeing results.


## Amendment 13 (28 Dec 2026): more repeats of the unseen-vehicle split (S4)

Written and committed before any repeat 1-3 job exists. It answers limitation (ii) of the paper: the unseen-vehicle split was run with one assignment of vehicles to folds. Nothing here changes a model, a setting, a feature or a rule of the main benchmark, and the repeat 0 results stay as they are.

**What is run.** Protocol P3 only, all four tasks, repeats 1, 2 and 3 (new vehicle-to-fold assignments produced by the same `make_folds` code and the same seeds rule as repeat 0), 9 folds each, with the code at commit `f6ef55c`. Same models and settings as repeat 0. RF-full is **not** run on these repeats (one fit takes 178 s on two cores); it stays a repeat 0 model. Jobs run in the order repeat 1 (all tasks), repeat 2, repeat 3. Only repeats finished on all nine folds of all four tasks are used, and the paper says how many that was. At least one finished extra repeat is needed for any statement.

**Model set for the combined analysis.** RF-full is excluded from the single-model set in every part of this analysis, repeat 0 included, so that all repeats compare the same models. The repeat 0 numbers with RF-full stay in the main tables. Excluding it can only favour ensembles slightly, and this is stated wherever the result is reported.

**Quantities (all computed by `scripts/paper_repeats.py`, written before the runs):**
* **S4a, ranking stability.** For the 31 models scored on all four tasks (RF-full excluded, so 30), Kendall's tau between the mean-R2 ranking of repeat 0 and each other repeat. Labels fixed now: *stable* if every tau is at least 0.80, *moderate* if the lowest is 0.60 to 0.80, *unstable* below 0.60. These cut-offs are my choice and not derived from anything.
* **S4b, spread of the leaders.** Mean R2 over the four tasks, per repeat, for N2 (non-negative), the extension stack (non-negative), LightGBM, Random Forest (cheaper setting), Voting-5, Ridge and linear regression, with the range over repeats, and the number of models within 0.014 R2 of the leader in each repeat.
* **S4c, the five primary contrasts on all finished repeats** (C1, C2, N1, N2, N3 as in the main benchmark: best selected inside each vehicle-cluster bootstrap resample, 2,000 resamples, R2 averaged over tasks and repeats, Holm over the five, the same supported / equivalent / inconclusive rule), with RF-full excluded as above. The same five are also given for repeat 0 alone without RF-full, for a like-for-like comparison.

**How the result is read.** If C1 is inconclusive or equivalent on all repeats, the paper's statement "no ensemble advantage shown on unseen vehicles" stands. If C1 is supported, the headline changes and the paper says so. If S4a is unstable, the paper's ranking statements are weakened to what the lowest tau supports. Repeats re-assign the same 25 vehicles; they test sensitivity to the fold assignment and cannot test generalisation to other vehicles, and the intervals will not shrink much for that reason.
