# Do ensembles win on unseen vehicles? A leakage-controlled benchmark for vehicle fuel and CO2 prediction

Shevva Madhusudhan Reddy, Kallu Abhinav Reddy, Modhumpelly Jayavardhan · Guide: Dr. N. Satyanarayana · CVR College of Engineering, Hyderabad · Dec 28, 2026 · Draft

## Abstract

On unseen vehicles, ensembles of tree models do not clearly beat the best single model, even though they do so under a random row split. We benchmark 33 models, from linear regression and a single decision tree to stacking with eight meta-regressors, on second-by-second on-board-diagnostics (OBD) data from 25 vehicles and 71 trips. Each model is scored under three protocols: random rows, unseen trips and unseen vehicles. We predict fuel and CO2 rates for the current second and for the mean of the next five seconds. Every model scores lower as the split becomes stricter, but by very different amounts: 0.02 to 0.03 R2 for linear models and 0.06 to 0.08 for tree ensembles, so the model ranking changes (Kendall tau 0.54 between random-row and unseen-vehicle rankings). On unseen vehicles the best heterogeneous ensemble reaches a mean R2 of 0.786 against 0.781 for a Random Forest; the difference is smaller than its vehicle-cluster bootstrap interval (-0.014 to +0.011). A ridge regression on physics-motivated features reaches 0.777. The five tree models make almost the same errors (mean pairwise error correlation 0.97 on the five-second tasks and 0.79 to 0.93 on the current-second tasks), which explains why combining them adds little. Three new ensemble designs, a regime-gated stack, a physics-anchored stack and a persistence-gated switch, give no gain, and the switch is clearly worse. SHAP rankings are steadier for averaging ensembles (top-8 overlap 0.92) than for gradient boosting (0.77 to 0.85); LIME agrees with SHAP on direction but fits poorly. The hypotheses, models, splits and decision rules were fixed in writing before the runs. The honest reading is a leakage-controlled benchmark with a negative result for the ensemble advantage, from one dataset of 25 vehicles.

**Keywords:** ensemble learning, stacking, data leakage, grouped cross-validation, vehicle emissions, fuel consumption, SHAP, LIME

## 1 Introduction

A car’s on-board computer reports engine speed, air flow, manifold pressure and temperatures every second, while fuel and CO2 flow normally need a portable emissions analyser. Models that estimate these flows from the signals a car already reports could support eco-driving feedback and emission inventories without extra hardware.

Published models of this kind are usually ranked by one number measured on one split, and the splits differ. A table of 7,385 vehicle-model specifications split 80/20 at random is a different problem from second-by-second driving data split by vehicle, so reported R2 values such as 0.998 and 0.88 cannot be compared. Within driving data, neighbouring seconds are almost identical, so a random row split places near-copies of every test row in the training set. This is a known source of inflated scores in machine-learning studies (Kapoor and Narayanan, 2023) and the reason that data with grouped structure should be cross-validated by group (Roberts et al., 2017). Models that memorise are rewarded by such a split, and flexible tree ensembles memorise more than linear models do.

We ask a direct question: **do ensembles win once the evaluation does not leak?** We answer it on the public IMaTS-McGill on-road dataset with a benchmark that fixes its hypotheses before any run. The contributions are:

1. A leakage-controlled benchmark of 33 models, including heterogeneous stacks with eight meta-regressors, on four tasks (fuel and CO2, for the current second and for the mean of the next five seconds) under three protocols: random rows, unseen trips and unseen vehicles.
2. A measurement of how much a random split inflates each model, and of how much it changes the model ranking.
3. Paired, vehicle-cluster bootstrap contrasts between ensembles, single models and non-ensemble models, with decision rules written in advance. The result is negative where the data say so.
4. Three new ensemble designs (regime-gated stacking, physics-anchored stacking and a persistence gate), tested against the best standard stack.
5. An analysis of why ensembles add little (error correlation and the ambiguity decomposition), and a test of whether SHAP explanations of ensembles are steadier than those of single models, with LIME as a cross-check.

