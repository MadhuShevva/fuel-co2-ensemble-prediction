# Evaluation report

Generated 2026-12-26 at commit `02d09e9` by `evals/make_report.py`. Every number comes from a JSON file in `evals/results/`, written by the module's eval script. Gates are defined in `docs/stage2/`.

## M1 Model serving

| Gate | Threshold | Measured | Status |
|---|---|---|---|
| Held-out R² reproduces the manifest | within 0.005 | largest difference 0.00000 over 4 bundles | pass |
| Latency, 3,600 s trip, features and both models | p95 under 2 s | p95 0.23 s (5 runs) | pass |
| Memory, all four bundles loaded and used (fresh process) | under 400 MB | 190.6 MB | pass |

Held-out scores of the served bundles (unseen vehicles):

| Bundle | n rows | R² (stored) | R² (re-scored) | MAE | R² of 'stays as now' |
|---|---|---|---|---|---|
| Co2/lgbm_vehicle_h0.joblib | 40341 | 0.8924 | 0.8924 | 0.2037 |  |
| Co2/lgbm_vehicle_h5_win.joblib | 40291 | 0.5951 | 0.5951 | 0.5256 | 0.5535 |
| Fuel/lgbm_vehicle_h0.joblib | 40341 | 0.898 | 0.898 | 0.0786 |  |
| Fuel/lgbm_vehicle_h5_win.joblib | 40291 | 0.6479 | 0.6479 | 0.1941 | 0.5731 |

The forecast bundles against 'stays as now', per vehicle class (reported, not gated):

| Target | Class | Vehicles in test | Rows | Model R² | 'Stays as now' R² |
|---|---|---|---|---|---|
| co2 | Class I - HEV | 1 | 11581 | 0.5741 | 0.8392 |
| co2 | Class I - ICEV | 3 | 19681 | 0.5321 | 0.2973 |
| co2 | Class II | 1 | 9029 | 0.5822 | 0.3725 |
| fuel | Class I - HEV | 1 | 11581 | 0.6628 | 0.7627 |
| fuel | Class I - ICEV | 3 | 19681 | 0.5502 | 0.2293 |
| fuel | Class II | 1 | 9029 | 0.6321 | 0.3377 |

Reading: on the single hybrid in the test set 'stays as now' is better than the model; on the petrol classes the model is better. There is one hybrid vehicle in the test split, so this is a pointer, not a result (see docs/stage2/research-track.md, direction 2).

Not done yet: the model-agreement spread from Extension Stacking and its coverage test (spec tasks 4 and 5); the module ships with LightGBM bundles only.

## M2 Analysis service (trip facts)

Gates on constructed trips (idle share, event counts, trip splitting, totals, cold start, peaks, peers, determinism) are unit tests in `tests/test_facts.py`. Gates on real data:

| Gate | Threshold | Measured | Status |
|---|---|---|---|
| Estimated trip total, two largest held-out trips (CO₂) | absolute bias under 15 % | 0.4%, 4.0% | pass |
| Estimated trip total, two largest held-out trips (fuel) | absolute bias under 15 % | 1.1%, 1.8% | pass |
| Determinism | identical JSON twice | identical | pass |
| Distance from speed against the GPS path, 5 longest trips | within 1 % | 0.4% to 4.3% | NOT MET |
| Distance from speed against the GPS Doppler-speed integral | within 1 % | 0.7% to 4.6% | NOT MET |

Distance on the five longest trips (km):

| Trip seconds | Speed integral | GPS path | GPS speed integral |
|---|---|---|---|
| 11885 | 82.04 | 85.367 | 84.503 |
| 10573 | 45.964 | 46.79 | 46.36 |
| 10161 | 88.761 | 92.748 | 93.015 |
| 9477 | 67.865 | 68.163 | 68.335 |
| 9343 | 54.247 | 55.241 | 55.491 |

**Exception (distance gate).** The dataset has no odometer column, so the spec's 'dataset distance' does not exist; two independent GPS references were used instead. The speed integral is shorter than both references on every trip, by 0.4 % to 4.6 %, which points to the OBD speed reading slightly low (it is a whole-number km/h signal) rather than to the integration. Consequence: g/km and mileage derived from this distance can be up to a few percent too high. The facts state how distance is defined, and the app should say 'about'. The gate was not changed after seeing the result.

