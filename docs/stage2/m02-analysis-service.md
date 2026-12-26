# M2: Analysis service (trips, rates, mileage, events)

**Depends on:** M1. **Used by:** M3, M4, M6.

## Purpose

Take a validated log and produce everything *numeric* about it before any explanation or language is involved: trip boundaries, totals,
rates per distance, idle share, event segments, comparison with training peers. This is the single place where trip-level numbers are
computed, so M4 and M5 can only quote what M2 produced.

## Status

Pieces live inside `diagnose.analyze` (`_summary`, `_runs`, `_peak_events`, `_peer_finding`). This module extracts them into a small, separately tested service.

## Scope

In: cleaning via `data.prepare_upload_frame`, trip segmentation (gap over 60 s starts a trip, trips under 30 s dropped), distance by integrating speed,
totals in grams, g/km, idle seconds and share, hard acceleration and braking events, high-speed share, cold-start window, top-k peak events,
peer comparison against the training reference of the same vehicle class, comparison with measured values when the log has them.
Out: language, tips, severity (M4).

## Contract

```python
def summarise(trips: pd.DataFrame, series: pd.DataFrame, reference: dict, target: str) -> TripFacts
```

`TripFacts` is a dataclass serialisable to JSON:

| Field | Meaning |
|---|---|
| `trips[]` | `trip_id`, start, end, duration_s, distance_km, rows_used, rows_dropped |
| `totals` | `estimated_g`, `measured_g` (if present), `g_per_km`, `mean_rate_gs`, `p90_rate_gs` |
| `idle` | `seconds`, `share`, `estimated_g_while_idle` |
| `events` | `hard_accel[]`, `hard_brake[]`, each with start, duration, peak value |
| `speed` | `high_speed_share`, `mean_speed_kmh`, `stops_per_km` |
| `cold_start` | `seconds_in_window`, `extra_g_vs_warm` (null when not estimable) |
| `peaks[]` | start, duration_s, peak_gs, elapsed_s (drivers are attached by M3) |
| `peer` | class, `vs_peer_ratio` for the mean rate and for g/km, with the training mean and p90 used |
| `quality` | sampling interval, share of interpolated seconds, empty sensors, out-of-range counts |

All numbers are unrounded floats in the object; rounding happens only where a sentence is written (M4), and the number check in M5 accepts the rounded forms.

## Data

No persistence of its own: `TripFacts` becomes part of `reports.facts` (M6).

## Evaluation

| Check | Gate |
|---|---|
| Synthetic trips with known truth (idle 90 s of 600 s; five hard stops; a 70 s gap; a 20 s fragment) | idle share, event counts, trip count and dropped rows exactly as constructed |
| Distance by integration versus the dataset's own distance on 5 real trips | within 1 % |
| Totals: estimated grams versus measured grams on held-out vehicles | reported per vehicle (bias and MAE of the trip total); gate: absolute bias under 15 % on the two largest held-out trips |
| Determinism | same input twice gives identical JSON |

## Acceptance tests

`test_idle_share_known_trip`, `test_gap_creates_new_trip_and_short_fragment_dropped`, `test_event_counts_known_trip`,
`test_totals_equal_sum_of_estimates`, `test_missing_measured_columns_gives_nulls_not_errors`, `test_json_roundtrip`.

## Tasks

1. Extract summary, idle, events and peaks from `diagnose.py` into `fuelco2/facts.py` (1 day).
2. Add the synthetic-trip generator with known idle and event structure to `tests/` (0.5 day).
3. Totals-versus-measured evaluation on the held-out vehicles (0.5 day).
4. Make `diagnose.analyze` consume `TripFacts` (0.5 day).

## Risks

* Idle definition (speed under 3 km/h and engine speed under 1,100 rpm) is a Stage I constant; state it in the facts so it can be questioned.
* Trip totals depend on 1 Hz data; logs at other rates must be rejected or resampled in M8, never silently accepted.