Section 2 reviews related work, Section 3 describes the data and tasks, Section 4 the method, Sections 5 and 6 the results, Section 7 the limits, and Section 8 concludes.

## 2 Related work

**Fuel and CO2 models from driving data.** Moradi and Miranda-Moreno (2022) model 35 cars with second-by-second OBD and portable-emissions data. They combine ensemble and time-series learning, and report that category-level models serve vehicle categories about 6 % better than vehicle-specific ones. Their category models are validated by leaving one vehicle out. They stack several regressors with different meta-learners, which is the method family we reproduce on our data. We reproduce the family, not their numbers, because their feature set, vehicle subset and recurrent-network stage differ from ours.

**Generic regressor comparisons.** Gurcan (2024) compares ensemble, classical and deep-learning regressors for CO2 and reports R2 up to 0.998 for XGBoost. The data are a table of vehicle-model specifications from a fuel-consumption rating, not driving data, and the study states an 80/20 split with no grouping. Such a result answers a different question from ours: it describes how well specifications predict a rating, not how well a model transfers to a vehicle it has never seen. We therefore list published numbers next to their own data and split (Section 5.6) and never compare them with ours numerically.

**Leakage and grouped validation.** Kapoor and Narayanan (2023) survey leakage in machine-learning-based science and show that it can inflate reported performance. Roberts et al. (2017) show for data with temporal, spatial or hierarchical structure that random cross-validation underestimates error and that blocking by the structure is needed. Our contribution here is applied: we measure the inflation for fuel and CO2 prediction from OBD data for 30 models at once, and show that it depends on model capacity.

**Ensembles.** Stacked generalisation (Wolpert, 1992) fits a meta-model on out-of-fold predictions of base models. Random forests (Breiman, 2001), extremely randomised trees (Geurts et al., 2006) and gradient-boosted trees (XGBoost, Chen and Guestrin, 2016; LightGBM, Ke et al., 2017; CatBoost, Prokhorenkova et al., 2018) are the base models of most tabular ensembles. The ambiguity decomposition (Krogh and Vedelsby, 1995) shows why combining models helps: for a weighted average, the ensemble’s squared error equals the members’ average error minus the spread of the members around the ensemble. Gains need members that disagree; we test whether they do here.

**Explanations.** SHAP (Lundberg and Lee, 2017) and LIME (Ribeiro et al., 2016) are the standard post-hoc explanation methods. For fuel consumption, Barbado and Corcho (2022) combine interpretable models with explanation methods to explain consumption anomalies; we have read only the record of this paper, not its text. We are not aware of a study that compares the stability of explanations of ensembles with those of their members across resamples of training vehicles, which we test in Section 6.2. Our searches were not exhaustive.

## 3 Data and tasks

**Data.** We use the public IMaTS-McGill on-road dataset (Alakus et al., 2024): 1 Hz OBD and portable-emissions measurements from 34 on-road experiments with 27 vehicles in three classes (Class I conventional, Class I hybrid, Class II). Several experiments of the same car share one vehicle identifier, so a vehicle split keeps all of a car’s experiments together.

**Cleaning and trips.** Timestamps are parsed and duplicates removed. Impossible values are masked as missing, short gaps are filled, and rows are kept only if vehicle speed, engine speed, fuel rate and CO2 concentration are present. A gap of more than 60 s starts a new trip, and trips shorter than 30 s are dropped. The usable frame has **25 vehicles and 71 trips**. Every model is trained and tested on every sixth second of each trip (47,826 rows for the current-second CO2 task), to keep 33 models and three protocols computable; Section 7 notes this choice.

**Features.** All features use only the current and earlier seconds of the same trip: vehicle speed and acceleration, lags, rolling means and standard deviations, engine and air-flow signals including a fuel flow estimated from air intake, power and load proxies, time since the last stop and vehicle-class indicators. There are 144 features for three of the tasks and 148 for the fuel five-second task, which adds recent fuel-rate history. GPS coordinates are excluded. The CO2 models never receive a fuel signal. Unit tests verify that changing future rows never changes an earlier feature.

**Tasks.** Two targets, fuel rate and CO2 rate, each at two horizons:

