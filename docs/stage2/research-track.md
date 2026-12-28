# Research track: what could be a paper

> **Status of the code (28 Dec 2026):** this module's code is not on `main`. It is kept, tested, on the branch `archive/stage2-full` (commit `b2a2d6e`). This file is the specification and the record of what was built and what was left open. Paths such as `src/fuelco2/...`, `backend/...`, `frontend/...`, `evals/...` and `make eval-mN` refer to that branch.

Written after the literature check (`novelty-literature-check`, December 2026). The honest conclusion was that a standard "ensemble beats single models on fuel and CO₂" result is not novel on its own. This file lists three directions that could carry a paper, ordered by how well the evidence supports them, with a protocol for each. None is started. They begin after Stage II is working, or in parallel if time allows, because each needs a decision from the guide on scope and venue.

## Direction 1: Leakage-controlled benchmark for OBD fuel and CO₂ models

**Claim:** Reported accuracy in this area depends strongly on how data are split; with vehicle-level and trip-level splits, scores fall in a measurable and consistent way, and some published rankings of models change.

**Why it may be new:** Most OBD studies split rows randomly or by trip within the same vehicles. A public, reproducible benchmark that scores the same models under row, trip and vehicle splits, with confidence intervals, is useful and checkable.

**Protocol**

1. Datasets: IMaTS-McGill (already used); at least one more public OBD or telemetry dataset with fuel or CO₂ labels (candidates to verify before committing: the Vehicle Energy Dataset, other public OBD sets found in the literature check).
2. Splits: random rows, grouped by trip, grouped by vehicle; the same models and the same features for all.
3. Models: linear baseline, random forest, gradient boosting, our stacking, a small neural net if feasible.
4. Metrics: R², MAE, with cluster bootstrap by vehicle; rank agreement between splits (Kendall τ).
5. Output: the table of score loss from row to vehicle split, ranking changes, released code and split files.

**Risks:** the second dataset may lack a comparable target; a benchmark paper needs more than one dataset to be convincing. If only one is usable, this becomes a section of a larger paper rather than a paper.

**Evidence already in hand:** Stage I vehicle and trip splits with bootstrap; row-split numbers still to compute for the comparison.

## Direction 2: A regime-aware gate between "stays as now" and the model for short-horizon forecasts

**Claim:** For 5-second-ahead forecasting, a gate that chooses between persistence and the model per regime (for example hybrid operation, steady cruising) beats either alone, and the benefit is explained by identifiable regimes.

**Why it may be new:** Stage I found that persistence beats the model on a hybrid (Chevrolet Volt) and that most of the forecast score is explained by the target definition rather than the model. A principled, validated gate with an explanation of when forecasting helps is a more modest but defensible contribution.

**Protocol**

1. Define regimes before looking at test results: powertrain class, speed band, acceleration state, presence of engine-on events.
2. Gate: a small model (logistic or shallow tree) on features known at time t that predicts which of persistence or model will have the lower error over the next window; trained on grouped CV only.
3. Validate on the held-out vehicles and on a second dataset (Vehicle Energy Dataset has hybrids and ICE cars) as an external check.
4. Metrics: window-average R² and MAE against persistence and the model, cluster bootstrap by vehicle, per-regime breakdown.
5. Ablations: gate with oracle regime labels, gate with random labels.

**Risks:** only a few hybrids in our data (one in the test set): the second dataset is essential. If the gate does not beat the better of the two on held-out vehicles with a clear interval, report the negative result inside direction 1 or the final report.

## Direction 3: Measured number-faithfulness of LLM explanations over SHAP summaries

**Claim:** Free-text explanations generated from SHAP-based facts contain ungrounded numbers at a measurable rate, and a post-hoc number guard with retry removes them at a measurable cost in answer quality and fallback rate.

**Why it may be new:** Many papers show LLM explanations of model outputs; few measure numeric faithfulness with an automatic check and report the intervention's effect. We already have the guard and the fallback.

**Protocol**

1. Questions: the M5 set (about 70 questions, including adversarial) on at least 30 reports (trips) of different tone.
2. Systems: no guard, guard with retry, guard with retry and fallback; two or three hosted free models and a small local one if possible.
3. Metrics: share of replies with at least one ungrounded number (first attempt), numeric precision of claims, answer correctness (two-reader score), refusal behaviour on adversarial questions, latency.
4. Statistics: bootstrap by report; compare systems with paired differences.
5. Output: a table of failure rates by model and guard setting, examples, released question set and facts format.

**Risks:** claims about "faithfulness" must be limited to numbers, not to causal statements; reviewers will ask for human evaluation at scale. Keep the claim narrow and the sample sizes visible.

## Lower priority

* Per-vehicle calibration of the stack using the first N minutes of data: measures how quickly a new vehicle's error falls. Cheap to run on existing data; good as a section.
* Conformal prediction intervals for the 5-second window: gives calibrated ranges for the app; coverage on held-out vehicles is the check.
* Sequence neural network for the window target: blocked by the lack of a deep learning package in the sandbox; the question is whether it improves on the tuned LightGBM, which Stage I gave reason to doubt.

## Suggested paper shapes

| Shape | Contents | Venue type |
|---|---|---|
| A. Benchmark and lessons | Direction 1 plus the regime finding of direction 2 on two datasets | workshop or applied-ML conference, or an open journal |
| B. System paper | the app, the grounded explanation layer, direction 3 as the evaluation | HCI, applied AI or student-research venue |
| C. Combined | A plus B condensed | only if time allows |

The guide should choose between A and B early, since A needs a second dataset and B needs the app and a user study.

## Order of work (proposed)

1. After M1 and M5 exist: run direction 3's experiment, since the code and question set are shared with the app evaluation.
2. Download and inspect the second dataset; decide whether directions 1 and 2 are feasible.
3. Run direction 1 (row, trip, vehicle splits), then direction 2.
4. Write the paper from the results; claims follow the numbers, and failed ideas are reported.

## Rules for this track

* Decisions and gates are written before the experiments (a short pre-registration note in `docs/` committed first).
* Test splits are scored once.
* Every table in the paper comes from a script and a committed result file.
* We state clearly what we did not do and what the data do not support.
