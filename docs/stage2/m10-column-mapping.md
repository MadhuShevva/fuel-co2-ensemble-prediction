# M10: Column mapping (separate module, built last)

**Depends on:** M8 (validation), M6, M7. **Used by:** M9.

## Purpose

Real OBD logs rarely use the column names of the training data. This module lets a user map their file's columns to the signals the model needs, with suggestions, unit conversion and saved mappings per vehicle or logger, so that a file from another app can be used without editing.

## Status

Not started. Decision taken: separate module, built after the core app works, so the core can be evaluated on clean data first. The upload contract already accepts an optional `mapping_id` so the module plugs in without changes to M6.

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
