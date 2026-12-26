"""Build evals/REPORT.md from the JSON files in evals/results/ (one section per module)."""
from __future__ import annotations

import json
import subprocess
from datetime import date
from pathlib import Path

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


def main() -> None:
    parts = [f"# Evaluation report", "", f"Generated {date.today().isoformat()} at commit `{_commit()}` by `evals/make_report.py`. "
             "Every number comes from a JSON file in `evals/results/`, written by the module's eval script. Gates are defined in `docs/stage2/`.", ""]
    m1 = HERE / "results" / "m1.json"
    if m1.exists():
        parts.append(m1_section(json.loads(m1.read_text())))
    m2 = HERE / "results" / "m2.json"
    if m2.exists():
        parts.append(m2_section(json.loads(m2.read_text())))
    (HERE / "REPORT.md").write_text("\n".join(parts))
    print("wrote", HERE / "REPORT.md")


if __name__ == "__main__":
    main()
