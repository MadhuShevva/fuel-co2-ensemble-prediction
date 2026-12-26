# Pre-registration notes

Written before the experiments they describe. An entry is not edited after the experiment is run; changes are added below it with a date and a reason.

## Direction 2: regime-aware choice between "stays as now" and the model

**Written:** 2026-12-26, before any gate is built or scored.

**What we have already seen (so this is not a blind test):** in the M1 evaluation, on the single hybrid vehicle in the Stage I test split, "stays as now" scored higher than the model for the 5-second average (CO₂ R² 0.84 against 0.57; fuel 0.76 against 0.66), and on the petrol classes the model scored higher. This is the observation that motivates the hypothesis. It comes from one vehicle.

**Hypothesis H2:** a gate that picks, for each second, between persistence and the model using only information available at that second, has a lower window-average error than the better of the two used alone, on vehicles the gate has not seen.

**Data:** the Stage I data with leave-vehicle-out cross-validation for the gate (all 27 vehicles, so every hybrid is held out once); an external second dataset (to be chosen and checked before use) for a final confirmation.

**Gate candidates (fixed now):** (a) a rule on powertrain class; (b) logistic regression on a short list of features known at t (speed, acceleration, engine-on indicator where present, recent variance of the rate); (c) a depth-3 tree on the same features. Oracle gate and random gate are reported as bounds.

**Metrics:** window-average R² and MAE; paired difference of squared error against the better single method, with a cluster bootstrap by vehicle (1,000 resamples, 95 % interval).

**Decision rule:** H2 is supported if the 95 % interval of the improvement over the better single method excludes zero on the leave-vehicle-out result and the sign agrees on the external dataset. If the gain is inside the interval of zero, we report that persistence-versus-model selection does not help beyond the powertrain class, and the paper uses the finding only as a limitation of forecasting.

**Known risk:** how many hybrids are in the data. If fewer than three, H2 cannot be confirmed, only described.

## Direction 3: numbers in generated explanations

**Written:** 2026-12-26, before the chatbot is evaluated (module M5).

**Hypothesis H3a:** without a guard, a hosted language model asked about a report's findings states at least one number that is not in the report's facts in a non-trivial share of answers. **H3b:** the guard with one retry and a rule-based fallback reduces delivered ungrounded numbers to zero at a cost in answer quality that we measure rather than assume.

**Data:** the M5 question set (about 70 questions: in scope, off topic, adversarial, follow-up) run on at least 30 reports, each question on each report for each system.

**Systems:** no guard; guard with retry; guard with retry and fallback; at least two free hosted models and a rule-based system as the floor.

**Metrics:** per answer, the number of numbers not found in the facts (tolerance for rounding as implemented in `chat.py`); share of answers with at least one; first-attempt failure rate; fallback rate; two-reader correctness score (0 to 2) on a sample of 60 answers with agreement reported; refusal recall on off-topic and adversarial questions; latency.

**Decision rule:** H3a is stated as the measured rate with a bootstrap interval by report, whatever it is, including near zero. H3b is supported if delivered ungrounded numbers are zero by construction and the mean correctness score of guarded answers is not lower than unguarded answers by more than 0.2 points.

**Limit on the claim:** the check covers numbers only. It says nothing about whether a causal statement is true.

## Direction 1: leakage-controlled benchmark

Waiting for a second dataset. The datasets, splits, models and metrics in `../stage2/research-track.md` stand as the plan; this entry will be completed and dated before any of the extra-dataset runs.
