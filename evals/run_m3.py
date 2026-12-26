"""M3 evaluation: explanations of the served bundles on held-out vehicles.

Usage: PYTHONPATH=src:evals python evals/run_m3.py --data-dir Dataset/Data [--moments 200] [--trips 12]
Gates (docs/stage2/m03-explanations.md):
  * additivity: base + contributions equals the model output within 1e-6 on every served bundle
  * naming: every feature of every served bundle has a plain name and a cause group (no raw x_/lc_ label, no "Other")
  * group effects of a trip add up to its mean total contribution within 1e-6
  * runtime: SHAP for a 3,600 s trip under 3 s; LIME for one moment under 5 s
Reported, not gated: SHAP-LIME agreement over random held-out moments (share of LIME's top-8 features also in SHAP's top-8,
and the share with the same direction), the share of weak LIME fits, and the stability of a trip's top-3 cause groups
when 20 % of its seconds are dropped at random.
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import numpy as np

from fuelco2 import data, explain
from fuelco2.serving import ServingModels
from run_m1 import heldout_frame


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--serving", default="Models/serving")
    ap.add_argument("--out", default="evals/results/m3.json")
    ap.add_argument("--moments", type=int, default=200)
    ap.add_argument("--trips", type=int, default=12)
    a = ap.parse_args(argv)
    rng = np.random.RandomState(0)

    sm = ServingModels(a.serving)
    trips = data.prepare_training_frame(a.data_dir)
    res = {"bundles": [], "gates": {}}
    add_ok = naming_ok = group_ok = True
    runtime = {}

    for e in sm.manifest["bundles"]:
        target, task = e["target"], e["task"]
        pr = sm.predictor(target, task)
        cols = pr.feature_cols
        test, _ = heldout_frame(pr.bundle, trips, target)
        test = test.reset_index(drop=True)
        X = test[cols].values.astype(float)

        t0 = time.time()
        contrib, base = explain.contributions(pr.model, X)
        shap_s = time.time() - t0
        add_err = float(np.abs(contrib.sum(axis=1) + base - pr.model.predict(X)).max())
        names = [explain.describe_feature(c) for c in cols]
        bad_names = [c for c, n in zip(cols, names) if n.startswith(("x_", "lc_")) or explain.group_of(c) == "Other"]
        g = explain.group_effects(contrib, cols, nd=12)
        group_err = abs(sum(x["mean_effect"] for x in g) - float(contrib.sum(axis=1).mean()))
        add_ok &= add_err < 1e-6
        naming_ok &= not bad_names
        group_ok &= group_err < 1e-6

        # runtime for a 3,600 s trip
        n3600 = min(3600, len(X))
        t0 = time.time()
        explain.contributions(pr.model, X[:n3600])
        shap_3600 = time.time() - t0
        bg = np.asarray(pr.bundle["background"], dtype=float)
        t0 = time.time()
        explain.lime_explain(pr.model, X[0], cols, bg, k=8)
        lime_s = time.time() - t0
        runtime[f"{target}-{task}"] = {"shap_3600s": round(shap_3600, 3), "lime_one_moment_s": round(lime_s, 2)}

        # SHAP versus LIME on random held-out moments
        idx = rng.choice(len(X), size=min(a.moments, len(X)), replace=False)
        share, same_dir, weak = [], [], 0
        for i in idx:
            lime = explain.lime_explain(pr.model, X[i], cols, bg, k=8)
            top = set(np.argsort(-np.abs(contrib[i]))[:8])
            items = [(cols.index(it["feature"]), it["direction"]) for it in lime["items"]]
            share.append(sum(j in top for j, _ in items) / 8)
            same_dir.append(sum(j in top and (contrib[i, j] > 0) == (d == "raises") for j, d in items) / 8)
            weak += lime["local_r2"] is None or lime["local_r2"] < explain.LIME_WEAK_R2

        # stability of the top-3 cause groups under dropping 20 % of the seconds
        stab = []
        for tid in list(test["trip_id"].unique()):
            m = (test["trip_id"] == tid).to_numpy()
            if m.sum() < 300:
                continue
            full = [x["group"] for x in explain.group_effects(contrib[m], cols, nd=12)]
            for _ in range(20):
                keep = rng.rand(int(m.sum())) < 0.8
                sub = [x["group"] for x in explain.group_effects(contrib[m][keep], cols, nd=12)]
                stab.append(all(abs(sub.index(gname) - full.index(gname)) <= 1 for gname in full[:3]))
            if len(stab) >= 20 * a.trips:
                break

        res["bundles"].append({
            "file": e["file"], "n_rows": int(len(X)), "n_features": len(cols), "additivity_max_err": add_err,
            "names_missing": bad_names, "group_sum_err": group_err, "shap_seconds_all_rows": round(shap_s, 3),
            "lime_moments": int(len(idx)), "lime_top8_in_shap_top8_mean": round(float(np.mean(share)), 3),
            "lime_top8_same_direction_mean": round(float(np.mean(same_dir)), 3), "weak_lime_share": round(weak / len(idx), 3),
            "stability_top3_within_one_place": round(float(np.mean(stab)), 3) if stab else None, "stability_n": len(stab)})
        print(res["bundles"][-1], flush=True)

    res["runtime"] = runtime
    res["gates"] = {
        "additivity_under_1e-6": bool(add_ok), "every_feature_named_and_grouped": bool(naming_ok), "group_effects_sum": bool(group_ok),
        "shap_3600s_under_3s": all(v["shap_3600s"] < 3 for v in runtime.values()),
        "lime_one_moment_under_5s": all(v["lime_one_moment_s"] < 5 for v in runtime.values())}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=2))
    print(json.dumps(res["gates"], indent=2))
    return res


if __name__ == "__main__":
    main()
