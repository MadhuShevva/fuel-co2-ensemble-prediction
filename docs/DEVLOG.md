# Development log

Every change to the project, in order, with the reason for it and the evidence that it worked. New entries go at the bottom. Each module of Stage II adds one entry when it is finished: what was built, what was checked, what failed or was left out, and the commit that carries it.

How to read an entry: **Change** says what was done, **Why** says what problem or question led to it, **Check** says how we know it works, **Not done** lists what we left out on purpose.

---

## Stage I (public-dataset analysis)

### 1. Replace the synthetic-data run by the public dataset
* **Change:** the project now uses the public IMaTS-McGill dataset (27 vehicles, 74 trips, 287,718 rows at 1 Hz) and the old synthetic run is archived in `archive/synthetic_data_run/`.
* **Why:** the synthetic run gave R² of about 0.97, which says nothing about real data and must not be quoted.
* **Check:** `scripts/get_public_dataset.sh` downloads the files; results in `results/` all come from this data.

### 2. Notebook logic moved into a tested package (`src/fuelco2/`)
* **Change:** data loading, trip cutting, causal features, splits, models, evaluation, training and prediction became modules; notebooks call them.
* **Why:** the notebooks held the logic, so nothing was testable and the two notebooks could drift apart.
* **Check:** parity runs matched the notebooks' row counts, splits and R²; unit tests cover trip boundaries, target alignment, feature causality, no fuel signal in CO₂ inputs and split integrity.

### 3. Honest evaluation protocol
* **Change:** all scores are on unseen vehicles or unseen trips (grouped splits). Model selection uses 5-fold `GroupKFold` inside the training split only; test splits are scored once.
* **Why:** random row splits put near-identical seconds of the same trip in train and test and inflate R². Published numbers often do this, so ours are lower and not comparable with them.
* **Check:** `tests/test_pipeline.py` asserts that no trip or vehicle appears on both sides.

### 4. Longer-context features and a window target
* **Change:** added physics features and a 62-feature long-context set (`lc_*`), plus fuel-history features; defined the target `w5`, the mean over t+1..t+5.
* **Why:** forecasting one exact second at t+5 is noisy; most of the unexplained part is in the target, not in the model.
* **Check:** causality tests (changing future rows must not change earlier features).

### 5. A stronger 5-second forecast, selected by cross-validation
* **Change:** searched model families, losses, targets and tuning with grouped CV, then scored the winners once on the test splits with cluster bootstrap. Write-up: `docs/FORECAST.md`; data in `results/forecast_*.csv`.
* **Why:** the question "is the 5-second forecast just bad?" needed an answer by experiment.
* **Check / result:** on the window target, unseen vehicles: R² 0.59 (CO₂) and 0.65 (fuel), against 0.50 and 0.52 for the single-second model scored on the same target, and 0.55 and 0.57 for "stays as now". Only one gain over the earlier window model is statistically clear (fuel, unseen trips). A hybrid vehicle is predicted better by "stays as now".
* **Not done:** a sequence neural network (no deep-learning package in the sandbox).

### 6. SHAP and LIME in plain language, plus diagnosis and a grounded chat core
* **Change:** `explain.py` gives every feature a plain name and a driver group; `diagnose.py` turns a trip's numbers into ranked findings with evidence and vetted tips; `chat.py` answers questions only from those facts (scope gate, number guard, LLM adapters, rule-based fallback).
* **Why:** a score alone is not useful to a driver; and a chatbot that can invent numbers is not safe to ship.
* **Check:** `tests/test_report_chat.py` (36 tests): SHAP additivity under 1e-6, every number in an answer appears in the facts, off-topic questions never reach the model.
* **Fixed on the way:** the scope gate let some off-topic questions through ("tell me a good joke"); it was rewritten with strong terms, weak terms and references to the report, and the tests were extended.

### 7. Reproducibility audit
* **Change:** retrained the four final models from scratch; `STRIDE` default set to 6 (the value behind the reported numbers; robustness uses 12); notebooks regenerated and executed; test count corrected to 63.
* **Why:** to make sure every number in the README can be regenerated.
* **Check:** the four retrained models give test metrics identical to the committed `results/final_*_h5.json`; both notebooks run without errors and show no raw feature names.

