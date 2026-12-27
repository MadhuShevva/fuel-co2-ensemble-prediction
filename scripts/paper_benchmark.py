"""Run the Stage I paper benchmark, one resumable job at a time (docs/paper/stage1-benchmark-prereg.md).

    python scripts/paper_benchmark.py --data-dir Dataset/Data --protocols P3 --repeats 1 --tasks co2_h0
    python scripts/paper_benchmark.py --data-dir Dataset/Data --max-seconds 540      # stop starting new jobs after 9 min
    python scripts/paper_benchmark.py --data-dir Dataset/Data --list                  # show what is done / left

A job is (task, protocol, repeat, fold). Each finished job is stored in results/paper/jobs/ as one .npz file
(test predictions of every model, inner out-of-fold predictions of the stack members). A job whose file exists
is skipped, so an interrupted run resumes where it stopped and several machines can share the work by taking
different --protocols / --tasks / --repeat-start values and copying the files together.

Tasks: co2_h0, fuel_h0 (estimate the current second) and co2_h5, fuel_h5 (mean of the next 5 s, the served target).
No score is used to choose anything in this script.
"""
import argparse
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from fuelco2 import benchmark as B, data, features  # noqa: E402

TASKS = {"co2_h0": ("co2", 0), "fuel_h0": ("fuel", 0), "co2_h5": ("co2", 5), "fuel_h5": ("fuel", 5)}


def build_task(trips, task, stride):
    target, horizon = TASKS[task]
    kind = "window" if horizon > 0 else "point"
    df, cols = features.build_training_frame(trips, target, horizon, target_history=(target == "fuel" and horizon > 0),
                                             extended=True, drop_geo=True, **({"target_kind": kind} if horizon > 0 else {}))
    df = df.iloc[::stride].reset_index(drop=True)
    return df, cols


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--data-dir", required=True)
    p.add_argument("--tasks", nargs="+", default=list(TASKS), choices=list(TASKS))
    p.add_argument("--protocols", nargs="+", default=["P3", "P2", "P1"], choices=list(B.PROTOCOLS))
    p.add_argument("--repeats", type=int, default=1, help="number of repeats per protocol (P1 uses 5 if not given)")
    p.add_argument("--repeat-start", type=int, default=0)
    p.add_argument("--stride", type=int, default=6)
    p.add_argument("--out-dir", default=str(ROOT / "results" / "paper"))
    p.add_argument("--max-seconds", type=float, default=0, help="do not start a new job after this many seconds")
    p.add_argument("--list", action="store_true")
    p.add_argument("--quick", action="store_true", help="tiny models, for a smoke test only; never for results")
    args = p.parse_args()

    jobs_dir = Path(args.out_dir) / ("jobs_quick" if args.quick else "jobs")
    jobs_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    trips = data.prepare_training_frame(args.data_dir)
    done = left = 0
    for task in args.tasks:
        df, cols = build_task(trips, task, args.stride)
        X, y = df[cols].values.astype(np.float64), df["y"].values.astype(np.float64)
        trip, veh = df["trip_id"].values, df["vehicle_id"].values
        print(f"[{task}] {len(df)} rows, {len(set(veh))} vehicles, {len(set(trip))} trips, {len(cols)} features", flush=True)
        for protocol in args.protocols:
            reps = 5 if protocol == "P1" and args.repeats == 1 else args.repeats
            for rep in range(args.repeat_start, args.repeat_start + reps):
                folds = B.make_folds(protocol, trip, veh, rep)
                for k, (tr, te) in enumerate(folds):
                    path = jobs_dir / f"{task}_{protocol}_r{rep}_f{k}.npz"
                    if path.exists():
                        done += 1
                        continue
                    if args.list:
                        left += 1
                        continue
                    if args.max_seconds and time.time() - t0 > args.max_seconds:
                        left += 1
                        continue
                    extra = ["rf_full"] if (protocol == "P3" and rep == 0) else []
                    seed = 7919 * rep + 31 * k
                    inner = B.inner_folds(protocol, tr, trip, veh, seed)
                    t = time.time()
                    job = B.run_job(X, y, tr, te, inner, cols, extra=extra, quick=args.quick,
                                    log=lambda s: print("      " + s, flush=True))
                    job["task"], job["protocol"] = np.array(task), np.array(protocol)
                    job["vehicles_test"] = np.array(sorted(set(veh[te])), dtype=str)
                    job["vehicle_test_rows"] = np.asarray(veh[te], dtype=str)
                    job["trip_test_rows"] = np.asarray(trip[te], dtype=str)
                    # "stays as now" baseline only makes sense for forecasts; at horizon 0 that column IS the target
                    cur = df.get({"co2": "CO2 Rate [g.s-1]", "fuel": "Fuel Rate1 [g.s-1]"}[TASKS[task][0]])
                    if cur is not None and TASKS[task][1] > 0:
                        job["naive_train"] = cur.values[tr].astype(np.float32)
                        job["naive_test"] = cur.values[te].astype(np.float32)
                    tmp = path.with_suffix(".tmp.npz")
                    np.savez_compressed(tmp, **job)
                    tmp.rename(path)
                    done += 1
                    print(f"  {path.name}  {time.time() - t:.0f}s  (elapsed {time.time() - t0:.0f}s)", flush=True)
    print(f"jobs finished: {done}; left: {left}")


if __name__ == "__main__":
    main()
