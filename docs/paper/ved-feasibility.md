# VED as the second dataset: feasibility audit (28 Dec 2026)

**Status: not feasible for the planned check (S3). No model was fitted on VED.** This note was written from signal counts only (`scripts/audit_ved.py`, output in `results/paper/ved_audit_output.txt`).

## What was planned

`stage1-benchmark-prereg.md`, S3: fuel target only, using the signals both datasets share, VED vehicles held out.

## What the audit found

* VED has 22,436,808 rows, 384 vehicle ids and 32,552 trips. Rows are not 1 Hz: the gap between rows is 0.1 s at the 10th percentile, 0.6 s at the median and 1.4 s at the 90th.
* **A Fuel Rate value exists for 4.0 % of rows, from only 13 vehicles (12 plug-in hybrids and one conventional car).** Gasoline cars and ordinary hybrids, which are 357 of the vehicles, have none.
* The VED paper says fuel use is "mostly computed, not measured" for those vehicles: from mass air flow (MAF) and fuel trims, or from absolute load and RPM when MAF is missing, at a fixed air-fuel ratio of 14.08 (our summary of the paper's Algorithm 1, read through a fetch tool, not the PDF itself).
* The 13 vehicles that do report fuel have **no MAF and no absolute load** in their rows (0 rows have Fuel Rate and MAF together). Their inputs would be speed, RPM and outside temperature only. Fuel rate is zero in 10 %–98 % of their rows (electric driving).

## Why each route fails

| Route | Problem |
|---|---|
| Use the 13 reported-fuel vehicles | 12 of 13 are plug-in hybrids that run on battery much of the time, a different problem from ours (Class I and II conventional and hybrid cars). They have no air-flow signals, which carry 60 %–70 % of the importance in our models. Thirteen vehicles are fewer than our 25. |
| Compute fuel for gasoline cars from MAF and trims, then predict it | The target is then a near-linear function of an input signal. Linear models would win by construction, so the result would say nothing about ensembles. We do not run it as evidence. |
| Drop MAF from the inputs and predict computed fuel | Possible, but it is a different task from the one in the paper (our best features are the air-flow ones), and the target is still a calculation from signals the model no longer sees, with an assumed air-fuel ratio. It would need its own question and pre-registration. |

## Other candidates

A web search found no public second-by-second dataset with measured fuel or CO2 for many vehicles. The ones found cover one to three vehicles (a University of Alberta fleet set, a heavy-truck PEMS set) or are per-vehicle summaries (EU OBFCM). None allows a held-out-vehicle benchmark of the kind used here.

## Decision

S3 is closed as "not feasible with public data found". The paper says so in its limitations. The remaining ways to test the result are inside the Stage I data (more repeats of the vehicle split, a learning curve over the number of training vehicles, tuned versus fixed settings), each with its own dated pre-registration entry before it runs.
