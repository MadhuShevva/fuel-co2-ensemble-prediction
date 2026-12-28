# M10: Column mapping (separate module, built last)

> **Status of the code (28 Dec 2026):** this module's code is not on `main`. It is kept, tested, on the branch `archive/stage2-full` (commit `b2a2d6e`). This file is the specification and the record of what was built and what was left open. Paths such as `src/fuelco2/...`, `backend/...`, `frontend/...`, `evals/...` and `make eval-mN` refer to that branch.

**Depends on:** M8 (validation), M6, M7. **Used by:** M9.

## Purpose

Real OBD logs rarely use the column names of the training data. This module lets a user map their file's columns to the signals the model needs, with suggestions, unit conversion and saved mappings per vehicle or logger, so that a file from another app can be used without editing.

## Status

Built (26 Dec 2026). Decision taken: separate module, built after the core app worked, so the core could be evaluated on clean data first. Gates met: unit conversions, swapped speed/RPM. Gates NOT met, reported as such: held-out name recall (71.4 % against 75 %), value-based fallback (speed 41 %, engine speed 82 % against 80 % for both), presets (1 of 3 apps tested). Usability study open. Details in [As built](#as-built) and `evals/REPORT.md`.

## Scope

In: suggestions by name similarity and alias lists, suggestions by value statistics (a column that ranges 0–250 and is mostly smooth looks like speed), user confirmation, unit conversion (mph to km/h, kPa to bar, °F to °C, L/100 km, g/s, mL/s), saved mappings, a library of presets for common apps (listed in the evaluation as the ones tested).
Out: automatic acceptance without user confirmation, learning from other users' files (privacy), proprietary binary formats.

## Contract

```
POST /api/v1/mappings/suggest   body: {"columns": [...], "sample_rows": [[...]]}  (header and at most 50 rows)
  -> {"suggestions": [{"signal": "speed", "column": "Vehicle Speed", "confidence": 0.93, "reason": "name match + value range", "unit_guess": "km/h"}], "unmapped_columns": [...], "missing_signals": [...]}
POST /api/v1/mappings            body: {"vehicle_id", "name", "mapping": {"speed": {"column": "...", "unit": "mph"}, ...}}  -> {mapping_id}
GET  /api/v1/vehicles/{id}/mappings
```

A mapping is applied during M8 stage 3 before validation. The `cleaning_log` records each conversion ("speed converted from mph to km/h").
Suggestions never auto-apply: the user sees a table (their column, our signal, unit, a preview of the first values) and confirms.

## Data

`column_mappings(id, owner_id, vehicle_id, name, mapping jsonb, created_at)` with row-level security `owner_id = auth.uid()`. Only column names and units are stored, never values.

## Evaluation

| Check | Gate |
|---|---|
| Alias matching on a labelled set of at least 150 real-world column names collected from public OBD logs and app exports (written before tuning, split into dev and test) | top-1 suggestion correct for at least 90 % of columns on the test half; precision of confidence above 0.8 is at least 97 % |
| Value-based fallback (names scrambled to c1, c2, ...) | speed and engine speed recovered in at least 80 % of files |
| Unit conversion | round-trip tests on every pair; the result against the original within 0.1 % |
| Wrong mapping safety | when two columns are swapped on purpose, validation or the report's data-quality finding flags it in at least 80 % of cases (speed versus RPM swapped is caught by range checks) |
| Presets | the three most common free OBD apps' exports (named once chosen and tested) import with zero manual steps |
| Usability | a new user maps an unfamiliar file in under 2 minutes (five people; report time) |

## Acceptance tests

`test_alias_matching_labelled_set`, `test_value_based_fallback`, `test_unit_conversions_roundtrip`, `test_saved_mapping_applies_in_upload`, `test_mapping_never_stores_values`, `test_swapped_columns_flagged`.

## Tasks

1. Alias lists and the labelled name set (1 day, mostly collecting).
2. Name and value-based suggester (1 day).
3. Unit conversions and their tests (0.5 day).
4. Endpoints and storage (0.5 day).
5. Mapping screen in M9 (1.5 days).
6. Presets for tested apps (0.5 day).

## Risks

* A confident wrong suggestion is worse than none: confirm-by-user is mandatory and the preview shows values.
* Units are guessed from ranges and can be ambiguous (kPa versus bar): ask when the guess is below 0.8 confidence.
* The labelled set is small and from public sources: say so in the evaluation and do not claim general coverage.

## As built

**Files.** `src/fuelco2/mapping.py` (suggester, units, validation, application), `ingest.py` (reads a saved mapping before name matching), `backend/fuelco2_api/{app,store,pgstore,pipeline}.py`, `backend/migrations/0003_column_mappings.sql`, `frontend/src/{lib/csvPeek.ts,components/ColumnMapper.tsx,pages/Upload.tsx}`, `evals/{m10_names.py,run_m10.py,data/m10_labelled_names.json}`.

**How it works.** The browser reads the header and up to 50 rows of the chosen file (nothing leaves the device at this point), sends them to `POST /mappings/suggest`, and shows the result. If every required signal is already found under the models' own names at 0.8 confidence or more, the file is uploaded as before. Otherwise the person sees a table (signal, their column, unit, first values, a status written as an icon, a word and a colour) and confirms once. The confirmed choice is saved for the vehicle (`POST /mappings`: names and units only; unknown keys, values and duplicate columns are refused) and the upload carries its `mapping_id`. Next time the saved choice can be picked and the header check is skipped. A failed upload for missing columns or swapped columns offers "Match the columns myself" with the same file still in the page.

**Suggester.** Names are read as tokens (each signal has a rule with needed words, vocabulary, forbidden words and a base confidence; extra words lower it), the unit in the header is read only when it is a known unit, then values are checked (a column named speed whose values contradict it is capped at 0.45 with a reason). A column with no usable name can be proposed from its values alone, never above 0.7. One column serves one signal and one signal one column. Below 0.8 the screen says "Please check" and shows the reason.

**Units.** Speed (km/h, mph, m/s, knots), pressure (kPa, bar, psi, hPa, mbar, Pa, inHg, mmHg), temperature (°C, °F, K), air flow (g/s, kg/h, lb/min, g/min), altitude (m, ft), acceleration (m/s², g, km/h per s), time (date and time, elapsed s or ms), fuel rate (g/s; mL/s, L/h, L/min, gal/h, gal/min using the density of the vehicle's fuel type). Each conversion is written to the `cleaning_log`.

**What the served model needs.** The catalog returned with every suggestion marks which signals the served CO2 model reads (`model_needs`, taken from the serving profile, not a copy). The three signals required to read a file (time, vehicle speed, engine speed) are not all the model needs: it reads 15 signals. The screen therefore treats all of them as needed and will not continue with one missing, instead of letting the analysis stop afterwards. A log with only speed and engine speed is still refused; a model that needs fewer signals is not part of this module (see ROADMAP).

**Deviations from the spec, with reasons.**
1. L/100 km is not an accepted fuel-rate unit: it is a consumption per distance, not a rate, and converting it needs the speed of the same row.
2. The swapped-columns gate is gated on speed and engine speed only (the case the spec names). Air flow with manifold pressure, and intake with ambient air temperature, have similar ranges, are not caught (0 % flagged, measured and reported).
3. The preset gate asks for the three most common free apps. Only Torque (Android) has real header names collected; Car Scanner and OBD Fusion are not built, because there are no real exports to test them against. The gate is reported as not met.
4. A swapped speed/RPM file now fails with `bad_numbers` (message says the columns look swapped) where it used to fail with `too_many_out_of_range`. No new error code was added.
5. `uploads.mapping_id` changed from text to uuid with a composite foreign key (`on delete set null (mapping_id)`), so a deleted mapping cannot leave a dangling id.
6. The suggest response gained `catalog` and `detected_app` (additive; the TypeScript client was regenerated).

**Evaluation protocol and its limits.** The labelled set (305 names, from 11 public sources) was written before the suggester and split by source into a tuning half (113 names) and a held-out half (192 names). The author had read every source before writing the aliases, so the held-out half is not blind; it is a check against new apps, not a blind test. The held-out half was run once (`evals/results/m10_first_test_run.json`, with the commit). Most names are not signals, so accuracy is reported next to recall of the names that are.
