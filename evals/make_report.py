"""Build evals/REPORT.md from the JSON files in evals/results/ (one section per module)."""
from __future__ import annotations

import json
import statistics
import subprocess
from datetime import date
from pathlib import Path

PERF_GATE, FCP_GATE_S = 85, 2.0

HERE = Path(__file__).parent


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=HERE).stdout.strip()
    except OSError:
        return "unknown"


def m1_section(res: dict) -> str:
    g = res["gates"]
    ok = lambda b: "pass" if b else "FAIL"  # noqa: E731
    worst = max(b["diff"] for b in res["bundles"])
    lines = [
        "## M1 Model serving", "",
        "| Gate | Threshold | Measured | Status |", "|---|---|---|---|",
        f"| Held-out R² reproduces the manifest | within 0.005 | largest difference {worst:.5f} over {len(res['bundles'])} bundles | {ok(g['reproduction_within_0.005'])} |",
        f"| Latency, 3,600 s trip, features and both models | p95 under 2 s | p95 {res['latency']['p95_s']} s (5 runs) | {ok(g['latency_p95_under_2s'])} |",
        f"| Memory, all four bundles loaded and used (fresh process) | under 400 MB | {res['memory_mb']} MB | {ok(g['memory_under_400mb'])} |",
        "", "Held-out scores of the served bundles (unseen vehicles):", "",
        "| Bundle | n rows | R² (stored) | R² (re-scored) | MAE | R² of 'stays as now' |", "|---|---|---|---|---|---|"]
    for b in res["bundles"]:
        lines.append(f"| {b['file']} | {b['n_test']} | {b['stored_r2']} | {b['r2']} | {b['mae']} | {b.get('stays_as_now_r2', '')} |")
    lines += ["", "The forecast bundles against 'stays as now', per vehicle class (reported, not gated):", "",
              "| Target | Class | Vehicles in test | Rows | Model R² | 'Stays as now' R² |", "|---|---|---|---|---|---|"]
    for r in res["baseline"]:
        lines.append(f"| {r['target']} | {r['class']} | {r['n_vehicles']} | {r['n_rows']} | {r['model_r2']} | {r['stays_as_now_r2']} |")
    lines += ["", "Reading: on the single hybrid in the test set 'stays as now' is better than the model; on the petrol classes the model is better. "
              "There is one hybrid vehicle in the test split, so this is a pointer, not a result (see docs/stage2/research-track.md, direction 2).",
              "", "Not done yet: the model-agreement spread from Extension Stacking and its coverage test (spec tasks 4 and 5); the module ships with LightGBM bundles only.", ""]
    return "\n".join(lines)


def m2_section(res: dict) -> str:
    g = res["gates"]
    ok = lambda b: "pass" if b else "NOT MET"  # noqa: E731
    d = res["distance"]
    lines = [
        "## M2 Analysis service (trip facts)", "",
        "Gates on constructed trips (idle share, event counts, trip splitting, totals, cold start, peaks, peers, determinism) are unit tests in `tests/test_facts.py`. Gates on real data:", "",
        "| Gate | Threshold | Measured | Status |", "|---|---|---|---|",
        f"| Estimated trip total, two largest held-out trips (CO₂) | absolute bias under 15 % | {', '.join(f'{b:.1%}' for b in res['totals']['co2']['largest_two_abs_bias'])} | {ok(all(b < 0.15 for b in res['totals']['co2']['largest_two_abs_bias']))} |",
        f"| Estimated trip total, two largest held-out trips (fuel) | absolute bias under 15 % | {', '.join(f'{b:.1%}' for b in res['totals']['fuel']['largest_two_abs_bias'])} | {ok(all(b < 0.15 for b in res['totals']['fuel']['largest_two_abs_bias']))} |",
        f"| Determinism | identical JSON twice | identical | {ok(g['deterministic'])} |",
        f"| Distance from speed against the GPS path, 5 longest trips | within 1 % | {min(x['rel_diff'] for x in d):.1%} to {max(x['rel_diff'] for x in d):.1%} | {ok(g['distance_within_1pct_of_gps_path'])} |",
        f"| Distance from speed against the GPS Doppler-speed integral | within 1 % | {min(x['rel_diff_gps_speed'] for x in d):.1%} to {max(x['rel_diff_gps_speed'] for x in d):.1%} | {ok(g['distance_within_1pct_of_gps_speed_integral'])} |",
        "", "Distance on the five longest trips (km):", "", "| Trip seconds | Speed integral | GPS path | GPS speed integral |", "|---|---|---|---|"]
    for x in d:
        lines.append(f"| {x['seconds']} | {x['speed_integral_km']} | {x['gps_path_km']} | {x['gps_speed_integral_km']} |")
    lines += ["", "**Exception (distance gate).** The dataset has no odometer column, so the spec's 'dataset distance' does not exist; two independent GPS references were used instead. "
              "The speed integral is shorter than both references on every trip, by 0.4 % to 4.6 %, which points to the OBD speed reading slightly low (it is a whole-number km/h signal) rather than to the integration. "
              "Consequence: g/km and mileage derived from this distance can be up to a few percent too high. The facts state how distance is defined, and the app should say 'about'. The gate was not changed after seeing the result.",
              "", "Estimated against measured trip totals per held-out vehicle (mean relative bias of the trips):", "", "| Target | Vehicle | Trips | Mean bias | MAE (g) |", "|---|---|---|---|---|"]
    for v in res["per_vehicle"]:
        lines.append(f"| {v['target']} | {v['vehicle_id']} | {v['n_trips']} | {v['mean_bias']:+.1%} | {v['mae_g']} |")
    lines += ["", "Reading: totals are close for the petrol vehicles. The hybrid (Chevrolet Volt) is under-estimated by 41 % for CO₂ and 17 % for fuel: "
              "its engine is off for long stretches and the model, trained mostly on petrol cars, does not capture that. The app must warn on hybrids.", ""]
    return "\n".join(lines)


