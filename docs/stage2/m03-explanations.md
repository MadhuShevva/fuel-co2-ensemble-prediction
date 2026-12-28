# M3: Explanations (SHAP and LIME)

> **Status of the code (28 Dec 2026):** this module's code is not on `main`. It is kept, tested, on the branch `archive/stage2-full` (commit `b2a2d6e`). This file is the specification and the record of what was built and what was left open. Paths such as `src/fuelco2/...`, `backend/...`, `frontend/...`, `evals/...` and `make eval-mN` refer to that branch. The SHAP and LIME functions in `src/fuelco2/explain.py` stay on `main` because Stage 1 uses them; the explanation payload shown by the app is on the archive branch.

**Depends on:** M1, M2. **Used by:** M4, M5, M9.

## Purpose

Say, for any second or any trip, which inputs the model relied on to produce its number, in words a driver understands, and say
how much a second method agrees. These are explanations of the **model**, not of physical causes.

## Status

**Built and evaluated (see `evals/REPORT.md`, section M3).** `explain.py`: exact SHAP via LightGBM native contributions (additivity error about 1e-14), exact SHAP for the Extension Stacking model as a weighted sum, LIME, plain-language names and cause groups for every base, extended and long-context feature, `top_drivers`, `agreement`, `group_effects(nd=)`, `global_importance`, and since M3 `moment_payload` (the JSON in the contract below, with a LIME time limit and a stated `lime_status`), `save_contributions` / `load_contributions` (compressed cache), `CAVEAT`. `diagnose.TripReport.moment` builds its output through `moment_payload`. `tests/test_explain.py` has 15 tests covering all five acceptance tests.

**Gate not met: runtime.** SHAP for a 3,600 s trip takes 15 to 17 s on the two 5-second forecast models (about 5 ms per second on two cores), against the gate of 3 s; the estimate models take 0.5 to 0.9 s. The gate was not changed. The design follows from it: contributions are computed once per report in a background job and cached, and a clicked moment explains one row.

**Measured, not assumed:** LIME's top eight features overlap SHAP's top eight by 41 % to 54 % and about two thirds of LIME fits have local R² under 0.3, so the app labels LIME as a weak second opinion when it is. Top-3 cause groups of a trip are stable under dropping 20 % of its seconds.

## Scope

In: per-second contributions, per-trip group effects, global importance, "moment" explanations (SHAP plus optional LIME) for one click,
a stable JSON shape, caching of contributions per report.
Out: counterfactual advice ("if you had braked later you would have saved X"). That would claim causation.

## Contract

`GET /api/v1/reports/{id}/moment?trip_id=&t=` (see M6) returns:

```json
{
  "time": "08:03:10", "predicted": 3.41, "typical_prediction": 1.52,
  "drivers": [{"meaning": "average engine load over the last 5 s", "effect": 0.8, "direction": "raised", "group": "Engine load"}],
  "lime": {"local_r2": 0.41, "items": [{"meaning": "stop-and-go driving", "effect": 0.6}]},
  "agreement": {"n_shared": 3, "n_lime": 8, "shared": ["average engine load over the last 5 s"]},
  "caveat": "These are the factors the model relied on, not proven causes."
}
```

Effects are in the target's units (g/s). `local_r2` is the fit of the LIME surrogate; when it is below 0.3 the response says the second method is weak and the agreement line is omitted from chat answers.

## Data

Contributions are computed on demand for the whole trip once per report and stored compressed in Storage (`reports/{id}/contrib.npz`), because the matrix is large (rows × features). Per-second moments are recomputed from it; LIME is computed only for the highest moment and for clicked moments, with a 5 s time limit.

## Evaluation

| Check | Gate |
|---|---|
| Additivity: base value plus contributions equals the model output | max error under 1e-6 on every served bundle (exists for the stack; add for LightGBM bundles) |
| No "Other" group: every feature of every served bundle has a plain name and a cause group | test fails on any raw `x_` or `lc_` label |
| SHAP versus LIME agreement | reported: mean share of LIME's top-8 found in SHAP's top-8 over 200 random held-out moments (this is the Stage II number to quote, not an assumption) |
| Stability | the top-3 groups of a trip change by at most one position when the trip is resampled to 80 % of its seconds (bootstrap of seconds), reported |
| Group effects sum | the signed group effects add up to the trip's total contribution within 1e-6 |
| Runtime | trip of 3,600 s: SHAP under 3 s; LIME for one moment under 5 s |

## Acceptance tests

`test_shap_additivity_lightgbm_bundles`, `test_every_feature_has_plain_name_in_all_profiles` (to write; the one-off check passed),
`test_group_effects_sum`, `test_moment_payload_schema`, `test_lime_timeout_returns_payload_without_lime`.

## Tasks

1. Add additivity and naming tests for the four serving bundles (0.5 day).
2. Contribution cache (npz) and moment endpoint payload (0.5 day).
3. SHAP-versus-LIME agreement and stability evaluation scripts (1 day).
4. Wording review of the 40 or so feature descriptions with a non-expert reader (0.5 day).

## Risks

* Correlated inputs (engine load and manifold pressure) split their credit: always present groups first, single features second.
* SHAP shows attribution on one model; two models with similar scores can disagree. Never present an explanation as a cause.