| Task | Predicts | Note |
| --- | --- | --- |
| T+0 | the rate in the current second | estimation from the signals reported now and earlier |
| W5 | the mean rate over the next five seconds | forecast; the fuel version also uses recent fuel-rate history |

We forecast the five-second mean rather than the single second five seconds ahead because the single second depends on driver decisions that no past signal contains. In earlier work on this dataset a single-second forecast reached R2 of only 0.35 to 0.44. For W5 we also report a “stays as now” baseline (the current rate repeated).

The fuel rate in this dataset is calculated from vehicle sensors, not weighed, so fuel results describe how well a model reproduces that calculation.

## 4 Methods: protocols, models, ensemble designs, statistics

**Pre-registration.** Hypotheses, protocols, model list, contrasts and decision rules were written down and committed before the benchmark ran. Eleven dated amendments record every change made afterwards (for example, cheaper forest settings inside stacks). Each amendment was written before the run it governs, and no gate was loosened after results were seen.

### 4.1 Evaluation protocols

All scores are out-of-fold. R2 is pooled over the out-of-fold predictions of one repeat and then averaged over repeats.

| Protocol | Held-out unit | Folds and repeats | Role |
| --- | --- | --- | --- |
| P1 random rows | single seconds | 80/20 split, 3 repeats | leaky; shows what a random split does |
| P2 unseen trips | whole trips | 5 folds, 1 repeat | intermediate |
| P3 unseen vehicles | whole vehicles | 9 folds of 2 or 3 vehicles, 1 repeat | primary |

All stacked models use inner folds of the same unit as the protocol: rows for P1, trips for P2, vehicles for P3. Thus a stack is never trained on predictions that leaked across the unit that the protocol holds out.

### 4.2 Models

Thirty-three models are scored in four groups. Every hyperparameter is fixed in the pre-registration and is the same across protocols; none is tuned on the benchmark data.

| Group | Models |
| --- | --- |
| Linear and simple | Linear regression, Ridge (penalty chosen by inner grouped cross-validation), ElasticNet, decision tree (unlimited depth), k-nearest neighbours (k = 15, standardised inputs), SVR (RBF kernel, 15,000-row subsample) |
| Neural | MLP (128-64 units, early stopping) |
| Tree ensembles | Random Forest, Extra Trees, XGBoost, LightGBM, CatBoost; Random Forest with the Stage I settings (RF-full) |
| Heterogeneous ensembles | Voting over five tree ensembles; voting that adds a decision tree and a linear model; stacking with a Ridge meta-model; non-negative stacking; the same two stacks with the extra members; literature-style stacks with Lasso, ElasticNet, linear, kNN, tree, Random Forest and LightGBM meta-regressors |

Inside stacks, Random Forest and Extra Trees use cheaper settings (100 trees, depth 14 or 16, minimum leaf 5, 15 % of features per split) than the Stage I forest, because a nested fit of the Stage I forest took 178 s on two cores. To avoid handicapping the single-model side, RF-full is also run on P3 and belongs to the set from which the best single model is chosen.

### 4.3 Three new ensemble designs

- **N1, regime-gated stacking.** The stack’s weights depend on the operating regime (speed band, absolute acceleration, idle) through a depth-3 tree fitted on out-of-fold member errors.
- **N2, physics-anchored stacking.** One extra member is linear in the air-flow and load features only, so the ensemble holds a member that extrapolates by physics. It is compared with the same stack without that member.
- **N3, persistence gate** (five-second tasks only). For each second, a depth-3 classifier trained on training vehicles chooses between “stays as now” and the ensemble.

All three are derived from stored predictions of the base models, without refitting, by code committed before the full run.

### 4.4 Statistics and decision rules

We resample vehicles, not rows, because rows of one vehicle are not independent. For a contrast of two models we use the paired cluster bootstrap with 2,000 resamples, and the statistic is the mean over the four tasks of the pooled R2. The “best” model of a set is re-selected inside every resample, so that choosing the winner on the same data does not bias the contrast.

Five primary contrasts form one Holm family (Holm, 1979), with two-sided bootstrap p-values:

