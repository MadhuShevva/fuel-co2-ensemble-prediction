# Evaluation report

Generated 2026-12-26 at commit `316b946` by `evals/make_report.py`. Every number comes from a JSON file in `evals/results/`, written by the module's eval script. Gates are defined in `docs/stage2/`.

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