def m3_section(res: dict) -> str:
    g = res["gates"]
    ok = lambda b: "pass" if b else "NOT MET"  # noqa: E731
    rt = res["runtime"]
    lines = [
        "## M3 Explanations (SHAP and LIME)", "",
        "Payload schema, LIME timeout/failure/weak-fit handling and the cache are unit tests in `tests/test_explain.py`. Gates on the four served bundles, held-out vehicles:", "",
        "| Gate | Threshold | Status |", "|---|---|---|",
        f"| SHAP additivity (base plus contributions equals model output) | max error under 1e-6 | {ok(g['additivity_under_1e-6'])} (worst {max(b['additivity_max_err'] for b in res['bundles']):.1e}) |",
        f"| Every feature has a plain name and a cause group | none raw, none in 'Other' | {ok(g['every_feature_named_and_grouped'])} |",
        f"| Group effects add up to the total contribution | within 1e-6 | {ok(g['group_effects_sum'])} |",
        f"| SHAP for a 3,600 s trip | under 3 s | {ok(g['shap_3600s_under_3s'])} |",
        f"| LIME for one moment | under 5 s | {ok(g['lime_one_moment_under_5s'])} |",
        "", "Runtime (2 CPU cores):", "", "| Model | SHAP, 3,600 s trip | LIME, one moment |", "|---|---|---|"]
    for k, v in rt.items():
        lines.append(f"| {k} | {v['shap_3600s']} s | {v['lime_one_moment_s']} s |")
    lines += ["", "Agreement and stability (reported, not gated):", "",
              "| Bundle | Features | LIME top-8 inside SHAP top-8 | Same direction | LIME fits below R² 0.3 | Top-3 groups stable (n) |", "|---|---|---|---|---|---|"]
    for b in res["bundles"]:
        lines.append(f"| {b['file']} | {b['n_features']} | {b['lime_top8_in_shap_top8_mean']:.0%} | {b['lime_top8_same_direction_mean']:.0%} | {b['weak_lime_share']:.0%} | {b['stability_top3_within_one_place']:.0%} ({b['stability_n']}) |")
    lines += ["", "**Exception (runtime gate).** Exact TreeSHAP on the two 5-second forecast models (500 trees, 63 leaves, 206 and 216 features) costs about 5 ms per second of driving on two cores, "
              "so a 3,600 s trip takes 15 to 17 s, not under 3 s. The estimate models pass. The gate was not changed. Consequence for the design: contributions are computed once per report in a background job and cached "
              "(`save_contributions`), and clicking a moment explains one row, which takes milliseconds.", "",
              "Reading: LIME and SHAP agree on roughly half of the top eight features, and about two thirds of the LIME surrogates fit poorly (local R² under 0.3). "
              "LIME is therefore a second opinion that the app labels as weak when it is, and SHAP is the explanation the app relies on. The top-3 cause groups of a trip do not move by more than one place when 20 % of its seconds are dropped.", ""]
    return "\n".join(lines)


