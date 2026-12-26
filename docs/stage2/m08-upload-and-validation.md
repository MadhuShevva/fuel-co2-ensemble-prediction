# M8: Upload and validation

**Depends on:** M2 (schema and cleaning), M7 (vehicle). **Used by:** M6, M9, M10.

## Purpose

Accept a driving log from the user, decide quickly and in plain words whether it can be analysed, and clean it in a documented, reversible way. A bad file must never become a confident-looking report.

## Status

Library support exists (`schema.py`, `features.py`, cleaning inside the pipeline, `diagnose` data-quality findings). The upload front door, the plain-language problem list and the file-level limits are not written.

## Scope

In: CSV (comma, semicolon, tab), UTF-8 with or without BOM, decimal point or comma, header detection, unit checks, sampling-rate detection and resampling to 1 Hz, gap handling, range checks, duplicate-row check, size and row limits, a preview of what was understood, and a `problems[]` list.
Out: proprietary logger formats, binary CAN logs, OBD-II Bluetooth live capture (listed as extensions), column renaming by the user (M10, which plugs in before validation).

## Required and optional signals

Required for the fuel or CO₂ estimate: vehicle speed and at least the signals of the serving profile that the model needs; the rest are optional and lower the confidence (listed in the response as `missing_optional`). The profile is shown to the user as a checklist ("speed ✓, engine speed ✓, intake manifold pressure ✗ (estimate less precise)"). A file that lacks a required signal is refused with the list of what to add, or a link to the column-mapping step.

## Validation stages (in order, stop at the first failure)

| Stage | Check | Result |
|---|---|---|
| 1 File | size at most 25 MB, parses as delimited text, not an image or archive | `too_large`, `not_csv` |
| 2 Shape | at least 60 rows after cleaning (a minute), at most 200,000 | `too_few_rows`, `too_large` |
| 3 Columns | names match the schema (aliases, case, spaces), or `mapping_id` supplied | `missing_columns` with the list |
| 4 Types | numbers parse; decimal comma detected and converted; thousands separators rejected with a message | `bad_numbers` |
| 5 Time | timestamp or elapsed time present or inferred; sampling interval median within 0.9 to 1.1 s, else resampled to 1 s when the interval is between 0.1 and 5 s, otherwise refused | `bad_sampling_rate` |
| 6 Ranges | per-signal physical ranges (speed 0–250 km/h, engine speed 0–8000 rpm, and so on); values outside become missing and are counted; more than 1 % of rows out of range is a warning, more than 20 % an error | warning or `too_many_out_of_range` |
| 7 Gaps | gaps up to 3 s interpolated, longer gaps split the trip; missing share over 10 % warns | `data_missing` |
| 8 Scope | a rough check that the vehicle class and fuel type match the vehicle's record | warning only |

Everything done is returned as `cleaning_log[]` (what, how many rows, how) and shown in the report, so a user can see that 37 rows were interpolated.

## Contract

`POST /api/v1/vehicles/{id}/uploads` returns 202 with `upload_id`; `GET /uploads/{id}` returns
`{"status": "done|failed|...", "problems": [{"code", "severity": "error|warning", "message", "rows": [..], "fix": "..."}], "cleaning_log": [...], "preview": {"columns_understood": {...}, "rows": 1832, "duration_s": 1832}}`.
Messages are written for a driver, not an engineer ("Your file has no engine speed column. Add one called RPM, or use the column matcher.").

## Evaluation

| Check | Gate |
|---|---|
| Corpus of 40 broken files (made from the held-out trips by injecting faults: wrong delimiter, decimal commas, missing columns, text in numeric columns, duplicated header, 5 Hz, 0.2 Hz, huge gaps, zero speed throughout, constant sensor, negative speeds, Windows-1252 encoding, empty file, one row) | each is refused or repaired with the intended code, none crashes, none yields a report without a warning when it should have one |
| Repair fidelity | on files that are repaired (decimal comma, resampled 5 Hz to 1 Hz), the totals differ from the clean original by at most 2 % |
| Message quality | five non-technical readers (classmates) rate the messages 1–5 on "I know what to do"; mean at least 4 (small manual check; report scores) |
| Fuzzing | 1,000 random byte or cell corruptions: no unhandled exception, response time under 10 s |
| Security | CSV formula injection is not an issue (values never exported unescaped); a zip bomb or 25 MB single-cell file is refused; file names are never used as paths |
| Throughput | 200,000 rows validated in under 5 s |

## Acceptance tests

One test per row of the stage table, using small synthetic files, plus `test_corpus_expected_outcomes` that runs the 40-file corpus from a fixture folder against a table of expected codes.

## Tasks

1. `fuelco2/ingest.py`: parse, detect delimiter and decimal, normalise names via aliases (1 day).
2. Stage checks and `cleaning_log`, returning problems rather than raising (1 day).
3. Resampling and gap handling shared with the training pipeline so the model sees the same data (0.5 day).
4. Corpus generator script and the table of expected outcomes (1 day).
5. Plain-language message catalogue and the reader check (0.5 day).
6. Fuzz test (0.5 day).

## Risks

* Over-eager repair can hide real data problems: every repair is logged and shown; repairs beyond the table are refused.
* Units differ across loggers (mph, kPa versus bar): unit detection is a heuristic. The preview shows speed and one other signal as numbers with their units so the user can confirm, and the vehicle form can set the unit system.
* Users upload files from other vehicle types: the scope warning is shown, never a silent pass.