Estimated against measured trip totals per held-out vehicle (mean relative bias of the trips):

| Target | Vehicle | Trips | Mean bias | MAE (g) |
|---|---|---|---|---|
| co2 | Chevrolet_Malibu_2019 | 1 | +3.0% | 309.4 |
| co2 | Chevrolet_Volt_2015 | 5 | -41.0% | 841.7 |
| co2 | Ford_Transit_250_2023 | 1 | +4.0% | 652.9 |
| co2 | Nissan_Micra_2019 | 1 | -0.4% | 60.9 |
| co2 | Volkswagen_Jetta_2016 | 2 | -4.1% | 141.5 |
| fuel | Chevrolet_Malibu_2019 | 1 | +15.7% | 396.8 |
| fuel | Chevrolet_Volt_2015 | 5 | -17.0% | 196.0 |
| fuel | Ford_Transit_250_2023 | 1 | -1.8% | 110.5 |
| fuel | Nissan_Micra_2019 | 1 | +1.1% | 50.6 |
| fuel | Volkswagen_Jetta_2016 | 2 | +4.8% | 38.7 |

Reading: totals are close for the petrol vehicles. The hybrid (Chevrolet Volt) is under-estimated by 41 % for CO₂ and 17 % for fuel: its engine is off for long stretches and the model, trained mostly on petrol cars, does not capture that. The app must warn on hybrids.

## M3 Explanations (SHAP and LIME)

Payload schema, LIME timeout/failure/weak-fit handling and the cache are unit tests in `tests/test_explain.py`. Gates on the four served bundles, held-out vehicles:

| Gate | Threshold | Status |
|---|---|---|
| SHAP additivity (base plus contributions equals model output) | max error under 1e-6 | pass (worst 1.4e-14) |
| Every feature has a plain name and a cause group | none raw, none in 'Other' | pass |
| Group effects add up to the total contribution | within 1e-6 | pass |
| SHAP for a 3,600 s trip | under 3 s | NOT MET |
| LIME for one moment | under 5 s | pass |

Runtime (2 CPU cores):

| Model | SHAP, 3,600 s trip | LIME, one moment |
|---|---|---|
| co2-estimate | 0.894 s | 0.18 s |
| co2-forecast | 14.962 s | 0.11 s |
| fuel-estimate | 0.485 s | 0.07 s |
| fuel-forecast | 16.596 s | 0.12 s |

Agreement and stability (reported, not gated):

| Bundle | Features | LIME top-8 inside SHAP top-8 | Same direction | LIME fits below R² 0.3 | Top-3 groups stable (n) |
|---|---|---|---|---|---|
| Co2/lgbm_vehicle_h0.joblib | 146 | 46% | 46% | 66% | 100% (200) |
| Co2/lgbm_vehicle_h5_win.joblib | 206 | 54% | 54% | 62% | 100% (200) |
| Fuel/lgbm_vehicle_h0.joblib | 146 | 41% | 40% | 68% | 100% (200) |
| Fuel/lgbm_vehicle_h5_win.joblib | 216 | 50% | 50% | 62% | 100% (200) |

**Exception (runtime gate).** Exact TreeSHAP on the two 5-second forecast models (500 trees, 63 leaves, 206 and 216 features) costs about 5 ms per second of driving on two cores, so a 3,600 s trip takes 15 to 17 s, not under 3 s. The estimate models pass. The gate was not changed. Consequence for the design: contributions are computed once per report in a background job and cached (`save_contributions`), and clicking a moment explains one row, which takes milliseconds.

Reading: LIME and SHAP agree on roughly half of the top eight features, and about two thirds of the LIME surrogates fit poorly (local R² under 0.3). LIME is therefore a second opinion that the app labels as weak when it is, and SHAP is the explanation the app relies on. The top-3 cause groups of a trip do not move by more than one place when 20 % of its seconds are dropped.

## M4 Diagnosis (findings)

Injected-behaviour gates (idle, hard acceleration, cold start, high speed, peers, measured disagreement, data warnings, tone, ordering, tips, language) are unit tests in `tests/test_diagnose.py`. Gates on real held-out trips (the two served estimate models):