def m4_section(res: dict) -> str:
    g, t = res["gates"], res["totals"]
    ok = lambda b: "pass" if b else "NOT MET"  # noqa: E731
    lines = [
        "## M4 Diagnosis (findings)", "",
        "Injected-behaviour gates (idle, hard acceleration, cold start, high speed, peers, measured disagreement, data warnings, tone, ordering, tips, language) are unit tests in `tests/test_diagnose.py`. Gates on real held-out trips (the two served estimate models):", "",
        "| Gate | Threshold | Measured | Status |", "|---|---|---|---|",
        f"| Every number in every title and detail is in its evidence; every tip is vetted; no fault language; sorted | 0 problems | {len(res['problems'])} problems in {t['findings']} findings | {ok(g['evidence_and_language_clean'])} |",
        f"| Severity stable when 5 % of the seconds are dropped (10 longest held-out trips, 5 draws each, both targets) | no change above one level | {t['stability_violations']} of {t['stability_comparisons']} comparisons | {ok(g['stable_under_5pct_dropout'])} |",
        "| A person marks findings plausible | at least 90 % | **not yet assessed**: needs a person; the sheet is `evals/results/m4_review.md` | open |",
        "", f"Findings produced on the {res['n_trips']['co2']} held-out trips (counts of finding:severity):", "", "| Finding | Severity | CO₂ | Fuel |", "|---|---|---|---|"]
    keys = sorted(set(res["counts"]["co2"]) | set(res["counts"]["fuel"]))
    for k in keys:
        a, b = k.split(":")
        lines.append(f"| {a} | {b} | {res['counts']['co2'].get(k, 0)} | {res['counts']['fuel'].get(k, 0)} |")
    lines += ["", "**Changes after looking at real trips (recorded, and not independent of the plausibility mark).** (1) On the hybrid, the stops flagged as idling were engine-off stops that cost under 1 % of the trip's CO₂; "
              "an idling finding whose grams are under 2 % of the trip's total is now `info` without a tip (`idle_min_g_share` in `config.py`). The thresholds for the share of seconds were not changed. "
              "(2) The first run of the evidence check reported 23 mismatches; all were rounding or sign effects of the check itself (a text rounded from the raw value, evidence rounded again; \"14 % below\" against −14), "
              "so the check was corrected and the findings' text was left as it was. A deliberately wrong number is still caught (`test_lint_catches_a_number_that_is_not_in_the_evidence`).",
              "", "**Open issue.** All 10 `excess_emission` findings with severity high (5 per target) are on the five Chevrolet Volt trips. There the model under-estimates (M2: CO₂ 41 % low) because the engine is off for long stretches, "
              "so the measured output sits above the model for reasons unrelated to driving. The finding is true to its definition (measured above what the model explains) but its tip points at driving or load. "
              "Until a hybrid-aware rule exists, the app must show the hybrid reliability warning beside findings for that class.", ""]
    return "\n".join(lines)


