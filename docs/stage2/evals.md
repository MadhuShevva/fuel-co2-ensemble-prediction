# Evaluation framework

> **Status of the code (28 Dec 2026):** this module's code is not on `main`. It is kept, tested, on the branch `archive/stage2-full` (commit `b2a2d6e`). This file is the specification and the record of what was built and what was left open. Paths such as `src/fuelco2/...`, `backend/...`, `frontend/...`, `evals/...` and `make eval-mN` refer to that branch.

Every module has gates that are written before the module is built. `make eval` runs them and writes `evals/REPORT.md`; CI fails when a gate is missed. A gate that cannot be met is either fixed or recorded as an explained exception in the report. We do not move a gate after seeing a result.

## Principles

1. Gates are set in the specs first (this folder), with the number and the data they run on.
2. Held-out data is touched once per decision. Model selection uses grouped cross-validation inside training data only; test splits are scored once (the Stage I protocol).
3. Report intervals, not single numbers, for anything estimated from data (bootstrap by trip or by vehicle).
4. Manual checks (plausibility, correctness, usability) are small, so they are reported with n and the disagreements, never as precise percentages.
5. Everything is seeded and reproducible; the same command gives the same report.
6. Failures are reported. The report has a "known failures" section that lists failed or excepted gates and why.

## Layout

```
evals/
  REPORT.md                 generated; one section per module with gate, value, status
  run_all.py                runs the module evals, writes REPORT.md and JSON
  fixtures/                 small trips (the 14 held-out trips as test fixtures, synthetic trips, the 40-file broken corpus)
  chat_questions.jsonl      the question set for M5
  labelled_columns.csv      the column-name set for M10
  manual/                   scoring sheets (correctness, plausibility, usability) as CSV
  results/                  JSON from each run
Makefile                    eval, eval-fast (unit-sized), eval-full (full data, local only)
```

## Gates by module (summary; details in each module file)

| Module | Primary gates |
|---|---|
| M1 model serving | held-out R² of the served bundles equals the Stage I numbers within 1e-6; load time under 2 s; manifest hash matches; the Volt hybrid case flagged as persistence-better |
| M2 analysis service | totals equal the library result exactly; recomputed trip sums match to 1e-9; 14 held-out trips produce reports; time for a 60-minute log under 3 s |
| M3 explanations | SHAP additivity error under 1e-6; every feature has a plain name and a group; LIME agreement reported with its definition; no raw feature names in any output |
| M4 diagnosis | each injected behaviour found; evidence numbers match text; no fault language; at least 90 % plausible on the held-out trips (manual) |
| M5 chatbot | zero ungrounded numbers delivered; refusal recall at least 95 %, false refusal at most 5 %; correctness mean at least 1.6 (model) and 1.3 (rules); fallback rate under 25 % |
| M6 backend | every endpoint has success and failure tests; isolation tests pass; p95 pipeline time under 30 s |
| M7 accounts | RLS on every table; cross-user tests pass; deletion complete |
| M8 upload | 40-file corpus outcomes match; repairs within 2 % of the clean totals; fuzzing clean |
| M9 frontend | e2e main path passes; no serious accessibility issues; Lighthouse performance at least 85; numbers on screen equal the API |
| M10 mapping | top-1 at least 90 % on the labelled test half; unit round trips within 0.1 % |
| M11 deploy | clone to running app in under 10 minutes; gitleaks clean; `make eval` reproducible |

## Report format

Each section of `evals/REPORT.md` has: module, date, git commit, data hash, a table (gate, threshold, measured value with interval, status), the list of exceptions, and the commands that reproduced it. The README links the latest report, and release tags attach it.

## Manual evaluation protocol

* Two readers (team members) score independently on a 0 to 2 scale with a written rubric; disagreements are listed and resolved by discussion, and the agreement rate is reported.
* The rubric for chat answers: 2 = every statement is supported by the facts and answers the question; 1 = correct but incomplete or vague; 0 = any wrong statement or unsupported claim.
* For findings plausibility: "would an experienced driver find this a fair remark about this trip?" yes / partly / no.
* Usability sessions: five people, think-aloud for the main task, time and errors noted, changes made afterwards listed.

## What is not claimed

* Accuracy numbers apply to the public dataset's vehicles (27 vehicles, one region, one logging setup). The app says so.
* The model has seen petrol cars of three classes only; other vehicle types get a warning.
* Estimates are modelled values; the app is not a fuel-consumption measurement device.
