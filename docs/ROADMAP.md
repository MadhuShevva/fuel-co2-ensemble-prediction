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

## Stage II - specified, not built
The module-by-module specifications, with API contracts, evaluations and acceptance tests, are in [stage2/](stage2/README.md).
Build order: backend and grounded chatbot first, then the frontend, then the column-mapping module.

## Research track (after Stage II)
1. Leakage-controlled benchmark: random rows vs unseen trips vs unseen vehicles.
2. Regime/hybrid-aware choice between "stays as now" and the model for short-horizon forecasting, validated on a second dataset.
3. Measured faithfulness of LLM explanations of per-trip SHAP (number guard and scope gate evaluated on a question set).

Details: [stage2/research-track.md](stage2/research-track.md).