| Contrast | Question |
| --- | --- |
| H1c | best heterogeneous ensemble versus best single model |
| H1d | tree ensembles versus non-ensemble models |
| N1, N2 | each design versus its comparator stack |
| N3 | persistence gate versus the best standard stack |

The outcome of each contrast follows a rule written in advance. It is **supported** if the 95 % interval excludes zero and the Holm p-value is below 0.05. It is **equivalent** if the interval lies inside plus or minus 0.01 R2. Otherwise it is **inconclusive**. Rank agreement between protocols is Kendall’s tau with a vehicle-cluster bootstrap interval. All other analyses are exploratory and are labelled so.

### 4.5 Why-analyses and explanations

For the why-analysis we compute the pairwise correlation of member errors, the ambiguity decomposition of a weighted average (Krogh and Vedelsby, 1995), and the share of squared error that is a constant offset per vehicle. For explanations we refit each model on 20 random 80 % subsets of the training vehicles. We rank features by mean absolute SHAP value on the same 400 rows and define the stability of a model as the mean pairwise overlap of the top-8 features. LIME is run on the same rows as a cross-check. Both are applied to the current-second CO2 task, which is a limit (Section 7).

## 5 Results

On unseen vehicles, no ensemble can be told apart from the best single model, while a random split makes tree models look much better than they are.

### 5.1 Unseen vehicles (primary protocol)

The table lists a selection of the 33 models, with R2 pooled over out-of-fold predictions. The full table is in the repository (`docs/paper/tables.md`, T1).

| Model | CO2 T+0 | Fuel T+0 | CO2 W5 | Fuel W5 | Mean R2 |
| --- | --- | --- | --- | --- | --- |
| N2 physics-anchored stack (non-negative) | 0.906 | 0.939 | 0.670 | 0.639 | 0.789 |
| Extension stack (non-negative) | 0.905 | 0.938 | 0.667 | 0.635 | 0.786 |
| Stack, Ridge meta-regressor | 0.895 | 0.937 | 0.663 | 0.635 | 0.783 |
| Random Forest (Stage I settings) | 0.915 | 0.938 | 0.654 | 0.616 | 0.781 |
| N1 regime-gated stack | 0.909 | 0.925 | 0.659 | 0.627 | 0.780 |
| Voting (5 + tree + linear) | 0.917 | 0.931 | 0.655 | 0.617 | 0.780 |
| Voting (5 tree ensembles) | 0.909 | 0.929 | 0.657 | 0.618 | 0.778 |
| LightGBM | 0.901 | 0.933 | 0.657 | 0.620 | 0.778 |
| Ridge | 0.893 | 0.936 | 0.645 | 0.635 | 0.777 |
| Linear regression | 0.889 | 0.935 | 0.642 | 0.633 | 0.775 |
| XGBoost | 0.904 | 0.875 | 0.648 | 0.609 | 0.759 |
| MLP | 0.905 | 0.929 | 0.602 | 0.565 | 0.750 |
| Physics-only linear | 0.840 | 0.936 | 0.583 | 0.591 | 0.738 |
| kNN | 0.796 | 0.794 | 0.553 | 0.505 | 0.662 |
| SVR (15,000-row subsample) | 0.786 | 0.775 | 0.548 | 0.500 | 0.652 |
| Decision tree | 0.846 | 0.640 | 0.281 | 0.163 | 0.483 |
| Stays as now (baseline) |  |  | 0.549 | 0.458 |  |
| N3 persistence gate |  |  | 0.624 | 0.511 |  |

Nineteen of the 33 models lie within 0.014 R2 of each other, from 0.789 down to 0.775, and they mix stacks, forests, boosting and linear models. Ridge on engineered features (0.777) sits inside that group. A decision tree, kNN and SVR are clearly worse.

All models do well on the current second (R2 0.89 to 0.94 for the best) and far worse on the five-second forecast (0.60 to 0.67). On the forecast tasks the good models beat “stays as now” (0.549 for CO2, 0.458 for fuel) by 0.1 or more. Only the decision tree, and SVR on CO2 (0.548), fall below it. The forecast has real value, though its ceiling is low.