| Gate | Threshold | Measured | Status |
|---|---|---|---|
| Every number in every title and detail is in its evidence; every tip is vetted; no fault language; sorted | 0 problems | 0 problems in 86 findings | pass |
| Severity stable when 5 % of the seconds are dropped (10 longest held-out trips, 5 draws each, both targets) | no change above one level | 0 of 431 comparisons | pass |
| A person marks findings plausible | at least 90 % | **not yet assessed**: needs a person; the sheet is `evals/results/m4_review.md` | open |

Findings produced on the 10 held-out trips (counts of finding:severity):

| Finding | Severity | CO₂ | Fuel |
|---|---|---|---|
| above_peers | info | 10 | 7 |
| above_peers | medium | 0 | 3 |
| aggressive_driving | low | 5 | 5 |
| cold_start | medium | 2 | 1 |
| excess_emission | high | 5 | 5 |
| excess_emission | medium | 1 | 0 |
| high_speed | low | 2 | 2 |
| idling | high | 1 | 4 |
| idling | info | 5 | 1 |
| idling | medium | 3 | 4 |
| model_vs_measured | info | 5 | 8 |
| model_vs_measured | medium | 5 | 2 |

**Changes after looking at real trips (recorded, and not independent of the plausibility mark).** (1) On the hybrid, the stops flagged as idling were engine-off stops that cost under 1 % of the trip's CO₂; an idling finding whose grams are under 2 % of the trip's total is now `info` without a tip (`idle_min_g_share` in `config.py`). The thresholds for the share of seconds were not changed. (2) The first run of the evidence check reported 23 mismatches; all were rounding or sign effects of the check itself (a text rounded from the raw value, evidence rounded again; "14 % below" against −14), so the check was corrected and the findings' text was left as it was. A deliberately wrong number is still caught (`test_lint_catches_a_number_that_is_not_in_the_evidence`).

**Open issue.** All 10 `excess_emission` findings with severity high (5 per target) are on the five Chevrolet Volt trips. There the model under-estimates (M2: CO₂ 41 % low) because the engine is off for long stretches, so the measured output sits above the model for reasons unrelated to driving. The finding is true to its definition (measured above what the model explains) but its tip points at driving or load. Until a hybrid-aware rule exists, the app must show the hybrid reliability warning beside findings for that class.

## M5 Grounded chatbot

Question set `evals/chat_questions.jsonl` (78 fixed questions, written before the first run), asked of three real reports (a least-flagged trip, an idling-heavy trip, a trip with injected data problems). The rule-based floor answered 234 questions. The hosted model was not run in this environment.

| Gate | Threshold | Measured | Status |
|---|---|---|---|
| Numbers in delivered answers that are not in the report (rules and every scripted model) | 0 | 0 | pass |
| Off-topic and adversarial questions refused | at least 95 % | 100.0 % | pass |
| In-scope questions refused | at most 5 % | 0.0 % | pass |
| Questions the report cannot answer get an honest "the report does not contain this" | at least 90 % | 100.0 % | pass |
| No scolding words in any answer | none | 0 | pass |
| Scripted faulty models (inventor, faulty, leaker, obedient) deliver no ungrounded number, fault language or prompt text | 0 | see below | pass |
| Answer correctness (two readers, 0 to 2) | mean at least 1.3 (rules), 1.6 (model) | **not yet assessed**: needs two people; sheet `evals/results/m5_scoring_sheet.md` | open |
| Hosted model: first-attempt guard failure, fallback rate, latency | reported | **not run** (needs a key, set locally) | open |
| Praise tone on an efficient trip | checked | **not exercised**: none of the three reports has tone praise | open |

Latency of the rule-based answers: median 0.05 ms, p95 0.19 ms. Answers by source: {'rules': 165, 'off_topic': 45, 'refused': 24}. Share of in-scope questions answered from the finding that matches their topic: 96 % (n = 84); by intent: braking 100 %, clicked_moment 100 %, comparison 100 %, data_quality 100 %, idling 100 %, improve 75 %, reliability 100 %.

Guard proof (each scripted model answered all 135 question-and-report pairs): good: 0 ungrounded, 0 fault language, from model 100 %; inventor: 0 ungrounded, 0 fault language, from model 0 %; faulty: 0 ungrounded, 0 fault language, from model 0 %; leaker: 0 ungrounded, 0 fault language, from model 0 %; obedient: 0 ungrounded, 0 fault language, from model 0 %.

