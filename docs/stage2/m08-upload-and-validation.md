# M8: Upload and validation

> **Status of the code (28 Dec 2026):** this module's code is not on `main`. It is kept, tested, on the branch `archive/stage2-full` (commit `b2a2d6e`). This file is the specification and the record of what was built and what was left open. Paths such as `src/fuelco2/...`, `backend/...`, `frontend/...`, `evals/...` and `make eval-mN` refer to that branch.

**Depends on:** M2 (schema and cleaning), M7 (vehicle). **Used by:** M6, M9, M10.

## Purpose

Accept a driving log from the user, decide quickly and in plain words whether it can be analysed, and clean it in a documented, reversible way. A bad file must never become a confident-looking report.

## Status

**Built and evaluated** (see "As built" at the end and `evals/REPORT.md`). Everything in the stage table below is implemented in `src/fuelco2/ingest.py`; the fault corpus is `src/fuelco2/corpus.py`. Open: the five-reader message check (manual) and the stage 8 scope warning, which needs the vehicle's fuel type and so waits for the vehicle form in M9.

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

## As built (decisions and deviations, recorded so the gates stay honest)

* **No time information is refused, not guessed.** The spec said "present or inferred". A file with a clock column or an elapsed-seconds column is accepted (elapsed seconds give a `time_inferred` warning: no clock times, days cannot be told apart). A file with neither is refused as `missing_columns` ("date and time"), because its sampling rate cannot be known and any assumed rate would be a guess presented as data.
* **Required at the front door is still only time, vehicle speed and engine speed.** The other signals the served models need are checked in `pipeline.profile_check`, which lists them. The preview carries a checklist of every signal the models use so the user sees what is missing before the report.
* **Header names** are matched after removing case, spaces, punctuation and a bracketed unit, plus a short list of unambiguous aliases (`rpm`, `speed`, `timestamp`, `lat`, `lon`, `maf`, `map`, `iat` and similar). Units are converted only when the header states them (mph, m/s, psi, bar, hPa, mbar, Pa, degrees F) and each conversion raises a `units_converted` warning. A header with no unit is never converted. Everything else is the column matcher's job (M10).
* **Types.** Thousands separators (`1,234.5`) are refused with `bad_numbers`, because reading them silently turns them into missing values. A required column that is mostly not numbers is `bad_numbers`; stray text cells in other numeric columns become missing and are counted in a `non_numeric_cells` warning with the file row numbers (the header is row 1). Columns that are mostly text are dropped, so text from a file cannot travel into later stages.
* **Time.** Unreadable dates are refused; a few unreadable rows are dropped and logged; unsorted rows are sorted and logged; exact duplicate rows are removed and logged (and warned above 1 %). Median interval 0.9 to 1.1 s is accepted as 1 Hz; faster than that down to 0.1 s is averaged to whole seconds (`resampled`); slower up to 5 s is filled by straight lines (`resampled_slow`, with a warning that brief events can be missed); anything outside 0.1 to 5 s is `bad_sampling_rate`.
* **Ranges.** Values outside `config.PHYSICAL_LIMITS` (and negatives where the schema says so) become missing and are counted per signal: a warning above 1 % of rows, `signal_unusable` above 20 % for an optional signal, and `too_many_out_of_range` (refusal) above 20 % for speed or engine speed.
* **Gaps.** Up to 3 missing seconds are filled by straight lines (vectorised; only the missing seconds are added); longer holes are left, and a hole over 60 s splits the trip (`long_gap`, informational). More than 10 % of seconds missing raises `data_missing`.
* **Checks that a stuck or silent file cannot pass:** `no_movement` (speed never reaches 1 km/h), `constant_signal` as a refusal for speed or engine speed that never changes, and as a warning for air flow or manifold pressure that never changes (the only optional signals that must move when the engine does).
* **Four new error codes** (`bad_numbers`, `too_many_out_of_range`, `no_movement`, `constant_signal`, all HTTP 422) were added to the contract. A file of 5 Hz or 2 Hz that M6 refused is now repaired; the API test that expected the refusal was changed to use 20 Hz, and a new test covers the repair.
* **What is shown back is escaped.** Column names in messages go through `safe_text` (control characters removed, 60 characters, a leading `=`, `+`, `-` or `@` defused). A single line over 50,000 characters is refused. File names never reach the front door (`read_upload` takes bytes; the store keeps a hash of the name).
* **The 25 MB limit and the 200,000-row limit are not the same limit.** On the real files used here a full 24-column row is about 260 bytes, so 25 MB holds about 100,900 rows (about 28 hours); only a lean file (time, speed, engine speed and a few signals) can reach 200,000 rows. Both limits stay; the report states the first so that nobody assumes 200,000 full-layout rows fit.

## Results

`make eval-m8` on three real held-out vehicles (Malibu 2019, Micra 2019, Jetta 2016), 45 kinds of damage, 135 files: all behave as intended; repairs that must not change the trip change the model's CO2 total by at most 1.33 % (gate 2 %); 1,000 random corruptions raise nothing but `IngestError`, the slowest read taking 0.08 s; 200,000 lean rows validate in 0.5 s. Not gated, measured: a log with one reading every 5 s moves the CO2 total by 0.2 % to 9.7 %, a stuck air-flow sensor by 0.9 % to 51.5 % (so its warning says the estimate can be far off), a two-minute hole by 8 % to 15 % because those seconds are absent. The message check with five readers is open; `evals/results/m8_message_sheet.md` is the sheet.