### 5.2 What a random split does

*Chart: Splitting by vehicle costs linear models 0.02 R2 and tree ensembles 0.06 to 0.08 (results/paper/per\_vehicle.csv and docs/paper/tables.md, table T2 · 30 models scored on all three protocols)*

Linear models · All other models

Every one of the 30 models that were scored on all three protocols falls from random rows to unseen trips and again to unseen vehicles. The best stack goes from 0.844 to 0.821 to 0.789. Linear models lose 0.019 to 0.026 R2; tree ensembles and stacks lose 0.055 to 0.083; kNN, SVR and the decision tree lose 0.11 to 0.19.

The ranking changes with the split. Under random rows Ridge (0.802) trails every tree ensemble by at least 0.026. On unseen vehicles it scores 0.777, ahead of Random Forest (cheaper setting, 0.775), CatBoost, Extra Trees and XGBoost, and level with LightGBM (0.778).

Kendall’s tau between rankings is 0.539 for random rows against unseen vehicles (95 % interval 0.253 to 0.691), 0.760 for random rows against unseen trips (0.599 to 0.834) and 0.696 for trips against vehicles (0.378 to 0.793). The two stricter splits agree more with each other than with the random split, but none of the three is a copy of another.

### 5.3 Pre-registered contrasts

The table gives the five primary contrasts on unseen vehicles. The difference is the statistic of the first model minus that of the second, each “best” re-selected inside every bootstrap resample, so it need not sit at the middle of its interval.

| Contrast | Difference in R2 | 95 % interval | Holm p | Outcome |
| --- | --- | --- | --- | --- |
| H1c: best heterogeneous ensemble minus best single model | +0.0056 | -0.0136 to +0.0106 | 1.00 | inconclusive |
| H1d: best tree ensemble minus best non-ensemble (Random Forest, Ridge) | +0.0035 | -0.0259 to +0.0343 | 1.00 | inconclusive |
| N1 regime-gated stack minus best standard stack | -0.0063 | -0.0206 to -0.0006 | 0.13 | inconclusive |
| N2 physics-anchored stack minus best standard stack | +0.0023 | -0.0160 to +0.0083 | 1.00 | inconclusive |
| N3 persistence gate minus best standard stack (five-second tasks) | -0.0833 | -0.1337 to -0.0487 | 0.005 | inconclusive; clearly worse |

The answer to H1c is that the data cannot show an advantage of ensembles over the best single model on unseen vehicles. They cannot show a loss either, since the interval spans about 0.024 R2. The same holds for H1d: the best tree ensemble and Ridge are not separable.

On the descriptive protocols the picture differs. On unseen trips the best stack beats LightGBM by 0.0044 (interval 0.0010 to 0.0090), which the rule labels equivalent, and on random rows by 0.0016, also equivalent. Tree ensembles beat the best non-ensemble model on both, by 0.0213 on trips and 0.0181 on rows. That comparator is the MLP there; on unseen vehicles it is Ridge, which is why the same hypothesis flips from supported to inconclusive.

### 5.4 The three new designs

None of the new ensemble designs gives a clear gain. The regime-gated stack (N1) is 0.0063 below the best standard stack on unseen vehicles; its interval excludes zero but the Holm-corrected p-value is 0.13. On unseen trips and random rows it is equivalent.

The physics-anchored stack (N2) has the highest mean R2 of all (0.789), 0.0023 above the stack without the physics member. The interval, -0.016 to +0.008, includes zero, so we do not claim a gain.

The persistence gate (N3) is the one clear result: it lowers the forecast R2 by 0.083 on unseen vehicles and by about 0.09 on trips and rows. It still beats “stays as now” (0.624 against 0.549 for CO2; 0.511 against 0.458 for fuel) but loses to simply using the stack.

### 5.5 Published results are kept separate

Published R2 values answer questions about different data, splits and targets. We show them for context and do not compare them with ours.

