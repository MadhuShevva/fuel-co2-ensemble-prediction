# M4: Diagnosis (findings and tips)

**Depends on:** M2, M3. **Used by:** M5, M6, M9.

## Purpose

Turn the numbers of M2 and the attributions of M3 into a short, ranked list of findings, each with a one-line title, a detail
sentence with its evidence, a severity and, where useful, a general tip. "Diagnosis" means *what stands out about this trip*, never a fault diagnosis of the vehicle.

## Status

`diagnose.py` implements peer comparison, idling, aggressive driving, cold start, speed, cause-group finding, measured-versus-model finding and data-quality findings, plus tone (`praise`, `mixed`, `concern`) and headline. It runs on the real Volt drive and on the synthetic fixture. Unit tests for the report structure, JSON safety and SHAP additivity exist; per-finding tests on synthetic trips are to write.

## Scope

In: rule-based findings with documented thresholds, severity (high, medium, low, info), vetted tips, data warnings, headline and tone.
Out: fault codes, mechanical advice, anything that sounds like a repair instruction, any tip not in the vetted list.

## Contract

Finding object (part of `reports.facts.findings[]`):

```json
{"id": "idling", "severity": "high", "title": "Idling took 18% of the trip",
 "detail": "The engine idled for 96 s and used an estimated 41 g of CO2 doing so.",
 "evidence": {"idle_share": 0.18, "idle_seconds": 96, "estimated_g": 41.0},
 "tip": "Switch the engine off if you will be stopped for more than about a minute."}
```

Rules: `id` is from a fixed list; every number in `title`/`detail` also appears in `evidence`; a tip comes only from `TIPS` in the code; the list is
sorted by severity then by impact in grams. Thresholds live in `config.py` and are echoed in `facts.thresholds` so they can be questioned.

## Thresholds (as implemented in `diagnose.py`; to be reviewed with the guide)

| Finding | Low | Medium | High |
|---|---|---|---|
| Idling (share of seconds idle) | 8 % | 15 % | 30 % |
| Hard acceleration (share of seconds) | 2 % (or 3 or more events) | 4 % | 8 % |
| Versus peers (trip rate divided by the class mean) | below 0.9 is reported as good | 1.10 | 1.30 |
| Cold start (warm-up rate over the rest of the trip) | 1.15 | 1.30 | none |
| High speed | share of time above 90 km/h of at least 10 %, always `low` | | |
| Excess emission against measurement | | 20 s windows 25 % above what driving explains | share of trip 15 % or more |
| Data | | missing share above 10 %, out-of-range above 1 % of rows, rows lost above 20 % | sampling interval not 1 s |

Task 1 below moves these constants into `config.py` and echoes them in `facts.thresholds`.

## Evaluation

| Check | Gate |
|---|---|
| Synthetic trips with injected behaviour (idle, hard stops, cold start, speed, gaps) | each injected behaviour yields its finding with the right severity; a clean trip yields none above `info` |
| Evidence integrity | every number in every sentence appears in `evidence` (automated) |
| Tip whitelist | every tip string is in `TIPS` |
| Held-out real trips | findings reported for all 14 held-out trips; a person reads them and marks "plausible / not plausible"; target at least 90 % plausible (small manual check, reported with the disagreements) |
| Stability | adding 5 % random dropout of rows changes no finding's severity by more than one level on 10 sample trips |
| Language | no sentence contains "fault", "defect", "broken", "failure"; automated lint |

## Acceptance tests

`test_each_injected_behaviour_is_found`, `test_clean_trip_has_no_high_findings`, `test_evidence_numbers_match_text`, `test_tips_are_whitelisted`,
`test_no_fault_language`, `test_findings_sorted_by_severity`, `test_praise_tone_for_efficient_trip`.

## Tasks

1. Move thresholds to `config.py` and echo them in the facts (0.5 day).
2. Synthetic generator with injected behaviours (shared with M2) and the tests above (1 day).
3. Evidence-versus-text lint (0.5 day).
4. Manual plausibility review on the held-out trips; record results in `evals/` (0.5 day).

## Risks

* Thresholds are judgement, not science: present them as defaults and let the guide challenge them.
* A "praise" tone must not hide a data problem: data warnings are always shown.