### 8. Documentation and report
* **Change:** README, RESULTS, ARCHITECTURE, ROADMAP, REPO_GUIDE and the index files were brought in line; the Stage I report gained section 4.7.1 on the 5-second average; the resume bullets were rewritten with like-for-like comparisons.
* **Why:** numbers must say the same thing everywhere. A first resume bullet mixed two scorings and was replaced.
* **Pushed:** commit `316b946` to `main`.

---

## Stage II (application), module by module

Workflow for every module: specification in `docs/stage2/` → build → unit tests → integration check against the modules before it → module evaluation (`make eval`) → this log → commit and push. Gates are fixed in the specification before building.

### M1 Model serving
* **Change:** `src/fuelco2/serving.py` (`ServingModels`): loads the four LightGBM bundles lazily, verifies each against `Models/serving/manifest.json` (SHA-256), returns the estimate and the 5-second forecast, and always returns the "stays as now" baseline beside the forecast (measured current rate when the log has it, otherwise the estimate). `write_manifest` records file hash, target, task, held-out metrics and size. `reliability()` returns the stored held-out score with plain cautions. Tests in `tests/test_serving.py` (8). Evaluation in `evals/run_m1.py`; `evals/make_report.py` writes `evals/REPORT.md`; `make eval` runs both.
* **Why:** the app needs one place that loads models once, refuses a changed file, and never shows a forecast without its baseline. The manifest lets every report say which model produced it.
* **Check:** all three gates pass on the real data: the four bundles reproduce their stored held-out R² exactly; an hour-long trip takes 0.23 s end to end (limit 2 s); serving needs 190.6 MB (limit 400 MB).
* **Found on the way:** the first memory figure (2.7 GB) was wrong. A child process inherits the parent's peak in `ru_maxrss`, and the parent held the training frame. The eval now reads `VmHWM` from `/proc` in a fresh process, which gives the real figure.
* **Finding for the paper:** on the one hybrid in the test set, "stays as now" beats the model (R² 0.84 against 0.57 for CO₂); on petrol classes the model wins (0.53 against 0.30). One vehicle only, so it is a pointer for direction 2 in the research track, not a result.
* **Not done:** Extension Stacking as the estimator with a model-agreement spread, and its coverage test (spec tasks 4 and 5). The module ships LightGBM bundles (about 1 MB and 3.6 MB each, kept out of git; only the manifest is committed).

### M2 Analysis service (trip facts)
* **Change:** new `src/fuelco2/facts.py` with `summarise()` and the `TripFacts` dataclass: trips, totals (estimated and measured grams, g/km, mean, p90, peak), idle, hard acceleration and braking events, speed and stops, cold start with extra grams, ranked peaks, comparison with the training peers of the vehicle class, mileage for fuel, and data quality. Every threshold used is stored in `definitions`. `diagnose.analyze` now adds it to each report as `trip_facts`; run detection, JSON conversion and the data-quality checks were moved out of `diagnose.py` into this module so there is one implementation. `tests/test_facts.py` (15 tests) builds trips with known structure. `evals/run_m2.py` checks the facts on real held-out trips; `make eval` now runs M1 and M2.
* **Why:** findings (M4) and chat answers (M5) must only quote numbers that one place computed. Before, the same numbers were computed in several places inside `diagnose.py`.
* **Check:** constructed-trip gates all pass (90 idle seconds of 600, five hard brakes, one stop, totals equal the sum of estimates, a 70 s gap makes a new trip and a 20 s fragment is dropped, identical JSON twice). On real held-out trips the estimated total is within 0.4 % and 4.1 % of the measured total on the two largest CO₂ trips and within 1.1 % and 1.8 % on the two largest fuel trips.
* **Gate not met (distance):** the speed integral is 0.4 % to 4.6 % shorter than two independent GPS references on the five longest trips. The spec's reference ("the dataset's own distance") does not exist, so the gate was reworded with the reason written next to it, not loosened afterwards. Likely cause: the OBD speed signal reads slightly low. Effect: g/km and mileage can be a few percent too high; the app must say "about".
* **Found on the way:** on the hybrid (Chevrolet Volt, five held-out trips) the estimated totals are 41 % low for CO₂ and 17 % low for fuel; for petrol vehicles the mean bias per vehicle is within about ±5 % for CO₂ and ±16 % for fuel (one Malibu trip, +16 %). The app has to warn on hybrids. This also supports research direction 2.
* **Not done:** the findings in `diagnose.py` still compute some of their own numbers; a test pins the overlap to `trip_facts` and the full switch is part of M4.