| Study | Data | Split | Target | Reported R2 |
| --- | --- | --- | --- | --- |
| Gurcan (2024) | fuel-rating table, 7,385 rows | random 80/20 | CO2 emissions per vehicle model | up to 0.998 (XGBoost), as reported |
| Moradi and Miranda-Moreno (2022) | 35 cars, 1 Hz on-road data | leave one vehicle out within a category | instantaneous fuel and CO2 | 0.95 (fuel), 0.88 (CO2), stacked model, as reported |
| This paper | 25 vehicles, 1 Hz on-road data | unseen vehicles (9 folds) | fuel and CO2, current second and next-5-s mean | 0.789 mean; 0.906 CO2 and 0.939 fuel for the current second |

Target definitions, feature sets, vehicles and what counts as unseen differ in every row, so the columns cannot be ranked against each other.

## 6 Why ensembles add little, and explanation stability

The tree models in this study err in nearly the same way, so averaging or stacking them has little to cancel. All numbers in this section are on unseen vehicles and are exploratory.

### 6.1 Members make the same errors

Combining models helps when their errors differ (Krogh and Vedelsby, 1995). The table gives the correlation between the errors of the tree models, and between trees and the linear or neural models.

| Task | Tree models, mean pair | Tree models, weakest pair | Trees against Ridge | Trees against MLP |
| --- | --- | --- | --- | --- |
| CO2 T+0 | 0.928 | 0.882 | 0.572 | 0.531 |
| Fuel T+0 | 0.791 | 0.531 | 0.638 | 0.568 |
| CO2 W5 | 0.970 | 0.957 | 0.905 | 0.866 |
| Fuel W5 | 0.974 | 0.962 | 0.922 | 0.857 |

On the five-second forecast tasks the trees’ errors correlate 0.86 to 0.92 even with those of Ridge and the MLP. Whatever makes these targets hard, such as driver actions that no sensor records, hits every model alike. On the current-second tasks diversity is larger, and that is where the extension voting model gains: on CO2 T+0 it lowers mean squared error by 6.9 % against its best member (ambiguity share 0.22).

That is the only task with a gain of this kind. On the other tasks the extension voting model is 0.03 % to 7 % worse than its best member in mean squared error. The five-tree vote never beats its best member on any task. The relation between ensemble gain and ambiguity across tasks varies from a Spearman correlation of -0.12 to +0.49, so we do not support the hypothesis that more ambiguity predicts more gain (H2, exploratory).

### 6.2 Most error is not a constant offset per vehicle

A constant offset per vehicle accounts for 4 % to 14 % of each model’s squared error. The remaining 86 % to 96 % varies within a vehicle, so calibrating each new vehicle with a single correction would help only a little.

When the extension stack is compared with other models vehicle by vehicle, it beats Ridge on 22, 23, 23 and 17 of 25 vehicles on the four tasks. It beats LightGBM on only 8 to 10 vehicles, and the Stage I forest on 5 to 15. A small mean gain over some models therefore comes with no consistent win against the strongest ones.

### 6.3 Are ensemble explanations steadier?

We test whether SHAP rankings of an averaging ensemble are steadier than those of its members when training vehicles change (H4). The table gives the mean pairwise overlap of the top eight features over 20 resamples.

| Model | Top-8 overlap | Top-3 cause groups stay the same |
| --- | --- | --- |
| Random Forest | 0.920 | 1.00 |
| Voting (5 trees) | 0.916 | 1.00 |
| Extra Trees | 0.856 | 1.00 |
| LightGBM | 0.853 | 0.85 |
| XGBoost | 0.818 | 0.87 |
| CatBoost | 0.774 | 1.00 |

The vote is 0.072 steadier than the average single model (interval 0.047 to 0.102), but only 0.004 below the most stable single model, the Random Forest (interval -0.032 to 0.026). The registered contrast against the most stable single model is equivalent, so H4 is not supported in its registered form; the gain over the average member is exploratory. The result is on one task, current-second CO2.

LIME agrees with SHAP in direction but not in fit. On 100 rows for LightGBM, its local linear fit has a median R2 of 0.16, and only 32 % of rows reach 0.3. Of the top six features, 3.56 are shared on average, and every shared feature has the same sign. We therefore treat LIME as a direction check, not as an explanation of the model.

