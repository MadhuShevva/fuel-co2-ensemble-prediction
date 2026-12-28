# Evidence ledger

What exists, where it comes from, and what is missing. Updated at the end of every module.

| Item | Status | Source |
|---|---|---|
| Estimate scores on unseen vehicles and trips, both targets | have | `results/final_*_h5.json`, `results/TABLES.md` |
| Repeated-split check of stacking against the best single model | have | `results/public_dataset_robustness.csv` |
| Forecast on the window target with bootstrap intervals | have | `results/forecast_search_test*.csv` |
| Persistence baseline per vehicle class | have, one hybrid only | `evals/results/m1.json`, `evals/REPORT.md` (branch `archive/stage2-full`) |
| Row-split scores for the same models (to show the inflation) | missing | needs a run of `compare_models.py` with a row split |
| Second public dataset | missing | to find and check (licence, targets, sampling) |
| Number-faithfulness measurements | missing | needs M5 and the question set |
| Per-vehicle error table | have | `results/forecast_search_test_per_vehicle.csv` |
| Related-work sources, read and checked | partly | literature check done once; full reading still to do before writing section 2 |

## Second dataset: checked 27 Dec 2026 (not yet downloaded or used)

Candidate: Vehicle Energy Dataset (VED), 383 cars in Ann Arbor (264 gasoline, 92 hybrid, 27 plug-in or electric), OBD-II loggers, 1 Hz, Apache-2.0 licence per its repository page. Files: `VED_DynamicData.7z` (weekly CSVs) and two Excel files of vehicle data. Source: its GitHub page and the VED paper (Oh et al., arXiv 1905.02081).

Seen on the repository page: fuel-related columns `MAF[g/sec]`, `Fuel Rate[L/hr]` and the short- and long-term fuel trims. The page does not say how the fuel rate is obtained (measured or estimated); that is in the paper and must be read before use.

What this means for the plan (not yet tested):
* **Fuel target:** comparable in principle; unit conversion from L/hr and the way the rate is derived must be checked first.
* **CO₂ target:** no CO₂ column was listed, so a CO₂ comparison would need a derived value from fuel. That is a different target from Stage I (which has measured CO₂) and must be labelled as such, or dropped.
* **Signals:** the Stage I models read 15 signals (including intake and barometric pressure and an engine temperature). VED lists fewer; a model trained on the common subset is a different model and must be pre-registered as one.
* **Hybrids:** 92 hybrids make direction 2 testable far better than the one hybrid in the Stage I test set.

Next paper step: download VED, read its fuel method in the paper, list the signals both datasets share, and write the direction 1 and 2 pre-registration entry **before** any model is fitted on it.