### M3 Explanations
* **Change:** `explain.moment_payload` builds the one-click explanation (SHAP drivers always; LIME in a worker thread with a 5 s limit; a `lime_status` of ok, weak fit, not requested, timed out or unavailable; the caveat sentence). `diagnose.TripReport.moment` now uses it and adds `trip_id`, `elapsed_s` and `time`. `save_contributions` / `load_contributions` store the per-second contribution matrix compressed. `group_effects` takes a rounding argument so sums can be checked exactly. `tests/test_explain.py` (15 tests); `evals/run_m3.py`; `make eval-m3`; M3 section in `evals/REPORT.md`.
* **Why:** the app and the chatbot must show the same drivers, must never fail because the second method is slow or poor, and must never present a model's reliance as a cause.
* **Check (gates met):** SHAP additivity on all four served bundles, worst error 1.4e-14; every feature of every bundle has a plain name and a cause group; group effects add up to the total contribution (error under 1e-12); LIME for one moment takes 0.07 to 0.18 s.
* **Gate not met (runtime):** SHAP on a 3,600 s trip takes 15.0 s (CO₂) and 16.6 s (fuel) for the forecast models against a gate of 3 s. Exact TreeSHAP on 500 trees of 63 leaves with 206 to 216 features costs about 5 ms per row on two cores, and a second thread helps by only about 20 %. The gate was not changed after seeing this. The estimate models pass (0.5 to 0.9 s). Consequence: M6 computes contributions in a background job after upload and serves them from the cache; the moment click explains one row.
* **Measured on the way:** over 200 random held-out moments per bundle, LIME's top eight features overlap SHAP's top eight by 46 % and 54 % (CO₂ estimate and forecast), 41 % and 50 % (fuel); 62 % to 68 % of LIME fits are below local R² 0.3. So LIME is a weak second opinion here and the payload says so; the chatbot must not quote LIME agreement when `weak` is set. Top-3 cause groups of a trip stayed within one place in 100 % of 200 resamples per bundle.
* **Not done:** a faster approximation for long forecast trips (for example explaining every fifth second); not needed while the cache works.

### M4 Diagnosis (findings and tips)
* **Change:** all finding thresholds moved from `diagnose.py` to `config.FINDINGS` and echoed in every report as `facts["thresholds"]`. Findings (peers, idling, hard acceleration, cold start, high speed, data warnings) now read the `TripFacts` of M2 instead of recomputing their numbers; the new `build_findings(...)` is the one place that assembles them, ordered by severity and then by grams. Evidence now carries every number a sentence quotes (`rate_ratio`, `window_minutes`, `threshold_kmh`, `pct_vs_typical`, `n_windows`, `share_used`, ...). `check_finding` / `check_findings` lint a finding: each number in the title and detail must be in its evidence (allowing for rounding, percentages and sign), the tip must be in `TIPS`, no "fault/defect/broken/failure", severity known, list ordered. Two texts were reworded to pass: the sampling warning no longer says "1 Hz", and the `excess_emission` tip no longer mentions an engine needing servicing. `tests/test_diagnose.py` (41 tests) builds constructed trips with injected behaviour. `evals/run_m4.py`, `make eval-m4`, M4 section in `evals/REPORT.md`, and a review sheet `evals/results/m4_review.md`.
* **Why:** the chatbot may only repeat what a finding states, so a sentence with a number that is not in its evidence is a bug that could reach a user. Before this, thresholds were scattered, some findings recomputed numbers that M2 already had, and nothing checked the text.
* **Check (gates met):** every injected behaviour is found at the severity its share implies (idling 9/18/35 %, hard acceleration 2/4/8 %, cold start, high speed, peers, measured disagreement and an injected 60 s excess stretch, each data warning); a clean trip has nothing above `info`; praise tone for an efficient trip, concern when anything is high (a data warning included). On the held-out trips of the two served estimate models (10 per target): 0 lint problems in 86 findings; findings moved by no more than one severity level in all 431 comparisons under 5 % random row dropout (10 longest trips, 5 draws each).
* **Found on the way (real trips):** (1) On the hybrid the "idling" findings were engine-off stops costing under 1 % of the trip's CO₂ but rated high. Added `idle_min_g_share` (2 %): below it the finding is `info` with no tip. This was changed after seeing the real trips, so the plausibility mark is not an independent test of it; the share-of-seconds thresholds were not touched. (2) The first lint run on real trips reported 23 mismatches. All were the lint's own arithmetic (text rounded from the raw value and the evidence rounded again; "14 % below" against −14), so the lint was corrected, not the text. A deliberately wrong number is still caught by a test.
* **Open issue:** all 10 high `excess_emission` findings (5 per target) are on the five Chevrolet Volt trips. The model under-estimates the hybrid (M2), so measured output sits above what it explains for reasons unrelated to driving. The finding is true to its definition but its tip points at driving or load. Not tuned away; the app must show the hybrid warning beside findings for that class, and a hybrid-aware rule belongs to the paper's direction 2 or a later module.
* **Not done:** the plausibility review by a person (target 90 % "plausible"). The sheet is written and the script does not mark it. Madhu or the guide should fill it in before the paper or the report claims a plausibility rate.