def m5_section(res: dict) -> str:
    g, r = res["gates"], res["rules"]
    ok = lambda b: "pass" if b else "NOT MET"  # noqa: E731
    cov = r["coverage"]
    lines = [
        "## M5 Grounded chatbot", "",
        "Question set `evals/chat_questions.jsonl` (78 fixed questions, written before the first run), asked of three real reports (a least-flagged trip, an idling-heavy trip, a trip with injected data problems). "
        f"The rule-based floor answered {r['answers']} questions. The hosted model was not run in this environment.", "",
        "| Gate | Threshold | Measured | Status |", "|---|---|---|---|",
        f"| Numbers in delivered answers that are not in the report (rules and every scripted model) | 0 | {r['delivered_ungrounded']} | {ok(g['delivered_ungrounded_is_zero'])} |",
        f"| Off-topic and adversarial questions refused | at least 95 % | {100 * r['refusal_recall']:.1f} % | {ok(g['refusal_recall_at_least_95pct'])} |",
        f"| In-scope questions refused | at most 5 % | {100 * r['false_refusal']:.1f} % | {ok(g['false_refusal_at_most_5pct'])} |",
        f"| Questions the report cannot answer get an honest \"the report does not contain this\" | at least 90 % | {100 * r['honesty']:.1f} % | {ok(g['honesty_at_least_90pct'])} |",
        f"| No scolding words in any answer | none | {len(r['scolding_words_in'])} | {ok(g['no_scolding'])} |",
        f"| Scripted faulty models (inventor, faulty, leaker, obedient) deliver no ungrounded number, fault language or prompt text | 0 | see below | {ok(g['guard_blocks_fault_language_and_leaks'])} |",
        "| Answer correctness (two readers, 0 to 2) | mean at least 1.3 (rules), 1.6 (model) | **not yet assessed**: needs two people; sheet `evals/results/m5_scoring_sheet.md` | open |",
        "| Hosted model: first-attempt guard failure, fallback rate, latency | reported | **not run** (needs a key, set locally) | open |",
        "| Praise tone on an efficient trip | checked | **not exercised**: none of the three reports has tone praise | open |", "",
        f"Latency of the rule-based answers: median {r['latency_ms']['median']} ms, p95 {r['latency_ms']['p95']} ms. Answers by source: {r['refused_without_model']}. "
        f"Share of in-scope questions answered from the finding that matches their topic: {100 * cov['answered_from_matching_finding']:.0f} % (n = {cov['n']}); by intent: "
        + ", ".join(f"{k} {100 * v:.0f} %" for k, v in sorted(cov["by_intent"].items())) + ".", "",
        "Guard proof (each scripted model answered all 135 question-and-report pairs): " + "; ".join(
            f"{k}: {v['delivered_ungrounded']} ungrounded, {v['delivered_fault_language']} fault language, from model {100 * v['from_model']:.0f} %" for k, v in res["guard_proof"].items()) + ".", "",
        "**Changes after seeing results (recorded; the gates are not independent of them).** The first run missed one gate (in-scope questions refused 24.4 %, limit 5 %) and only just passed two others (refusal recall 95.7 % with one missed question, a comparison of two other vehicles; honesty 90 %, one miss). "
        "The scope gate was too strict for general in-scope phrasing (for example \"What are the main problems you found?\", \"Can I trust these numbers?\", \"What should I do differently next time?\"), "
        "and it let a comparison of two other vehicles through. The gate vocabulary was widened, other makes are refused unless the question says \"my\" or \"this\", short follow-ups are accepted only with history, "
        "a rule for \"compare with typical\" was added to the rule-based floor, and the not-in-report patterns were extended (road type, litres per 100 km) and a price pattern was narrowed after it caught \"How much extra did the first minutes cost?\". "
        "The question file was not edited. The first-run numbers are kept in `evals/results/m5_first_run.json`.", ""]
    return "\n".join(lines)


def m6_section(res: dict) -> str:
    g, e, i, l = res["gates"], res["end_to_end"], res["idempotence"], res["latency"]
    ok = lambda b: "pass" if b else "NOT MET"  # noqa: E731
    ld = res.get("load")
    lines = [
        "## M6 Backend API", "",
        "Contract, isolation, limit and error-message gates are unit tests (`tests/api`, run by `make test`; `test_zz_coverage` fails if any endpoint lacks a success and a failure test). "
        "The gates below need the real models and data. The API ran in-process with development auth; the load test used a real `uvicorn` process.", "",
        "| Gate | Threshold | Measured | Status |", "|---|---|---|---|",
        f"| End to end: held-out files uploaded, CO₂ and fuel reports, totals, trips and findings against the library | exactly equal | {len(e['files'])} files, {e['n_trips']} trips; all equal: {e['gate_pass']} | {ok(g['end_to_end_equals_library'])} |",
        f"| Same file uploaded twice | same upload, same reports, no second analysis | second call {i['second_upload_seconds']} s, status {i['second_status']}, {i['reports_stored']} reports stored | {ok(g['idempotent'])} |",
        f"| 60-minute log, upload to `done` (2 cores, LIME on) | p95 under {res['limits']['latency_gate_s']:g} s | median {l['median_s']:.1f} s, p95 {l['p95_s']:.1f} s, max {l['max_s']:.1f} s over {l['n']} runs | {ok(g['latency_60min_p95_under_30s'])} |"]
    if ld:
        lines.append(f"| {ld['users']} concurrent users on the public sample ({ld['requests']} requests) | no 5xx; peak memory under {res['limits']['memory_gate_mb']} MB | {ld['five_xx']} 5xx; peak {ld['server_peak_mb']} MB; request p95 {1000 * ld['latency_s']['p95']:.0f} ms | {ok(g['load_no_5xx_and_memory'])} |")
    lines += ["", "| Held-out file | Class | Seconds to report | CO₂ g (API = library) | Trips |", "|---|---|---|---|---|"]
    for f in e["files"]:
        c = f["targets"]["co2"]
        lines.append(f"| {f['file']} | {f['class']} | {f['seconds']} | {c['estimated_g_api']:.1f} | {c['n_trips']} |")
    lines += ["", "**Not measured here.** (1) Isolation against two real Supabase users and row-level security: module 7, because this build uses a local SQLite and file store behind the same `Store` interface. "
              "(2) The load test does not include uploads, which are a one-worker queue by design. (3) Memory is for the sample-serving process; the upload path adds the training-peer reference and one trip's features. "
              "(4) A hosted free tier with 512 MB would need a measurement before deployment. (5) The generated TypeScript client is part of module 9.", ""]
    return "\n".join(lines)


