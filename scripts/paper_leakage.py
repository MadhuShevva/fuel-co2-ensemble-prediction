"""H1a and H1b: how much a random split inflates scores, and whether it changes the model ranking.

Reads results/paper/per_vehicle.csv (P1 random rows, P2 unseen trips, P3 unseen vehicles). Writes
results/paper/leakage.csv and results/paper/leakage_tau.csv. Kendall tau intervals: vehicle-cluster bootstrap, 1000 resamples.
"""
from pathlib import Path
import sys
import numpy as np
import pandas as pd
from scipy.stats import kendalltau

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import paper_stats as S  # noqa: E402

HIGH_CAP = ["rf", "et", "xgb", "lgbm", "cat", "knn", "dt"]
LINEAR = ["ridge", "enet", "lr"]


def per_protocol_r2(df, weights=None):
    out = {}
    for prot in ["P1", "P2", "P3"]:
        d = df[df.protocol == prot]
        models, veh, sse, sae, ys, have = S.cube(d, S.TASKS)
        w = np.ones((1, len(veh))) if weights is None else weights[prot]
        r2 = S.r2_weighted(sse, ys, w)                       # [b, m, t, r]
        out[prot] = pd.DataFrame(r2.mean(axis=(2, 3)), columns=models).T if False else (models, r2.mean(axis=(2, 3)))
    return out


def main():
    df = pd.read_csv(ROOT / "results" / "paper" / "per_vehicle.csv")
    common = sorted(set.intersection(*[set(df[df.protocol == p].model) for p in ["P1", "P2", "P3"]])
                    - {"naive", "persistence_gate"})
    tab = {}
    for prot in ["P1", "P2", "P3"]:
        d = df[(df.protocol == prot) & df.model.isin(common)]
        models, veh, sse, sae, ys, have = S.cube(d, S.TASKS)
        tab[prot] = pd.Series(S.r2_weighted(sse, ys, np.ones((1, len(veh))))[0].mean(axis=(1, 2)), index=models)
    t = pd.DataFrame(tab)
    t["drop_P1_to_P3"] = t.P1 - t.P3
    t["drop_P1_to_P2"] = t.P1 - t.P2
    t["drop_P2_to_P3"] = t.P2 - t.P3
    t = t.sort_values("P3", ascending=False)
    t.round(4).to_csv(ROOT / "results" / "paper" / "leakage.csv")
    pd.set_option("display.width", 200)
    print(t.round(3).to_string())
    print("\nmonotone P1>P2>P3 for", int(((t.P1 > t.P2) & (t.P2 > t.P3)).sum()), "of", len(t), "models")
    hc = t.loc[[m for m in HIGH_CAP if m in t.index], "drop_P1_to_P3"]
    li = t.loc[[m for m in LINEAR if m in t.index], "drop_P1_to_P3"]
    print(f"mean drop P1->P3: high-capacity {hc.mean():.3f} ({', '.join(hc.index)}); linear {li.mean():.3f} ({', '.join(li.index)})")
    # Kendall tau between rankings, vehicle-cluster bootstrap
    rng = np.random.RandomState(S.SEED)
    vehicles = sorted(df.vehicle.unique())
    V = len(vehicles)
    cubes = {}
    for prot in ["P1", "P2", "P3"]:
        d = df[(df.protocol == prot) & df.model.isin(common)]
        cubes[prot] = S.cube(d, S.TASKS)
        assert len(cubes[prot][1]) == V
    W = np.stack([np.bincount(rng.randint(0, V, V), minlength=V) for _ in range(1000)]).astype(float)
    r = {p: S.r2_weighted(c[2], c[4], np.vstack([np.ones((1, V)), W])).mean(axis=(2, 3)) for p, c in cubes.items()}
    rows = []
    for a, b in [("P1", "P3"), ("P1", "P2"), ("P2", "P3")]:
        taus = np.array([kendalltau(r[a][i], r[b][i])[0] for i in range(len(W) + 1)])
        rows.append((f"{a} vs {b}", taus[0], *np.percentile(taus[1:], [2.5, 97.5])))
    tau = pd.DataFrame(rows, columns=["pair", "tau", "lo", "hi"])
    tau.round(3).to_csv(ROOT / "results" / "paper" / "leakage_tau.csv", index=False)
    print(tau.round(3).to_string(index=False))
    # which model is best under each protocol (full-sample)
    for p in ["P1", "P2", "P3"]:
        print(p, "top 5:", ", ".join(f"{m} {v:.3f}" for m, v in t[p].sort_values(ascending=False).head(5).items()))


if __name__ == "__main__":
    main()
