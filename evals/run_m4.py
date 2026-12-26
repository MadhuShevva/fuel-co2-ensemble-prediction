"""M4 evaluation: findings on the real held-out trips, evidence integrity, language, stability, and a review sheet.

Usage: PYTHONPATH=src:evals python evals/run_m4.py --data-dir Dataset/Data
Gates (docs/stage2/m04-diagnosis.md), measured here on the held-out trips of the two served estimate models:
  * evidence integrity and language: every number in every title/detail is in its evidence, every tip is vetted, no fault words (0 problems)
  * stability: dropping 5 % of the seconds at random (5 draws on each of the 10 longest held-out trips) moves no finding's severity by more than one level
Reported, not gated: how many findings of each kind and severity the 14 held-out trips produce.
Not measured here: the share of findings a person marks "plausible" (target 90 %). That needs a human; this script writes the sheet
(evals/results/m4_review.md) with the evidence next to each finding and an empty mark column.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np

from fuelco2 import config as C, data, diagnose as D
from fuelco2.facts import summarise
from fuelco2.serving import ServingModels
from run_m1 import heldout_frame

LEVEL = {"high": 3, "medium": 2, "low": 1, "info": 0}


def findings_of(g, pr, label, vehicle_class):
    tf = summarise(g, pr.target, pr.bundle.get("reference"), vehicle_class).to_dict()
    findings, _ = D.build_findings(g, pr, tf, label, vehicle_class, None)
    return findings, tf


def levels(findings):
    return {f["id"]: LEVEL[f["severity"]] for f in findings}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--serving", default="Models/serving")
    ap.add_argument("--out", default="evals/results/m4.json")
    ap.add_argument("--review", default="evals/results/m4_review.md")
    a = ap.parse_args(argv)
    rng = np.random.RandomState(0)

    sm = ServingModels(a.serving)
    trips = data.prepare_training_frame(a.data_dir)
    res = {"problems": [], "counts": {}, "stability": {}, "n_trips": {}}
    review = ["# M4 plausibility review sheet", "",
              "Findings produced for each held-out trip by the served estimate models. For each finding, mark `Y` (plausible: it matches what the numbers show) "
              "or `N` (not plausible) in the last column and note why. The gate is at least 90 % `Y`. Marks are made by a person, not by the script.", ""]
    total_findings, viol, checked = 0, 0, 0

    for target in ("co2", "fuel"):
        pr = sm.predictor(target, "estimate")
        label = D.LABEL[target]
        test, _ = heldout_frame(pr.bundle, trips, target)
        test = test.reset_index(drop=True)
        test["pred"] = np.clip(pr.model.predict(test[pr.feature_cols].values), 0, None)
        groups = list(test.groupby("trip_id", sort=False))
        res["n_trips"][target] = len(groups)
        cnt = Counter()
        review += [f"## {label} estimate model", "", "| Trip | Vehicle | Class | Seconds | Finding | Severity | What it says | Evidence | Plausible (Y/N) | Note |", "|---|---|---|---|---|---|---|---|---|---|"]
        for tid, g in groups:
            g = g.reset_index(drop=True)
            vc = g["vehicle_class"].iloc[0]
            findings, tf = findings_of(g, pr, label, vc)
            problems = D.check_findings(findings, D._headline(findings))
            res["problems"] += [f"{target} {tid}: {p}" for p in problems]
            for f in findings:
                cnt[(f["id"], f["severity"])] += 1
                ev = json.dumps(f["evidence"], default=str)
                ev = ev if len(ev) < 260 else ev[:257] + "..."
                review.append(f"| {tid} | {g['vehicle_id'].iloc[0]} | {vc} | {len(g)} | {f['id']} | {f['severity']} | {f['title']}. {f['detail']} | `{ev}` |  |  |".replace("\n", " "))
                total_findings += 1
        res["counts"][target] = {f"{k[0]}:{k[1]}": v for k, v in sorted(cnt.items())}
        review.append("")

        # stability under 5 % random dropout of the seconds, on the ten longest held-out trips
        longest = sorted(groups, key=lambda x: -len(x[1]))[:10]
        worst = {}
        for tid, g in longest:
            g = g.reset_index(drop=True)
            vc = g["vehicle_class"].iloc[0]
            base, _ = findings_of(g, pr, label, vc)
            lb = levels(base)
            for _ in range(5):
                keep = rng.rand(len(g)) >= 0.05
                lv = levels(findings_of(g[keep].reset_index(drop=True), pr, label, vc)[0])
                for k in set(lb) | set(lv):
                    d = abs(lb.get(k, 0) - lv.get(k, 0))
                    worst[k] = max(worst.get(k, 0), d)
                    checked += 1
                    viol += d > 1
        res["stability"][target] = {"trips": [str(t) for t, _ in longest], "max_level_change_by_finding": worst}

    res["gates"] = {"evidence_and_language_clean": not res["problems"], "stable_under_5pct_dropout": viol == 0}
    res["totals"] = {"findings": total_findings, "stability_comparisons": checked, "stability_violations": int(viol)}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=2))
    Path(a.review).write_text("\n".join(review))
    print(json.dumps({"gates": res["gates"], "totals": res["totals"], "counts": res["counts"], "problems": res["problems"][:10]}, indent=2))


if __name__ == "__main__":
    main()
