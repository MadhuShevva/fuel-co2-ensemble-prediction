"""Explanation analyses E1-E4 of docs/paper/stage1-benchmark-prereg.md (amendment 11).

    python scripts/paper_explain.py --data-dir Dataset/Data --stage fit --max-seconds 400   # resumable E2 resamples
    python scripts/paper_explain.py --data-dir Dataset/Data --stage report                   # E1, E3, E4 and the E2 summary
"""
import argparse
import sys
import time
from itertools import combinations
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from fuelco2 import benchmark as B, data, explain, features  # noqa: E402
from paper_benchmark import build_task  # noqa: E402

OUT = ROOT / "results" / "paper" / "explain"
TASK = "co2_h0"
SEED = 20261228
N_RESAMPLES = 20
TREES = ["lgbm", "xgb", "cat", "rf", "et"]
HOLD = ["Kia_Rio_2013", "Nissan_Micra_2019", "Nissan_Rouge_2020"]


def setup(data_dir):
    trips = data.prepare_training_frame(data_dir)
    df, cols = build_task(trips, TASK, 6)
    X, y = df[cols].values.astype(np.float64), df["y"].values.astype(np.float64)
    veh = np.asarray(df["vehicle_id"].values, dtype=str)
    hold = np.isin(veh, HOLD)
    rng = np.random.RandomState(SEED)
    exp_idx = np.sort(rng.choice(np.where(hold)[0], 400, replace=False))
    lime_order = rng.permutation(len(exp_idx))[:100]
    return X, y, veh, cols, ~hold, exp_idx, exp_idx[np.sort(lime_order)]


def fit_models(X, y, idx, cols):
    out = {}
    phys = B.column_indices(cols, B.PHYSICS_KEYS)
    for name in TREES:
        out[name] = B.make_model(name, phys).fit(X[idx], y[idx])
    return out


def shap_matrix(model, Xe):
    c, _ = explain.contributions(model, Xe)
    return c