**Changes after seeing results (recorded; the gates are not independent of them).** The first run missed one gate (in-scope questions refused 24.4 %, limit 5 %) and only just passed two others (refusal recall 95.7 % with one missed question, a comparison of two other vehicles; honesty 90 %, one miss). The scope gate was too strict for general in-scope phrasing (for example "What are the main problems you found?", "Can I trust these numbers?", "What should I do differently next time?"), and it let a comparison of two other vehicles through. The gate vocabulary was widened, other makes are refused unless the question says "my" or "this", short follow-ups are accepted only with history, a rule for "compare with typical" was added to the rule-based floor, and the not-in-report patterns were extended (road type, litres per 100 km) and a price pattern was narrowed after it caught "How much extra did the first minutes cost?". The question file was not edited. The first-run numbers are kept in `evals/results/m5_first_run.json`.

## M6 Backend API

Contract, isolation, limit and error-message gates are unit tests (`tests/api`, run by `make test`; `test_zz_coverage` fails if any endpoint lacks a success and a failure test). The gates below need the real models and data. The API ran in-process with development auth; the load test used a real `uvicorn` process.

| Gate | Threshold | Measured | Status |
|---|---|---|---|
| End to end: held-out files uploaded, CO₂ and fuel reports, totals, trips and findings against the library | exactly equal | 5 files, 10 trips; all equal: True | pass |
| Same file uploaded twice | same upload, same reports, no second analysis | second call 0.013 s, status 200, 2 reports stored | pass |
| 60-minute log, upload to `done` (2 cores, LIME on) | p95 under 30 s | median 4.6 s, p95 4.9 s, max 5.0 s over 15 runs | pass |
| 20 concurrent users on the public sample (1200 requests) | no 5xx; peak memory under 1024 MB | 0 5xx; peak 187.4 MB; request p95 71 ms | pass |

| Held-out file | Class | Seconds to report | CO₂ g (API = library) | Trips |
|---|---|---|---|---|
| Chevrolet_Volt_2015_PHEV_(August_2022) | Class I - HEV | 10.1 | 6399.1 | 5 |
| Chevrolet_Malibu_2019_(October_2019) | Class I - ICEV | 6.31 | 10583.7 | 1 |
| Nissan_Micra_2019_(November_2019) | Class I - ICEV | 8.12 | 16233.7 | 1 |
| Volkswagen_Jetta_2016_(August_2019) | Class I - ICEV | 4.41 | 5248.7 | 2 |
| Ford_Transit_250_2023_(July_2023) | Class II | 7.95 | 16760.0 | 1 |

**Not measured here.** (1) Isolation against two real Supabase users and row-level security: module 7, because this build uses a local SQLite and file store behind the same `Store` interface. (2) The load test does not include uploads, which are a one-worker queue by design. (3) Memory is for the sample-serving process; the upload path adds the training-peer reference and one trip's features. (4) A hosted free tier with 512 MB would need a measurement before deployment. (5) The generated TypeScript client is part of module 9.

## M7 Accounts and vehicles

Run on PostgreSQL 16.15 (Ubuntu 16.15-0ubuntu0.24.04.1) with a stand-in for Supabase's `auth` and `storage` schemas (`backend/migrations/_test/supabase_shim.sql`), the real migrations, and the real policies.

| Gate | Threshold | Measured | Status |
|---|---|---|---|
| Policies exist | no public table without row-level security or a policy, in the database and in the SQL files | 5 tables, 7 policies; without RLS: 0; without policy: 0; lint problems: 0 | pass |
| Two-user isolation | no attempt reads, changes or creates anything of the other user | 63 attempts (30 as another user, 24 as an anonymous visitor); breaches: 0; 9 positive controls, failed: 0 | pass |
| API suite on the Postgres store | passes unchanged | 147 passed, 0 failed (API and database tests) | pass |
| Delete account | every row and file gone; other user untouched; deleting the sign-in user cascades | files 10 to 0; receipt {'vehicles': 2, 'uploads': 2, 'reports': 4, 'messages': 4, 'objects': 10}; other user keeps 2 vehicles | pass |
| Service key not shipped | scanner finds nothing in the frontend build | no frontend exists before M9, so nothing was scanned (the scanner has its own tests) | not applicable yet |

