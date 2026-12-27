"""Scores and pre-registered contrasts from results/paper/per_vehicle.csv (docs/paper/stage1-benchmark-prereg.md).

    python scripts/paper_stats.py --protocol P3

Writes results/paper/summary_<protocol>.csv (R2, MAE, RMSE per model and task, plus mean R2 and mean rank) and, for P3,
results/paper/contrasts_P3.csv (the five primary contrasts with vehicle-cluster bootstrap intervals, Holm p-values and
the registered outcome). Model sets and the rule for "best" are amendments 7-9 of the pre-registration.
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
TASKS = ["co2_h0", "fuel_h0", "co2_h5", "fuel_h5"]
WINDOW = ["co2_h5", "fuel_h5"]
NON_ENS = ["ridge", "enet", "knn", "svr", "dt", "mlp", "lr"]
HOMO = ["rf", "et", "xgb", "lgbm", "cat", "rf_full"]
SINGLES = NON_ENS + HOMO
HETERO = ["voting5", "voting_ext", "stack5", "stack5_pos", "stack_ext", "stack_ext_pos", "stackmeta_lasso",
          "stackmeta_enet", "stackmeta_linear", "stackmeta_knn", "stackmeta_tree", "stackmeta_rf", "stackmeta_lgbm"]
N1, N2, N3 = "gated_stack", "stack_ext_phys_pos", "persistence_gate"
B_RESAMPLES = 2000
SEED = 20261228


def load(protocol, path=None):
    df = pd.read_csv(path or ROOT / "results" / "paper" / "per_vehicle.csv")
    return df[df.protocol == protocol].copy()


def cube(df, tasks):
    """Arrays indexed [model, task, repeat, vehicle] for sse and sae, and [task, repeat, vehicle] for y statistics."""
    vehicles = sorted(df.vehicle.unique())
    repeats = sorted(df.repeat.unique())
    models = sorted(df.model.unique())
    mi = {m: i for i, m in enumerate(models)}
    ti = {t: i for i, t in enumerate(tasks)}
    ri = {r: i for i, r in enumerate(repeats)}
    vi = {v: i for i, v in enumerate(vehicles)}
    shape = (len(models), len(tasks), len(repeats), len(vehicles))
    sse, sae, have = np.zeros(shape), np.zeros(shape), np.zeros(shape, bool)
    ys = np.zeros((3, len(tasks), len(repeats), len(vehicles)))  # n, sum_y, sum_y2
    for r in df.itertuples():
        if r.task not in ti:
            continue
        a = (mi[r.model], ti[r.task], ri[r.repeat], vi[r.vehicle])
        sse[a], sae[a], have[a] = r.sse, r.sae, True
        ys[(0,) + a[1:]], ys[(1,) + a[1:]], ys[(2,) + a[1:]] = r.n, r.sum_y, r.sum_y2
    return models, vehicles, sse, sae, ys, have


def r2_weighted(sse, ys, w):
    """sse [..., v] and weights w [b, v] -> R2 [b, ...]."""
    n, sy, sy2 = ys
    W = w.sum(1)
    sse_w = np.einsum("...v,bv->b...", sse, w)
    tot = np.einsum("...v,bv->b...", sy2, w) - np.einsum("...v,bv->b...", sy, w) ** 2 / np.einsum("...v,bv->b...", n, w)
    if sse_w.ndim == tot.ndim + 1:                             # models axis in front of [task, repeat]
        tot = tot[:, None]
    return 1 - sse_w / tot


def summary(df, tasks):
    models, vehicles, sse, sae, ys, have = cube(df, tasks)
    ones = np.ones((1, len(vehicles)))
    r2 = r2_weighted(sse, ys, ones)[0]                       # [m, t, r]
    n = ys[0].sum(-1)                                        # [t, r]
    mae = sae.sum(-1) / n
    rmse = np.sqrt(sse.sum(-1) / n)
    ok = have.any(-1)                                        # [m, t, r]
    rows = []
    for mi, m in enumerate(models):
        for ti, t in enumerate(tasks):
            if ok[mi, ti].any():
                rows.append((m, t, float(np.mean(r2[mi, ti][ok[mi, ti]])), float(np.mean(mae[mi, ti][ok[mi, ti]])),
                             float(np.mean(rmse[mi, ti][ok[mi, ti]]))))
    s = pd.DataFrame(rows, columns=["model", "task", "r2", "mae", "rmse"])
    piv = s.pivot(index="model", columns="task", values="r2")[[t for t in tasks if t in s.task.unique()]]
    piv["mean_r2"] = piv.mean(axis=1)
    full = piv.drop(columns="mean_r2").notna().all(axis=1)    # models scored on every task
    piv.loc[~full, "mean_r2"] = np.nan                         # forecast-only rows (naive, gate) get no 4-task mean
    piv["mean_rank"] = piv.drop(columns="mean_r2").where(full, np.nan).rank(ascending=False).mean(axis=1)
    return s, piv.sort_values("mean_r2", ascending=False, na_position="last")


def contrasts(df, rng_seed=SEED):
    rng = np.random.RandomState(rng_seed)
    models, vehicles, sse, sae, ys, have = cube(df, TASKS)
    mi = {m: i for i, m in enumerate(models)}
    V = len(vehicles)
    w = np.stack([np.bincount(rng.randint(0, V, V), minlength=V) for _ in range(B_RESAMPLES)]).astype(float)
    w_all = np.vstack([np.ones((1, V)), w])                  # row 0 = full sample
    r2 = r2_weighted(sse, ys, w_all)                         # [b, m, t, r]
    specs = [
        ("H1c best heterogeneous ensemble vs best single model", HETERO, SINGLES, TASKS),
        ("H1d best homogeneous tree ensemble vs best non-ensemble", HOMO, NON_ENS, TASKS),
        ("H3-N1 regime-gated stack vs best standard heterogeneous ensemble", [N1], HETERO, TASKS),
        ("H3-N2 physics-anchored stack vs best standard heterogeneous ensemble", [N2], HETERO, TASKS),
        ("H3-N3 persistence-gated ensemble vs best standard heterogeneous ensemble (window tasks)", [N3], HETERO, WINDOW),
    ]
    out = []
    for name, A, Bset, tasks in specs:
        A = [m for m in A if m in mi]
        Bset = [m for m in Bset if m in mi]
        ti = [TASKS.index(t) for t in tasks]
        stat = r2[:, :, ti, :].mean(axis=(2, 3))             # [b, m]
        ia, ib = [mi[m] for m in A], [mi[m] for m in Bset]
        best_a = np.array(ia)[stat[:, ia].argmax(1)]
        best_b = np.array(ib)[stat[:, ib].argmax(1)]
        rows = np.arange(len(stat))
        d_re = stat[rows, best_a] - stat[rows, best_b]       # re-select inside each resample
        d_fix = stat[:, best_a[0]] - stat[:, best_b[0]]      # winners of the full sample held fixed
        est = float(d_re[0])
        boot = d_re[1:]
        lo, hi = np.percentile(boot, [2.5, 97.5])
        flo, fhi = np.percentile(d_fix[1:], [2.5, 97.5])
        p = min(1.0, 2 * min((np.sum(boot <= 0) + 1) / (len(boot) + 1), (np.sum(boot >= 0) + 1) / (len(boot) + 1)))
        out.append(dict(contrast=name, tasks=len(tasks), best_a=models[best_a[0]], best_b=models[best_b[0]],
                        r2_a=float(stat[0, best_a[0]]), r2_b=float(stat[0, best_b[0]]), delta=est, ci_lo=float(lo),
                        ci_hi=float(hi), fixed_ci_lo=float(flo), fixed_ci_hi=float(fhi), p=p))
    c = pd.DataFrame(out)
    order = np.argsort(c.p.values)                           # Holm step-down
    adj = np.empty(len(c))
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, (len(c) - rank) * c.p.values[i])
        adj[i] = min(1.0, running)
    c["p_holm"] = adj

    def outcome(r):
        if r.ci_lo > 0 and r.delta >= 0.01 and r.p_holm < 0.05:
            return "supported"
        if r.ci_lo >= -0.01 and r.ci_hi <= 0.01:
            return "equivalent"
        return "inconclusive"
    c["outcome"] = c.apply(outcome, axis=1)
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--protocol", default="P3")
    ap.add_argument("--path", default=None)
    a = ap.parse_args()
    out = ROOT / "results" / "paper"
    df = load(a.protocol, a.path)
    s, piv = summary(df, TASKS)
    s.to_csv(out / f"summary_long_{a.protocol}.csv", index=False)
    piv.round(4).to_csv(out / f"summary_{a.protocol}.csv")
    print(piv.round(3).to_string())
    if True:  # primary on P3; the same contrasts on P1/P2 are descriptive (how the answer changes with the split)
        c = contrasts(df)
        c.round(4).to_csv(out / f"contrasts_{a.protocol}.csv", index=False)
        pd.set_option("display.width", 250, "display.max_colwidth", 70)
        print(c.round(4).to_string())


if __name__ == "__main__":
    main()
