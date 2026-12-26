# Evaluation report

Generated 2026-12-26 at commit `2f806f0` by `evals/make_report.py`. Every number comes from a JSON file in `evals/results/`, written by the module's eval script. Gates are defined in `docs/stage2/`.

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