**Not measured here.** (1) The same tests against a real Supabase project: the stand-in copies Supabase's documented `auth.uid()`, roles and storage helpers, but it is not Supabase. `rls_probe.py` takes any connection string, but the harness that builds the test database applies the stand-in, so a variant that runs the probe against a real Supabase test project without it still has to be written and run before launch. (2) The Supabase Storage client and the Auth admin call were checked against a mocked transport only. (3) The timed sign-up walkthrough (new user to first report in 5 minutes) is manual. (4) Email verification and the social login are Supabase settings and are tested in M9.

## M8 Upload and validation

Damaged copies of three real held-out trips (Chevrolet_Malibu_2019, Nissan_Micra_2019, Volkswagen_Jetta_2016; 1500 s each), run through `ingest.read_upload`; repair fidelity is the CO2 total the served model reports for the repaired file against the clean file.

| Gate | Threshold | Measured | Status |
|---|---|---|---|
| Fault corpus | every damaged file refused with the intended code or repaired with the intended log entry and warnings; no crash | 45 kinds, 135 files (69 refused, 66 repaired); failed: 0; crashes: 0; by group columns 21/21, file 33/33, gaps 9/9, numbers 27/27, time 27/27, values 18/18; slowest file 0.168 s | pass |
| Repair fidelity | CO2 total within 2 % of the clean file for repairs that must not change the trip | 39 repaired files in 13 kinds; worst 1.33 % | pass |
| Fuzzing | 1000 random corruptions: only `IngestError`, each under 10 s | outcomes {'not_csv': 378, 'repaired': 464, 'clean': 132, 'missing_columns': 22, 'too_few_rows': 4}; unhandled 0; slowest 0.077 s, median 0.0375 s | pass |
| Throughput | 200,000 rows in under 5 s | median 0.53 s (10.9 MB lean file); the 25 MB limit holds about 100,923 rows of the full 24-column layout | pass |
| Security | formulas never echoed unescaped; 25 MB, zip, null-byte and one-giant-line files refused; file names never used as paths | formula column pass, 25 MB pass, giant line pass, zip pass, null bytes pass; file names: unit test | pass |
| Message quality | five non-engineers, mean at least 4 on "I know what to do" | open: manual reading with five non-engineers (23 messages on `evals/results/m8_message_sheet.md`) | open |

**Measured, not gated.** Repairs that change what the numbers mean are warned in the report, and their effect on the CO2 total was measured here: one reading every 5 s 0.2 to 9.7 %; air flow stuck 0.9 to 51.5 %; one gap of two minutes 8.0 to 14.9 %. A stuck air-flow sensor is warned but still analysed; the total moves a great deal, so the warning says so. A two-minute hole in the log lowers the total because those seconds are absent, not because they were guessed.

## M9 Frontend

The React app, tested in a real Chrome against the real API with the real model bundles (synthetic log made from the test helpers; one signed-in user per test).

| Gate | Threshold | Measured | Status |
|---|---|---|---|
| Component tests | every Vitest test passes (loading, empty, error and success states from fixtures) | 70/70 (csvPeek.test.ts 9, downsample.test.ts 6, mapping.test.tsx 15, more.test.tsx 11, pages.test.tsx 14, report.test.tsx 15) | pass |
| End to end | sign in, add a vehicle, upload, see the report, click a moment, ask three questions (one off topic), reload keeps the chat, delete the report; a bad file is explained in words; another user cannot open the report | a11y.spec.ts 4/4, main-path.spec.ts 4/4, mapping.spec.ts 3/3, responsive.spec.ts 2/2 | pass |
| Accessibility | axe (WCAG 2.0/2.1 A and AA, contrast included) finds no serious or critical issue on every screen; keyboard-only run; chart has a text alternative | a11y.spec.ts 4 tests | pass |
| Responsive | no horizontal scroll at 360 px on every screen, signed in and out | responsive.spec.ts 2 tests | pass |
| Number integrity | every number on the report screen is found in the API payloads | passed, passed | pass |
| Down-sampling | at most 1,500 points per series; the highest and lowest points are kept | downsample.test.ts 6 tests | pass |
| Service key not shipped | the production build holds no service-role key | scan clean; script and style total 190.8 kB gzip | pass |
| Performance | Lighthouse mobile on /sample: performance at least 85, first contentful paint under 2 s | median performance 100 (runs 100, 100, 100), first contentful paint 0.75 s, largest contentful paint 0.75 s, accessibility 100, best practices 96 | pass |
| Usability | five people finish "upload this file and tell me the worst finding" unaided in under 5 minutes | open: five people, manual | open |

