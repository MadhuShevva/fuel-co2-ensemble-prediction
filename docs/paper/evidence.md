# Evidence ledger

What exists, where it comes from, and what is missing. Updated at the end of every module.

| Item | Status | Source |
|---|---|---|
| Estimate scores on unseen vehicles and trips, both targets | have | `results/final_*_h5.json`, `results/TABLES.md` |
| Repeated-split check of stacking against the best single model | have | `results/public_dataset_robustness.csv` |
| Forecast on the window target with bootstrap intervals | have | `results/forecast_search_test*.csv` |
| Persistence baseline per vehicle class | have, one hybrid only | `evals/results/m1.json`, `evals/REPORT.md` |
| Row-split scores for the same models (to show the inflation) | missing | needs a run of `compare_models.py` with a row split |
| Second public dataset | missing | to find and check (licence, targets, sampling) |
| Number-faithfulness measurements | missing | needs M5 and the question set |
| Per-vehicle error table | have | `results/forecast_search_test_per_vehicle.csv` |
| Related-work sources, read and checked | partly | literature check done once; full reading still to do before writing section 2 |
