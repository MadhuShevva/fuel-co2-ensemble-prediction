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


def main() -> None:
    parts = [f"# Evaluation report", "", f"Generated {date.today().isoformat()} at commit `{_commit()}` by `evals/make_report.py`. "
             "Every number comes from a JSON file in `evals/results/`, written by the module's eval script. Gates are defined in `docs/stage2/`.", ""]
    m1 = HERE / "results" / "m1.json"
    if m1.exists():
        parts.append(m1_section(json.loads(m1.read_text())))
    (HERE / "REPORT.md").write_text("\n".join(parts))
    print("wrote", HERE / "REPORT.md")


if __name__ == "__main__":
    main()