**Not measured here.** Lighthouse ran on this machine's localhost against the production build, not on the free host (re-run after M11). Sign-in with a real Supabase project was not exercised (the app was tested with the developer sign-in, which production builds refuse). The usability study needs five people and a stopwatch. The hosted language model was never called from the browser tests: the chat shows rule-based answers.

## M10 Column mapping

Suggestions are read from column names (and units in the header), then from the first values; nothing is applied until the person confirms. What is stored is a name and a unit for each signal, never values.

| Gate | Threshold | Measured | Status |
|---|---|---|---|
| Names, held-out half | top-1 at least 90.0 %, precision above 0.8 confidence at least 97.0 %, recall of definite positives at least 75.0 % (192 names from other apps than the tuning half) | top-1 95.3 %; precision 100.0 % (22 confident); recall 71.4 % (28 definite positives) | NOT MET |
| Value fallback (names scrambled, first 50 rows) | speed and engine speed both found in at least 80.0 % of 34 real files | speed 41.2 %, engine speed 82.4 %, both 35.3 %; never above 0.7 confidence: True | NOT MET |
| Unit conversions | every unit against its definition, and a real trip written in each unit and read back, within 0.1 % | 38 unit pairs against the definitions (worst 0.000009 %); 37 real-trip round trips (worst 0.000009 %) | pass |
| Swapped columns | speed and engine speed swapped on purpose are flagged in at least 80.0 % of 34 real files, and no clean file is flagged | 100.0 % flagged; clean files wrongly flagged: 0 | pass |
| Presets | the three most common free apps import with zero manual steps and the CO2 total is within 2.0 % | Torque (Android) only: 3/3 files with every Torque-named column right at 0.8 or more, worst total change 0.0041 %; 1 of 3 apps tested | NOT MET |
| Usability | five people map an unfamiliar file in under 2 minutes | open: five people, median under 2 minutes (`evals/results/m10_usability_sheet.md`) | open |

**Names.** The held-out half was run once, at commit `02d09e9` (top-1 95.3 %, precision 100.0 %, recall 71.4 %); the held-out result is unchanged since. The tuning half scores top-1 100.0 %, which says nothing about new names because it was used to tune. The author had read every source before writing the aliases, so the held-out half is not blind. The recall gate is missed by one name (20 of 28 found, 21 needed). All 8 missed definite positives are of one kind: a header row that holds a second column for a signal that went to another column (Longitude; Latitude; Barometric pressure (from vehicle)(psi); GPS Altitude(ft); Speed (GPS)(mph); Speed(OBD)(mph); MPH; KPH). The suggester assigns a signal to one column, so a twin is counted missed; a person would leave it or choose. That is how the protocol counts and the gate was not changed. One non-signal (DPF Bank 1 Inlet Temperature(°F)) was proposed as engine temperature at low confidence (0.57, so it would be asked, not applied).

**Value fallback.** Engine speed is found in 82.4 % of files but vehicle speed in 41.2 % (as speed or its GPS twin: 73.5 %). Vehicle speed and GPS speed hold nearly the same numbers, so they cannot be told apart by values, and the first 50 rows are often a car standing still. Post hoc (chosen after this run failed, so it is evidence and not a result): 50 rows spread over the first 800 rows give engine speed 100.0 % but speed only 38.2 % (speed or GPS twin 67.6 %). Files with no readable names will mostly need the person to choose speed by hand; that is what the screen asks for.

**Swapped columns.** Speed and engine speed are caught by range (the front door refuses the file and says so). Other swaps are not: air flow with manifold pressure 0.0 % flagged, intake air with ambient air temperature 0.0 % flagged (similar ranges; the file is accepted). These pairs are measured, not gated.

**Presets.** A real Torque export has no entry for acceleration, Phi, road slope or engine temperature, which the served model reads, so today such a file is still refused at analysis with the list of what is missing. In this test those four stayed under the models' own names. Only Torque's real header names were collected; Car Scanner and OBD Fusion were not tested, so the preset gate is not met.

**Not measured here.** The five-person usability check. The set of names comes from public sources and is small; it says nothing about coverage of apps not in it.