Across models the story is consistent. Engine load and air flow carry 60 % to 70 % of the importance (Voting 0.658, LightGBM 0.700, Ridge 0.602). The estimated fuel flow from air intake is the top feature (0.27 for Voting, 0.42 for LightGBM), and mass air flow is second. Vehicle-type indicators take about 13 % in the tree models, which shows that they use class to adjust their level.

## 7 Discussion and limitations

The benchmark supports a narrower claim than the one many ensemble papers make: with a leak-free split, a good stack, a good forest and a ridge regression on physics-motivated features perform within noise of each other.

**What the results mean.** A random split favours flexible models, because near-identical neighbouring seconds let them memorise. This inflates trees by two to four times as much as it inflates linear models (Figure in Section 5.2), so a study that ranks models on a random split can pick the wrong winner. Once whole vehicles are held out, most of the signal is physics shared across cars (air flow and engine load carry 60 % to 70 % of importance), which a linear model on good features also captures.

**Why the new designs did not help.** The gates and the physics member address problems that, on this data, are small: member errors are almost the same, and a constant offset per vehicle is only 4 % to 14 % of the error. The persistence gate was clearly harmful because the gate itself must be learned from the same noisy signals.

**What this does not show.** It does not show that ensembles are useless. The intervals are wide: the best-ensemble contrast spans about 0.024 R2, so a gain of 0.01 cannot be excluded.

### Limitations

- **Small sample of vehicles.** There are 25 vehicles from one region, in conventional and hybrid classes. The bootstrap resamples these 25, so conclusions about other cars, cities or climates are untested.
- **One repeat of the strict splits.** Unseen trips and unseen vehicles were run once (P1 three times). Another assignment of vehicles to folds could move individual ranks, though the contrasts already use vehicle-cluster resampling.
- **Cheaper settings in stacks.** Random Forest and Extra Trees inside the stacks use cheaper settings than Stage I, and no model is tuned. A tuned single model, or a tuned stack, might do better. RF-full was added so that the single-model side is not handicapped.
- **Selection on the same data.** The best model is chosen on the data that are scored. We re-select it inside every bootstrap resample, which handles this for the contrasts but not for the single-model table.
- **Explanations on one task.** SHAP stability and LIME were run on current-second CO2 only. LIME’s local fit is poor (median R2 0.16).
- **Fuel is calculated, not measured.** The fuel rate is derived from vehicle sensors, so fuel R2 measures agreement with that calculation, not with fuel burned.
- **Subsampling.** Every sixth second is used. Neighbouring seconds are highly correlated, so this removes little information, but we did not test other strides.
- **Published numbers are not comparable.** We reproduced method families, not published values, and show published results only for context.

A second-dataset check, the effect of tuning, and learning curves over the number of training vehicles have not been run and are not reported here.

## 8 Conclusion

On 25 vehicles, ensembles did not clearly beat the best single model once whole vehicles were held out. The best stack reached a mean R2 of 0.786 against 0.781 for a Random Forest, with a bootstrap interval of -0.014 to +0.011.

Three claims are supported. A random split inflates scores, and inflates tree-based models more than linear ones, which changes the ranking. Tree-model errors are almost identical, which explains the small ensemble gain. SHAP rankings of a voting ensemble are about as stable as those of its most stable member.

Two claims cannot be made. The data do not show that ensembles work best, and they do not show that they do not. The three new designs gave no gain, and the persistence gate was clearly worse.

The next steps are a second dataset with more vehicles (not yet run), explanations for the forecast tasks, and more repeats of the strict splits. Code, pre-registration and result tables are in the project repository.

## References

Bibliographic details were checked against Crossref records, proceedings pages or publisher pages. Barbado and Corcho (2022) was checked as a record only and its text was not read. Alakus et al. (2024) is cited as given in the dataset’s own README and was not independently checked.