### M5 Grounded chatbot
* **Change:** `chat.py` gained `sanitise_facts` (drops coordinates, file names, vehicle ids and paths from the facts before they reach any provider; trip ids become "trip N"; times trimmed to time of day), `risk_check` (prompt-injection and fault-diagnosis requests get a fixed refusal, no model call), `not_in_report` (questions about road type, prices, other trips, locations, tyre pressure and similar get an honest "the report does not contain this" plus what it does contain, no model call), `output_problem` (a model reply that leaks the prompt or uses fault language is rejected), and a rewritten `ChatSession`: scope gate → risk check → not-in-report → model, two attempts with the number guard and output check → rule-based answer. Results now carry `source` (llm, rules, off_topic, greeting, refused), `first_attempt_ok`, `attempts` and `guard`. The rule-based floor gained an answer for "compare with typical". New `tests/test_chat_m5.py` (44 tests with the gate tests), `evals/chat_questions.jsonl` (78 questions), `evals/run_chat_eval.py`, `make eval-m5`, M5 section in `evals/REPORT.md`, and a scoring sheet `evals/results/m5_scoring_sheet.md`.
* **Why:** the chatbot must never show a number the report lacks, must not be steerable by text in the question, and must say plainly when the report cannot answer. Sending coordinates or file names to a hosted model was a privacy gap in the first version.
* **Check:** the question file was written before the first run: 40 in-scope questions over ten intents, 15 off-topic, 10 adversarial, 5 follow-ups, plus a sixth group of 8 questions the report cannot answer (added for the honesty metric; the spec had four groups). Run against three real reports from held-out vehicles (least-flagged Malibu trip, idling-heavy Jetta trip, a Malibu copy with injected data problems), 234 rule-based answers. Final run: 0 ungrounded numbers delivered (also 0 for five scripted models: good, inventor, faulty, leaker, obedient, 135 answers each); refusal recall 100 %; in-scope refused 0 %; honesty 100 %; no scolding words; 96 % of in-scope questions answered from the finding that matches the topic.
* **Gates missed on the first run, then fixed (recorded because it makes the final numbers not independent):** in-scope questions refused 24.4 % against a limit of 5 % ("What are the main problems you found?", "Can I trust these numbers?", "What should I do differently next time?", "Were there any problems with my data file?" and follow-ups); refusal recall 95.7 % (one miss: "Is the Tesla Model 3 better than the Toyota Prius?"); honesty 90 % (one miss: litres per 100 km on the highway only). The gate vocabulary was widened, other makes are refused unless the question says "my" or "this", short follow-ups pass only with history, and the not-in-report patterns were extended. Along the way a price pattern caught "How much extra did the first minutes cost?" and was narrowed. The question file was not edited; first-run numbers are in `evals/results/m5_first_run.json`.
* **Found on the way:** reading the scoring sheet, the rule-based floor answers cold-start and warm-up questions with the trip summary when no cold-start finding exists. It is grounded, but it does not say "no cold-start effect was found". This is what the two-reader correctness score is for; not changed before they have read it. Also, none of the three reports has praise tone, so the praise-tone check was not exercised.
* **Not done:** the hosted free model has not been called (no network or key here; run `make eval-m5 PROVIDER=groq` locally with the key in your environment, never in chat) so first-attempt failure rate, fallback rate and latency are open. Two-reader correctness scoring (mean at least 1.3 for rules, 1.6 for the model) needs two people. Conversation storage and streaming belong to M6.