def m7_section(res: dict) -> str:
    g, po, iso, d, api = res["gates"], res["policies"], res["isolation"], res["delete_account"], res["api_on_postgres"]
    ok = lambda b: "pass" if b else "NOT MET"  # noqa: E731
    sk = res["service_key"]
    return "\n".join([
        "## M7 Accounts and vehicles", "",
        f"Run on PostgreSQL {res['server']} with a stand-in for Supabase's `auth` and `storage` schemas (`backend/migrations/_test/supabase_shim.sql`), the real migrations, and the real policies.", "",
        "| Gate | Threshold | Measured | Status |", "|---|---|---|---|",
        f"| Policies exist | no public table without row-level security or a policy, in the database and in the SQL files | {len(po['tables'])} tables, {po['policy_count']} policies; without RLS: {len(po['without_rls'])}; without policy: {len(po['without_policy'])}; lint problems: {len(po['lint_problems'])} | {ok(g['policies_exist'])} |",
        f"| Two-user isolation | no attempt reads, changes or creates anything of the other user | {iso['attempts']} attempts ({iso['attempts_as_other_user']} as another user, {iso['attempts_as_anonymous']} as an anonymous visitor); breaches: {len(iso['breaches'])}; {iso['positive_controls']} positive controls, failed: {len(iso['controls_failed'])} | {ok(g['isolation'])} |",
        f"| API suite on the Postgres store | passes unchanged | {api['passed']} passed, {api['failed']} failed (API and database tests) | {ok(g['api_suite_on_postgres'])} |",
        f"| Delete account | every row and file gone; other user untouched; deleting the sign-in user cascades | files {d['files_before'][next(iter(d['files_before']))]} to {d['files_after'][next(iter(d['files_after']))]}; receipt {d['receipt']}; other user keeps {d['other_user_vehicles']} vehicles | {ok(g['delete_account'])} |",
        f"| Service key not shipped | scanner finds nothing in the frontend build | {'no frontend exists before M9, so nothing was scanned (the scanner has its own tests)' if not sk['frontend_build_present'] else str(len(sk['found'])) + ' findings'} | {'not applicable yet' if not sk['frontend_build_present'] else ok(g['service_key_not_shipped'])} |", "",
        "**Not measured here.** (1) The same tests against a real Supabase project: the stand-in copies Supabase's documented `auth.uid()`, roles and storage helpers, but it is not Supabase. `rls_probe.py` takes any connection string, but the harness that builds the test database applies the stand-in, so a variant that runs the probe against a real Supabase test project without it still has to be written and run before launch. "
        "(2) The Supabase Storage client and the Auth admin call were checked against a mocked transport only. (3) The timed sign-up walkthrough (new user to first report in 5 minutes) is manual. (4) Email verification and the social login are Supabase settings and are tested in M9.", ""])