- Alakus, Miranda-Moreno, Labbe, Perez Villasenor and Sun (2024). IMaTS-McGill on-road fuel and emissions dataset. SSRN 4832223.
- Barbado, A. and Corcho, O. (2022). Interpretable machine learning models for predicting and explaining vehicle fuel consumption anomalies. *Engineering Applications of Artificial Intelligence* 115. [doi:10.1016/j.engappai.2022.105222](https://doi.org/10.1016/j.engappai.2022.105222) (record only, not read in full)
- Breiman, L. (2001). Random forests. *Machine Learning*. [doi:10.1023/A:1010933404324](https://doi.org/10.1023/A:1010933404324)
- Chen, T. and Guestrin, C. (2016). XGBoost: a scalable tree boosting system. *Proceedings of KDD 2016*. [doi:10.1145/2939672.2939785](https://doi.org/10.1145/2939672.2939785)
- Geurts, P., Ernst, D. and Wehenkel, L. (2006). Extremely randomized trees. *Machine Learning*. [doi:10.1007/s10994-006-6226-1](https://doi.org/10.1007/s10994-006-6226-1)
- Gurcan (2024). Forecasting CO2 emissions of fuel vehicles for an ecological world using ensemble learning, machine learning, and deep learning models. *PeerJ Computer Science* 10:e2234. [doi:10.7717/peerj-cs.2234](https://doi.org/10.7717/peerj-cs.2234)
- Holm, S. (1979). A simple sequentially rejective multiple test procedure. *Scandinavian Journal of Statistics* 6(2):65–70. [JSTOR 4615733](https://www.jstor.org/stable/4615733)
- Kapoor, S. and Narayanan, A. (2023). Leakage and the reproducibility crisis in machine-learning-based science. *Patterns* 4(9). [doi:10.1016/j.patter.2023.100804](https://doi.org/10.1016/j.patter.2023.100804)
- Ke, G., Meng, Q., Finley, T., Wang, T., Chen, W., Ma, W., Ye, Q. and Liu, T.-Y. (2017). LightGBM: a highly efficient gradient boosting decision tree. *Advances in Neural Information Processing Systems 30*, 3146–3154. [proceedings page](https://papers.nips.cc/paper/6907-lightgbm-a-highly-efficient-gradient-boosting-decision-tree)
- Krogh, A. and Vedelsby, J. (1995). Neural network ensembles, cross validation, and active learning. *Advances in Neural Information Processing Systems 7*, 231–238. [proceedings page](https://proceedings.neurips.cc/paper/1994/hash/b8c37e33defde51cf91e1e03e51657da-Abstract.html)
- Lundberg, S. and Lee, S.-I. (2017). A unified approach to interpreting model predictions. *Advances in Neural Information Processing Systems 30*. [arXiv:1705.07874](https://arxiv.org/abs/1705.07874)
- Moradi, E. and Miranda-Moreno, L. (2022). A mixed ensemble learning and time-series methodology for category-specific vehicular energy and emissions modeling. *Sustainability* 14(3):1900. [doi:10.3390/su14031900](https://doi.org/10.3390/su14031900)
- Prokhorenkova, L., Gusev, G., Vorobev, A., Dorogush, A. V. and Gulin, A. (2018). CatBoost: unbiased boosting with categorical features. *Advances in Neural Information Processing Systems 31*, 6638–6648. [proceedings page](https://papers.nips.cc/paper/2018/hash/14491b756b3a51daac41c24863285549-Abstract.html)
- Ribeiro, M. T., Singh, S. and Guestrin, C. (2016). “Why should I trust you?”: explaining the predictions of any classifier. *Proceedings of KDD 2016*. [doi:10.1145/2939672.2939778](https://doi.org/10.1145/2939672.2939778)
- Roberts, D. R. et al. (2017). Cross-validation strategies for data with temporal, spatial, hierarchical, or phylogenetic structure. *Ecography*. [doi:10.1111/ecog.02881](https://doi.org/10.1111/ecog.02881)
- Wolpert, D. H. (1992). Stacked generalization. *Neural Networks*. [doi:10.1016/S0893-6080(05)80023-1](<https://doi.org/10.1016/S0893-6080(05)80023-1>)
