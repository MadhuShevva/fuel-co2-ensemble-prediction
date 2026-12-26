# Roadmap

## Stage I - done
- [x] Public dataset (IMaTS-McGill) cleaned, split into trips, leakage-checked features (base, extended, long-context)
- [x] Five base regressors tuned with RandomizedSearchCV + GroupKFold (boosters), fixed settings for RF/ET
- [x] Voting, Stacking, Extension Voting, Extension Stacking (group-aware meta-learner folds)
- [x] Trip-wise and vehicle-wise evaluation, T+0 (estimate) and T+5 (forecast), repeated-split robustness check
- [x] SHAP (exact for the stack) and LIME in the notebooks, in plain-language feature names
- [x] Shared `fuelco2` package with unit tests (trips, target alignment, causality, splits, stacking, SHAP, report, chat guard)
- [x] 5-second-average forecast chosen by grouped cross-validation, scored once, with bootstrap intervals ([FORECAST.md](FORECAST.md))
- [x] Trip report (`diagnose.py`) and grounded chat core (`chat.py`: number guard, scope gate, rule-based fallback)
- [x] Literature check and the three research directions for the paper (see Research track below)

## Stage II - built module by module
The specifications, with API contracts, evaluations and acceptance tests, are in [stage2/](stage2/README.md); what was built, checked and left out is in [DEVLOG.md](DEVLOG.md); the latest evaluation numbers are in [../evals/REPORT.md](../evals/REPORT.md).
Build order: backend and grounded chatbot first, then the frontend, then the column-mapping module.

- [x] M1 Model serving (all gates pass; Extension Stacking spread not done)
- [x] M2 Analysis service (constructed-trip gates met; distance gate not met, documented)
- [x] M3 Explanations (additivity, naming, group-sum gates met; SHAP runtime gate not met on the two forecast models, documented)
- [x] M4 Diagnosis (automated gates met; human plausibility review open; hybrid excess-emission issue open)
- [x] M5 Grounded chatbot (automated gates met with the rule-based floor and scripted models; hosted-model run and two-reader scoring open)
- [x] M6 Backend API (all four evaluation gates pass with a local store and development auth; Supabase store, isolation test on real users, TypeScript client open)
- [x] M7 Accounts and vehicles (all gates pass on PostgreSQL with a Supabase stand-in; real Supabase project run and auth screens open)
- [x] M8 Upload and validation (corpus, repair-fidelity, fuzz and speed gates pass; five-reader message check and vehicle-scope warning open)
- [x] M9 Frontend (component, browser, axe, 360 px, key-scan and Lighthouse gates pass on a local stack; five-person usability study, real Supabase sign-in and Lighthouse on the free host open)
- [x] M10 Column mapping (built; unit-conversion and swapped-speed/RPM gates pass; held-out name recall 71.4 % vs 75 %, value-based fallback and presets (1 of 3 apps) NOT met; usability study open)
- [ ] M11 Deploy and CI (deferred by Madhu until after the paper; the app runs locally with `make local`, see RUN_LOCALLY.md)

Follow-ups found by M10 (not scheduled):
- A reduced-signal model. The served model reads 15 signals; a typical phone-app log has about 8, so such a file is refused today. This is the largest limit on who can use the app.
- Value-based speed detection (speed found in 41 % of files with names scrambled; vehicle speed and GPS speed look the same by value). Sampling rows across the head of the file instead of the first 50 lifts engine speed to 100 % in a post-hoc check but not speed.
- Presets for Car Scanner and OBD Fusion need real exports from those apps.
- More held-out column names from apps not in the set, to test the recall gate again with names the author has not read.

## Research track (after Stage II)
1. Leakage-controlled benchmark: random rows vs unseen trips vs unseen vehicles.
2. Regime/hybrid-aware choice between "stays as now" and the model for short-horizon forecasting, validated on a second dataset.
3. Measured faithfulness of LLM explanations of per-trip SHAP (number guard and scope gate evaluated on a question set).

Details: [stage2/research-track.md](stage2/research-track.md). The paper workspace (pre-registration, outline, evidence ledger) is in [paper/](paper/README.md).
