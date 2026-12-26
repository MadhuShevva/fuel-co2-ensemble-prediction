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
- [ ] M10 Column mapping, M11 Deploy and CI

## Research track (after Stage II)
1. Leakage-controlled benchmark: random rows vs unseen trips vs unseen vehicles.
2. Regime/hybrid-aware choice between "stays as now" and the model for short-horizon forecasting, validated on a second dataset.
3. Measured faithfulness of LLM explanations of per-trip SHAP (number guard and scope gate evaluated on a question set).

Details: [stage2/research-track.md](stage2/research-track.md). The paper workspace (pre-registration, outline, evidence ledger) is in [paper/](paper/README.md).