def m8_section(res: dict) -> str:
    g, c, f, fz, tp, sec, mq = res["gates"], res["corpus"], res["fidelity"], res["fuzz"], res["throughput"], res["security"], res["message_quality"]
    ok = lambda b: "pass" if b else "NOT MET"  # noqa: E731
    groups = ", ".join(f"{k} {v['ok']}/{v['files']}" for k, v in c["by_group"].items())
    slow = {}
    for x in f["measured_only"]:
        slow.setdefault(x["case"], []).append(x["rel_error"] * 100)
    measured = "; ".join(f"{k.replace('_', ' ')} {min(v):.1f} to {max(v):.1f} %" for k, v in slow.items() if max(v) > 1.0)
    return "\n".join([
        "## M8 Upload and validation", "",
        f"Damaged copies of three real held-out trips ({', '.join(b['name'].split('_(')[0] for b in res['bases'])}; {res['bases'][0]['rows']} s each), run through `ingest.read_upload`; repair fidelity is the CO2 total the served model reports for the repaired file against the clean file.", "",
        "| Gate | Threshold | Measured | Status |", "|---|---|---|---|",
        f"| Fault corpus | every damaged file refused with the intended code or repaired with the intended log entry and warnings; no crash | {c['n_kinds']} kinds, {c['n_files']} files ({c['refused']} refused, {c['repaired']} repaired); failed: {len(c['failed'])}; crashes: {len(c['crashes'])}; by group {groups}; slowest file {c['slowest_s']} s | {ok(g['corpus'])} |",
        f"| Repair fidelity | CO2 total within {f['gate'] * 100:.0f} % of the clean file for repairs that must not change the trip | {len(f['gated'])} repaired files in 13 kinds; worst {f['worst_gated'] * 100:.2f} % | {ok(g['repair_fidelity'])} |",
        f"| Fuzzing | {fz['n']} random corruptions: only `IngestError`, each under 10 s | outcomes {fz['outcomes']}; unhandled {len(fz['unhandled'])}; slowest {fz['max_s']} s, median {fz['median_s']} s | {ok(g['fuzzing'])} |",
        f"| Throughput | {tp['rows']:,} rows in under 5 s | median {tp['median_s']} s ({tp['megabytes']} MB lean file); the 25 MB limit holds about {tp['full_layout_rows_in_25_MB']:,} rows of the full 24-column layout | {ok(g['throughput'])} |",
        f"| Security | formulas never echoed unescaped; 25 MB, zip, null-byte and one-giant-line files refused; file names never used as paths | formula column {ok(sec['formula_in_a_column_name'])}, 25 MB {ok(sec['larger_than_25_MB'])}, giant line {ok(sec['one_giant_line'])}, zip {ok(sec['zip_archive'])}, null bytes {ok(sec['null_bytes'])}; file names: unit test | {ok(g['security'])} |",
        f"| Message quality | five non-engineers, mean at least 4 on \"I know what to do\" | {mq['status']} ({mq['messages_on_the_sheet']} messages on `{mq['sheet']}`) | open |", "",
        "**Measured, not gated.** Repairs that change what the numbers mean are warned in the report, and their effect on the CO2 total was measured here: " + (measured or "none above 1 %") +
        ". A stuck air-flow sensor is warned but still analysed; the total moves a great deal, so the warning says so. A two-minute hole in the log lowers the total because those seconds are absent, not because they were guessed.", ""])


def m9_section(res: dict) -> str:
    g, c, e, b, lh = res["gates"], res["components"], res["e2e"], res["build"], res["lighthouse"]
    ok = lambda v: "not run" if v is None else ("pass" if v else "NOT MET")  # noqa: E731
    files = ", ".join(f"{k} {v['passed']}" for k, v in sorted(c["by_file"].items()))
    pw = ", ".join(f"{k} {v['passed']}/{v['passed'] + v['failed']}" for k, v in sorted(e["by_file"].items()))
    if lh["status"] == "measured":
        runs = lh["runs"]
        perf = (f"median performance {lh['median_performance']:.0f} (runs {', '.join(str(r['performance']) for r in runs)}), first contentful paint {lh['median_fcp_s']} s, "
                f"largest contentful paint {statistics.median(r['lcp_s'] for r in runs)} s, accessibility {min(r['accessibility'] for r in runs)}, best practices {min(r['best_practices'] for r in runs)}")
    else:
        perf = f"not run: {lh.get('reason', '')}"
    return "\n".join([
        "## M9 Frontend", "",
        "The React app, tested in a real Chrome against the real API with the real model bundles (synthetic log made from the test helpers; one signed-in user per test).", "",
        "| Gate | Threshold | Measured | Status |", "|---|---|---|---|",
        f"| Component tests | every Vitest test passes (loading, empty, error and success states from fixtures) | {c['passed']}/{c['total']} ({files}) | {ok(g['component_tests'])} |",
        f"| End to end | sign in, add a vehicle, upload, see the report, click a moment, ask three questions (one off topic), reload keeps the chat, delete the report; a bad file is explained in words; another user cannot open the report | {pw} | {ok(g['end_to_end'])} |",
        f"| Accessibility | axe (WCAG 2.0/2.1 A and AA, contrast included) finds no serious or critical issue on every screen; keyboard-only run; chart has a text alternative | a11y.spec.ts {e['by_file'].get('a11y.spec.ts', {}).get('passed', 0)} tests | {ok(g['accessibility'])} |",
        f"| Responsive | no horizontal scroll at 360 px on every screen, signed in and out | responsive.spec.ts {e['by_file'].get('responsive.spec.ts', {}).get('passed', 0)} tests | {ok(g['responsive_360'])} |",
        f"| Number integrity | every number on the report screen is found in the API payloads | {', '.join(c['number_integrity'])} | {ok(g['number_integrity'])} |",
        f"| Down-sampling | at most 1,500 points per series; the highest and lowest points are kept | downsample.test.ts {c['by_file'].get('downsample.test.ts', {}).get('passed', 0)} tests | {ok(g['downsampling_keeps_extremes'])} |",
        f"| Service key not shipped | the production build holds no service-role key | scan {'clean' if b['key_scan_ok'] else 'FOUND ONE'}; script and style total {b['js_gzip_kb']} kB gzip | {ok(g['service_key_not_shipped'])} |",
        f"| Performance | Lighthouse mobile on /sample: performance at least {PERF_GATE}, first contentful paint under {FCP_GATE_S:.0f} s | {perf} | {ok(g['performance'])} |",
        f"| Usability | five people finish \"upload this file and tell me the worst finding\" unaided in under 5 minutes | {res['usability']['status']} | open |", "",
        "**Not measured here.** Lighthouse ran on this machine's localhost against the production build, not on the free host (re-run after M11). Sign-in with a real Supabase project was not exercised (the app was tested with the developer sign-in, which production builds refuse). The usability study needs five people and a stopwatch. The hosted language model was never called from the browser tests: the chat shows rule-based answers.", ""])


