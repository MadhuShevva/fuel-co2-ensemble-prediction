"""Turn stored benchmark jobs into scored results (docs/paper/stage1-benchmark-prereg.md).

For every job in results/paper/jobs/ this derives all ensemble variants from the stored predictions, saves the
out-of-fold test predictions of every model (results/paper/derived/, git-ignored, large) and writes
results/paper/per_vehicle.csv: for each (task, protocol, repeat, model, vehicle) the sufficient statistics
n, sum_y, sum_y2, sse, sae. R2, MAE, RMSE and every bootstrap are computed from that small committed file.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fuelco2 import benchmark as B  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out-dir", default=str(ROOT / "results" / "paper"))
    p.add_argument("--jobs-dir", default=None)
    args = p.parse_args()
    out = Path(args.out_dir)
    jobs_dir = Path(args.jobs_dir) if args.jobs_dir else out / "jobs"
    dd = out / "derived"
    dd.mkdir(parents=True, exist_ok=True)
    rows = []
    files = sorted(jobs_dir.glob("*.npz"))
    for f in files:
        d = dd / f.name
        if not d.exists():
            job = dict(np.load(f))
            ens = B.derive_ensembles(job)
            keep = {"y_test": job["y_test"], "vehicle_test_rows": job["vehicle_test_rows"],
                    "trip_test_rows": job["trip_test_rows"], "test_idx": job["test_idx"],
                    "regime_test": job["regime_test"], "regime_cols": job["regime_cols"]}
            for k, v in job.items():
                if k.startswith("pred__"):
                    keep["pred__" + k[6:]] = v
            for k, v in ens.items():
                keep["pred__" + k] = v.astype(np.float32)
            if "naive_test" in job:
                keep["pred__naive"] = job["naive_test"]
            np.savez_compressed(d, **keep)
            print("derived", f.name, flush=True)
        z = np.load(d)
        task, protocol, rep, fold = f.stem.split("_")[0:2] + [f.stem.split("_")[2][1:], f.stem.split("_")[3][1:]]
        task = "_".join(f.stem.split("_")[0:2])
        protocol, rep, fold = f.stem.split("_")[2], int(f.stem.split("_")[3][1:]), int(f.stem.split("_")[4][1:])
        y = z["y_test"].astype(np.float64)
        veh = z["vehicle_test_rows"]
        vs = np.unique(veh)
        for name in [k[6:] for k in z.files if k.startswith("pred__")]:
            pr = z["pred__" + name].astype(np.float64)
            for v in vs:
                m = veh == v
                e = y[m] - pr[m]
                rows.append((task, protocol, rep, fold, name, str(v), int(m.sum()), y[m].sum(), (y[m] ** 2).sum(),
                             (e ** 2).sum(), np.abs(e).sum()))
    df = pd.DataFrame(rows, columns=["task", "protocol", "repeat", "fold", "model", "vehicle", "n", "sum_y",
                                     "sum_y2", "sse", "sae"])
    g = df.groupby(["task", "protocol", "repeat", "model", "vehicle"], as_index=False)[
        ["n", "sum_y", "sum_y2", "sse", "sae"]].sum()
    g.to_csv(out / "per_vehicle.csv", index=False)
    print(f"{len(files)} jobs -> {len(g)} rows in per_vehicle.csv")


if __name__ == "__main__":
    main()
