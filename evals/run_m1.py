"""M1 evaluation: reproduce each served bundle's held-out score, time it, and compare with "stays as now".

Usage: python evals/run_m1.py --data-dir Dataset/Data [--serving Models/serving] [--out evals/results/m1.json]
Gates (docs/stage2/m01-model-serving.md): R2 within 0.005 of the manifest, p95 latency of a 3,600 s trip under 2 s,
resident memory of all four bundles under 400 MB. The baseline table and the hybrid check are reported, not gated.
"""
from __future__ import annotations

import argparse
import json
import resource
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, r2_score

from fuelco2 import config as C, data, features
from fuelco2.serving import ServingModels, write_manifest


def heldout_frame(b: dict, trips: pd.DataFrame, target: str):
    horizon, kind = int(b["horizon"]), b.get("target_kind", "point")
    df, cols = features.build_training_frame(
        trips, target, horizon, b.get("target_history"), bool(b.get("extended")), kind,
        bool(b.get("long_context")), bool(b.get("drop_geo")))
    key = "vehicle_id" if b["split"] == "vehicle" else "trip_id"
    return df[df[key].isin(b["test_groups"])].copy(), cols


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--serving", default="Models/serving")
    ap.add_argument("--out", default="evals/results/m1.json")
    a = ap.parse_args(argv)

    if not (Path(a.serving) / "manifest.json").exists():
        write_manifest(a.serving)
    sm = ServingModels(a.serving)
    trips = data.prepare_training_frame(a.data_dir)
    res = {"gates": {}, "bundles": [], "baseline": [], "latency": {}}

    for e in sm.manifest["bundles"]:
        target, task = e["target"], e["task"]
        pr = sm.predictor(target, task)
        b = pr.bundle
        test, cols = heldout_frame(b, trips, target)
        t0 = time.time()
        pred = np.clip(pr.model.predict(test[pr.feature_cols].values), 0, None)
        dt = time.time() - t0
        r2, mae = r2_score(test["y"], pred), mean_absolute_error(test["y"], pred)
        stored = e["heldout_metrics"].get("R2")
        row = {"file": e["file"], "n_test": int(len(test)), "r2": round(r2, 4), "stored_r2": round(stored, 4),
               "mae": round(mae, 4), "diff": round(abs(r2 - stored), 5), "pass": abs(r2 - stored) <= 0.005,
               "predict_seconds": round(dt, 3)}
        res["bundles"].append(row)
        # "stays as now": current measured rate against the same target (forecast bundles only)
        if task == "forecast":
            now = test[C.TARGETS[target]].clip(lower=0)
            row["stays_as_now_r2"] = round(r2_score(test["y"], now), 4)
            for cls, g in test.assign(pred=pred, now=now).groupby("vehicle_class"):
                res["baseline"].append({
                    "target": target, "class": cls, "n_vehicles": int(g["vehicle_id"].nunique()), "n_rows": int(len(g)),
                    "model_r2": round(r2_score(g["y"], g["pred"]), 4), "stays_as_now_r2": round(r2_score(g["y"], g["now"]), 4)})

    # latency of one 3,600 s trip, end to end through ServingModels (features + both models), 2 cores
    raw = _long_trip(a.data_dir, 3600)
    times = []
    for _ in range(5):
        t0 = time.time()
        sm.estimate(raw, "co2", "Class I - ICEV")
        sm.forecast(raw, "co2", "Class I - ICEV")
        times.append(time.time() - t0)
    res["latency"] = {"seconds_each": [round(t, 2) for t in times], "p95_s": round(float(np.percentile(times, 95)), 2)}
    # memory: a fresh process that only loads the four bundles and serves one 3,600 s trip (the eval process itself
    # holds the whole training frame, and a forked child would inherit its peak in ru_maxrss, so the child reads
    # VmHWM from /proc, which starts afresh after exec)
    res["memory_mb"] = _serving_memory_mb(a.serving, a.data_dir)

    res["gates"] = {
        "reproduction_within_0.005": all(r["pass"] for r in res["bundles"]),
        "latency_p95_under_2s": res["latency"]["p95_s"] < 2.0,
        "memory_under_400mb": res["memory_mb"] < 400,
    }
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=2))
    print(json.dumps(res, indent=2))
    return res


def _serving_memory_mb(serving: str, data_dir: str) -> float:
    import subprocess, sys
    code = (
        "import resource, sys, pandas as pd\n"
        "from pathlib import Path\n"
        "from fuelco2.serving import ServingModels\n"
        "sm = ServingModels(sys.argv[1])\n"
        "files = sorted(Path(sys.argv[2]).rglob('*.csv'), key=lambda p: p.stat().st_size, reverse=True)\n"
        "raw = pd.read_csv(files[0]).head(3600)\n"
        "for t in ('co2', 'fuel'):\n"
        "    sm.estimate(raw, t, 'Class I - ICEV'); sm.forecast(raw, t, 'Class I - ICEV')\n"
        "print([int(l.split()[1]) for l in open('/proc/self/status') if l.startswith('VmHWM')][0] / 1024)\n")
    out = subprocess.run([sys.executable, "-c", code, serving, data_dir], capture_output=True, text=True, check=True)
    return round(float(out.stdout.strip().splitlines()[-1]), 1)


def _long_trip(data_dir: str, seconds: int) -> pd.DataFrame:
    """Longest raw experiment file in the data folder, trimmed to `seconds`, as a user upload (no truth columns)."""
    files = sorted(Path(data_dir).rglob("*.csv"), key=lambda p: p.stat().st_size, reverse=True)
    raw = pd.read_csv(files[0]).head(seconds)
    return raw


if __name__ == "__main__":
    main()