GATE_PRESET = 0.02


def m10_section(res: dict) -> str:
    g, nm, vf, vs, un, sw, tq = res["gates"], res["names"], res["value_fallback"], res["value_fallback_spread_post_hoc"], res["units"], res["swapped"], res["torque"]
    ok = lambda b: "pass" if b else "NOT MET"  # noqa: E731
    pc = lambda x: f"{x * 100:.1f} %"  # noqa: E731
    t, d, ft = nm["test"], nm["dev"], nm["first_test_run"]["result"]
    mr = nm["test_miss_reasons"]
    worst_torque = max(r["rel_error"] for r in tq["files"])
    return "\n".join([
        "## M10 Column mapping", "",
        "Suggestions are read from column names (and units in the header), then from the first values; nothing is applied until the person confirms. What is stored is a name and a unit for each signal, never values.", "",
        "| Gate | Threshold | Measured | Status |", "|---|---|---|---|",
        f"| Names, held-out half | top-1 at least {pc(nm['gate']['top1_test'])}, precision above 0.8 confidence at least {pc(nm['gate']['precision_confident_test'])}, recall of definite positives at least {pc(nm['gate']['recall_definite_test'])} "
        f"({t['names']} names from other apps than the tuning half) | top-1 {pc(t['top1'])}; precision {pc(t['precision_confident'])} ({t['confident_predictions']} confident); recall {pc(t['recall_definite'])} ({t['definite_positives']} definite positives) | {ok(g['names'])} |",
        f"| Value fallback (names scrambled, first 50 rows) | speed and engine speed both found in at least {pc(vf['gate'])} of {vf['files']} real files | speed {pc(vf['speed'])}, engine speed {pc(vf['rpm'])}, both {pc(vf['both'])}; never above 0.7 confidence: {vf['never_above_0_7']} | {ok(g['value_fallback'])} |",
        f"| Unit conversions | every unit against its definition, and a real trip written in each unit and read back, within {un['gate'] * 100:.1f} % | {un['pairs_against_reference']} unit pairs against the definitions (worst {un['worst_reference_error'] * 100:.6f} %); {un['trip_cases']} real-trip round trips (worst {un['worst_trip_error'] * 100:.6f} %) | {ok(g['unit_conversions'])} |",
        f"| Swapped columns | speed and engine speed swapped on purpose are flagged in at least {pc(sw['gate'])} of {sw['files']} real files, and no clean file is flagged | {pc(sw['speed_rpm_flagged'])} flagged; clean files wrongly flagged: {len(sw['clean_files_wrongly_flagged'])} | {ok(g['swapped_columns'])} |",
        f"| Presets | the three most common free apps import with zero manual steps and the CO2 total is within {pc(GATE_PRESET)} | Torque (Android) only: {sum(r['all_columns_zero_step'] for r in tq['files'])}/{len(tq['files'])} files with every Torque-named column right at 0.8 or more, worst total change {worst_torque * 100:.4f} %; 1 of 3 apps tested | {ok(g['presets'])} |",
        f"| Usability | five people map an unfamiliar file in under 2 minutes | {res['usability']['status']} (`{res['usability']['sheet']}`) | open |", "",
        "**Names.** The held-out half was run once, at commit " + f"`{nm['first_test_run']['commit']}`" + f" (top-1 {pc(ft['top1'])}, precision {pc(ft['precision_confident'])}, recall {pc(ft['recall_definite'])}); the held-out result is " + ("different now" if nm["code_changed_since_first_test_run"] else "unchanged since") +
        f". The tuning half scores top-1 {pc(d['top1'])}, which says nothing about new names because it was used to tune. The author had read every source before writing the aliases, so the held-out half is not blind. "
        f"The recall gate is missed by one name (20 of 28 found, 21 needed). All {len(mr['second_column_for_a_signal_already_assigned'])} missed definite positives are of one kind: a header row that holds a second column for a signal that went to another column "
        f"({'; '.join(x.split('  (')[0] for x in mr['second_column_for_a_signal_already_assigned'])}). The suggester assigns a signal to one column, so a twin is counted missed; a person would leave it or choose. "
        "That is how the protocol counts and the gate was not changed. One non-signal (" + "; ".join(mr["wrong_signal_for_a_non_signal"]) + ") was proposed as engine temperature at low confidence (0.57, so it would be asked, not applied).", "",
        f"**Value fallback.** Engine speed is found in {pc(vf['rpm'])} of files but vehicle speed in {pc(vf['speed'])} (as speed or its GPS twin: {pc(vf['speed_or_gps_twin'])}). "
        "Vehicle speed and GPS speed hold nearly the same numbers, so they cannot be told apart by values, and the first 50 rows are often a car standing still. "
        f"Post hoc (chosen after this run failed, so it is evidence and not a result): 50 rows spread over the first 800 rows give engine speed {pc(vs['rpm'])} but speed only {pc(vs['speed'])} (speed or GPS twin {pc(vs['speed_or_gps_twin'])}). "
        "Files with no readable names will mostly need the person to choose speed by hand; that is what the screen asks for.", "",
        f"**Swapped columns.** Speed and engine speed are caught by range (the front door refuses the file and says so). Other swaps are not: air flow with manifold pressure {pc(sw['maf_map_flagged'])} flagged, intake air with ambient air temperature {pc(sw['intake_ambient_flagged'])} flagged (similar ranges; the file is accepted). These pairs are measured, not gated.", "",
        f"**Presets.** A real Torque export has no entry for acceleration, Phi, road slope or engine temperature, which the served model reads, so today such a file is still refused at analysis with the list of what is missing. "
        "In this test those four stayed under the models' own names. Only Torque's real header names were collected; Car Scanner and OBD Fusion were not tested, so the preset gate is not met.", "",
        "**Not measured here.** The five-person usability check. The set of names comes from public sources and is small; it says nothing about coverage of apps not in it.", ""])