def mean_abs_all(models, Xe):
    mats = {n: shap_matrix(m, Xe) for n, m in models.items()}
    mats["voting5"] = np.mean([mats[n] for n in TREES], axis=0)
    return mats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--stage", choices=["fit", "report"], required=True)
    ap.add_argument("--max-seconds", type=float, default=0)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    X, y, veh, cols, pool_mask, exp_idx, lime_idx = setup(a.data_dir)
    Xe = X[exp_idx]
    pool_veh = sorted(set(veh[pool_mask]))
    if a.stage == "fit":
        for r in range(N_RESAMPLES):
            path = OUT / f"resample_{r:02d}.npz"
            if path.exists():
                continue
            if a.max_seconds and time.time() - t0 > a.max_seconds:
                print("time limit; stopping before resample", r)
                break
            rng = np.random.RandomState(SEED + 100 + r)
            keep = rng.choice(pool_veh, int(round(0.8 * len(pool_veh))), replace=False)
            idx = np.where(np.isin(veh, keep))[0]
            t = time.time()
            mats = mean_abs_all(fit_models(X, y, idx, cols), Xe)
            np.savez_compressed(path, vehicles=np.array(keep, dtype=str),
                                **{n: np.abs(m).mean(0).astype(np.float32) for n, m in mats.items()})
            print(f"resample {r} done in {time.time() - t:.0f}s", flush=True)
        done = len(list(OUT.glob("resample_*.npz")))
        print(f"{done}/{N_RESAMPLES} resamples stored")
        return
    # ---- report
    models_all = TREES + ["voting5"]
    # E2
    res = [np.load(f) for f in sorted(OUT.glob("resample_*.npz"))]
    assert len(res) == N_RESAMPLES, f"only {len(res)} resamples"
    groups = np.array([explain.group_of(c) for c in cols])
    ug = sorted(set(groups))
    def top(v, k=8): return set(np.argsort(-v)[:k])
    def gtop(v, k=3):
        g = np.array([v[groups == u].sum() for u in ug]); return set(np.argsort(-g)[:k])
    stab, rows = {}, []
    for n in models_all:
        pairs_f = [len(top(res[i][n]) & top(res[j][n])) / 8 for i, j in combinations(range(len(res)), 2)]
        pairs_g = [len(gtop(res[i][n]) & gtop(res[j][n])) / 3 for i, j in combinations(range(len(res)), 2)]
        stab[n] = (np.array(pairs_f), np.array(pairs_g))
        rows.append(dict(model=n, top8_overlap=np.mean(pairs_f), top3_group_overlap=np.mean(pairs_g)))
    E2 = pd.DataFrame(rows).sort_values("top8_overlap", ascending=False)
    E2.round(4).to_csv(OUT / "E2_stability.csv", index=False)
    # bootstrap over resamples (paired): stability recomputed from resampled resample-indices
    rng = np.random.RandomState(SEED)
    R = len(res)
    top_sets = {n: [top(res[i][n]) for i in range(R)] for n in models_all}
    ov = {n: np.array([[len(top_sets[n][i] & top_sets[n][j]) / 8 if i != j else np.nan for j in range(R)] for i in range(R)]) for n in models_all}
    best_single = max(TREES, key=lambda n: np.mean(stab[n][0]))
    def mean_ov(n, pick):
        m = ov[n][np.ix_(pick, pick)]; return np.nanmean(m[pick[:, None] != pick[None, :]]) if len(set(pick)) > 1 else np.nan
    d_best, d_mean = [], []
    for _ in range(2000):
        pick = rng.randint(0, R, R)
        if len(set(pick)) < 2: continue
        v = mean_ov("voting5", pick)
        singles = {n: mean_ov(n, pick) for n in TREES}
        d_best.append(v - singles[best_single]); d_mean.append(v - np.mean(list(singles.values())))
    def verdict(lo, hi, est):
        if lo > 0 and est >= 0.05: return "supported"
        if lo >= -0.05 and hi <= 0.05: return "equivalent"
        return "inconclusive"
    est_b = np.mean(stab["voting5"][0]) - np.mean(stab[best_single][0])
    est_m = np.mean(stab["voting5"][0]) - np.mean([np.mean(stab[n][0]) for n in TREES])
    lo_b, hi_b = np.percentile(d_best, [2.5, 97.5]); lo_m, hi_m = np.percentile(d_mean, [2.5, 97.5])
    H4 = pd.DataFrame([dict(contrast=f"voting5 minus most stable single ({best_single})", delta=est_b, ci_lo=lo_b, ci_hi=hi_b, outcome=verdict(lo_b, hi_b, est_b)),
                       dict(contrast="voting5 minus mean of the five single models", delta=est_m, ci_lo=lo_m, ci_hi=hi_m, outcome=verdict(lo_m, hi_m, est_m))])
    H4.round(4).to_csv(OUT / "H4_contrast.csv", index=False)
    print(E2.round(3).to_string(index=False)); print(H4.round(3).to_string(index=False)); print()
    # fits on the whole pool for E1, E3, E4
    idx = np.where(pool_mask)[0]
    fits = fit_models(X, y, idx, cols)
    mats = mean_abs_all(fits, Xe)
    from sklearn.linear_model import Ridge
    from sklearn.preprocessing import StandardScaler
    sc = StandardScaler().fit(X[idx]); rg = Ridge(alpha=10.0).fit(sc.transform(X[idx]), y[idx])
    mats["ridge"] = explain.contributions(rg, sc.transform(Xe))[0]
    imp = {n: np.abs(m).mean(0) for n, m in mats.items()}
    names = list(imp)
    E1 = pd.DataFrame([dict(a=a_, b=b_, spearman=spearmanr(imp[a_], imp[b_])[0], top8_overlap=len(top(imp[a_]) & top(imp[b_])) / 8)
                       for a_, b_ in combinations(names, 2)])
    E1.round(4).to_csv(OUT / "E1_agreement.csv", index=False)
    print(E1.pivot(index="a", columns="b", values="spearman").round(2).to_string()); print()
    # E4
    tot = {n: imp[n].sum() for n in ["lgbm", "voting5", "ridge"]}
    E4g = pd.DataFrame({n: pd.Series({u: imp[n][groups == u].sum() / tot[n] for u in ug}) for n in tot}).sort_values("voting5", ascending=False)
    E4g.round(4).to_csv(OUT / "E4_groups.csv"); print(E4g.round(3).to_string()); print()
    order = np.argsort(-imp["voting5"])[:10]
    E4f = pd.DataFrame([dict(rank=i + 1, feature=cols[j], meaning=explain.describe_feature(cols[j]), group=explain.group_of(cols[j]),
                             share_voting5=imp["voting5"][j] / tot["voting5"], share_lgbm=imp["lgbm"][j] / tot["lgbm"]) for i, j in enumerate(order)])
    E4f.round(4).to_csv(OUT / "E4_top_features.csv", index=False); print(E4f.round(3).to_string(index=False)); print()
    # E3
    keepx = X[idx][:: max(1, len(idx) // 3000)]
    shap_l = mats["lgbm"]; pos = {int(e): k for k, e in enumerate(exp_idx)}
    rows = []
    for e in lime_idx:
        k = pos[int(e)]
        top6 = explain.top_drivers(shap_l[k], X[e], cols, 6)
        lm = explain.lime_explain(fits["lgbm"], X[e], cols, keepx, k=6, num_samples=1000)
        ag = explain.agreement(top6, lm)
        shared_feat = len({d["feature"] for d in top6} & {i["feature"] for i in lm["items"]})
        rows.append(dict(row=int(e), local_r2=lm["local_r2"], shared_features=shared_feat, shared_same_direction=ag["n_shared"]))
    E3 = pd.DataFrame(rows); E3.to_csv(OUT / "E3_shap_vs_lime.csv", index=False)
    print("E3 LIME vs SHAP (LightGBM, 100 rows): median local R2 %.2f, share with R2>=0.3: %.2f; mean shared features of 6: %.2f; same direction: %.2f"
          % (E3.local_r2.median(), (E3.local_r2 >= 0.3).mean(), E3.shared_features.mean(), E3.shared_same_direction.mean()))


if __name__ == "__main__":
    main()