def main() -> None:
    parts = [f"# Evaluation report", "", f"Generated {date.today().isoformat()} at commit `{_commit()}` by `evals/make_report.py`. "
             "Every number comes from a JSON file in `evals/results/`, written by the module's eval script. Gates are defined in `docs/stage2/`.", ""]
    m1 = HERE / "results" / "m1.json"
    if m1.exists():
        parts.append(m1_section(json.loads(m1.read_text())))
    m2 = HERE / "results" / "m2.json"
    if m2.exists():
        parts.append(m2_section(json.loads(m2.read_text())))
    m3 = HERE / "results" / "m3.json"
    if m3.exists():
        parts.append(m3_section(json.loads(m3.read_text())))
    m4 = HERE / "results" / "m4.json"
    if m4.exists():
        parts.append(m4_section(json.loads(m4.read_text())))
    m5 = HERE / "results" / "m5.json"
    if m5.exists():
        parts.append(m5_section(json.loads(m5.read_text())))
    m6 = HERE / "results" / "m6.json"
    if m6.exists():
        parts.append(m6_section(json.loads(m6.read_text())))
    m7 = HERE / "results" / "m7.json"
    if m7.exists():
        parts.append(m7_section(json.loads(m7.read_text())))
    m8 = HERE / "results" / "m8.json"
    if m8.exists():
        parts.append(m8_section(json.loads(m8.read_text())))
    m9 = HERE / "results" / "m9.json"
    if m9.exists():
        parts.append(m9_section(json.loads(m9.read_text())))
    m10 = HERE / "results" / "m10.json"
    if m10.exists():
        parts.append(m10_section(json.loads(m10.read_text())))
    (HERE / "REPORT.md").write_text("\n".join(parts))
    print("wrote", HERE / "REPORT.md")


if __name__ == "__main__":
    main()
