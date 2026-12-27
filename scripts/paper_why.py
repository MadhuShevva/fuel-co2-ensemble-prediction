"""Why do (or don't) ensembles help? A1 ambiguity decomposition, A2 error correlation, A4 regime/class/vehicle breakdown.

Runs on the stored unseen-vehicle (P3) out-of-fold predictions in results/paper/derived/. Exploratory, as registered.
Writes results/paper/why_*.csv.
"""
from pathlib import Path
import glob
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results" / "paper"
TASKS = ["co2_h0", "fuel_h0", "co2_h5", "fuel_h5"]
TREES = ["rf", "et", "xgb", "lgbm", "cat"]
ENS = {"voting5": TREES, "voting_ext": TREES + ["dt", "lr"]}
SHOW = ["ridge", "lgbm", "rf", "rf_full", "voting5", "stack_ext_pos", "gated_stack", "stack_ext_phys_pos"]


def load(task, protocol="P3"):
    parts = [np.load(f) for f in sorted(glob.glob(str(OUT / "derived" / f"{task}_{protocol}_r0_f*.npz")))]
    cat = lambda k: np.concatenate([p[k] for p in parts])
    names = [k[6:] for k in parts[0].files if k.startswith("pred__") and all(k in p.files for p in parts)]
    d = {"y": cat("y_test").astype(float), "veh": cat("vehicle_test_rows"), "trip": cat("trip_test_rows"),
         "regime": np.concatenate([p["regime_test"] for p in parts]), "cols": list(parts[0]["regime_cols"]),
         "pred": {n: cat("pred__" + n).astype(float) for n in names}}
    return d


def main():
    a1, a2, a4, vwin, h2, a5 = [], [], [], [], [], []
    for task in TASKS:
        d = load(task)
        y, P, veh = d["y"], d["pred"], d["veh"]
        mse = {m: np.mean((y - p) ** 2) for m, p in P.items()}
        # A1: exact ambiguity decomposition for equally weighted ensembles
        for ens, members in ENS.items():
            M = np.column_stack([P[m] for m in members])
            mean_member = np.mean((y[:, None] - M) ** 2)
            amb = np.mean((M - M.mean(1, keepdims=True)) ** 2)
            ens_mse = np.mean((y - M.mean(1)) ** 2)
            best_m = min(members, key=lambda m: mse[m])
            a1.append(dict(task=task, ensemble=ens, mean_member_mse=mean_member, ambiguity=amb, ensemble_mse=ens_mse,
                           identity_residual=mean_member - amb - ens_mse, best_member=best_m,
                           best_member_mse=mse[best_m], gain_over_best_member=1 - ens_mse / mse[best_m],
                           ambiguity_share=amb / mean_member))
            # H2: across vehicles, does the gain over the best member rise with ambiguity?
            gains, ambs, vs = [], [], []
            Mb = P[best_m]
            for v in np.unique(veh):
                m = veh == v
                gains.append(1 - np.mean((y[m] - M[m].mean(1)) ** 2) / np.mean((y[m] - Mb[m]) ** 2))
                ambs.append(np.mean((M[m] - M[m].mean(1, keepdims=True)) ** 2) / np.mean((y[m] - Mb[m]) ** 2))
                vs.append(v)
            rho = spearmanr(ambs, gains)[0]
            h2.append(dict(task=task, ensemble=ens, spearman_rho=rho, n_vehicles=len(vs),
                           vehicles_where_ensemble_beats_best_member=int(np.sum(np.array(gains) > 0))))
        # A2: error correlation
        E = pd.DataFrame({m: y - P[m] for m in TREES + ["dt", "lr", "ridge", "phys", "mlp"] if m in P})
        C = E.corr()
        tree_pairs = [C.loc[a, b] for i, a in enumerate(TREES) for b in TREES[i + 1:]]
        a2.append(dict(task=task, mean_corr_tree_pairs=np.mean(tree_pairs), min_corr_tree_pairs=np.min(tree_pairs),
                       mean_corr_tree_vs_ridge=np.mean([C.loc[m, "ridge"] for m in TREES]),
                       mean_corr_tree_vs_mlp=np.mean([C.loc[m, "mlp"] for m in TREES]),
                       corr_lgbm_ridge=C.loc["lgbm", "ridge"]))
        # A4: regimes
        cols, R = d["cols"], d["regime"]
        speed, acc, idle, hev = R[:, cols.index("Vehicle Speed [km.h-1]")], R[:, cols.index("Acceleration [m.s-2]")], \
            R[:, cols.index("is_idle")] > 0.5, R[:, cols.index("class_Class I - HEV")] > 0.5
        regime = np.where(idle, "idle", np.where(acc > 0.3, "accelerating", np.where(acc < -0.3, "decelerating", "cruising")))
        for name, mask in [("idle", regime == "idle"), ("accelerating", regime == "accelerating"),
                           ("decelerating", regime == "decelerating"), ("cruising", regime == "cruising"),
                           ("HEV", hev), ("ICEV", ~hev), ("all", np.ones(len(y), bool))]:
            row = dict(task=task, group=name, share_of_rows=float(mask.mean()))
            for m in SHOW:
                if m in P and mask.sum() > 50:
                    row["rmse_" + m] = float(np.sqrt(np.mean((y[mask] - P[m][mask]) ** 2)))
            a4.append(row)
        # shared bias: share of each model's MSE that is the vehicle-level mean error (common to all members)
        for m in ["ridge", "lgbm", "rf", "voting5", "stack_ext_pos"]:
            e = y - P[m]
            bias = pd.Series(e).groupby(veh).transform("mean").values
            a5.append(dict(task=task, model=m, mse=float(np.mean(e ** 2)), vehicle_bias_share=float(np.mean(bias ** 2) / np.mean(e ** 2))))
        # per-vehicle wins of the best stack against the best single models
        sse = {m: pd.Series((y - P[m]) ** 2).groupby(veh).sum() for m in SHOW if m in P}
        for rival in ["lgbm", "rf_full", "ridge"]:
            vwin.append(dict(task=task, rival=rival, vehicles_stack_better=int((sse["stack_ext_pos"] < sse[rival]).sum()),
                             vehicles=int(len(sse[rival]))))
    pd.DataFrame(a1).to_csv(OUT / "why_A1_ambiguity.csv", index=False)
    pd.DataFrame(a2).to_csv(OUT / "why_A2_error_corr.csv", index=False)
    pd.DataFrame(a4).to_csv(OUT / "why_A4_regimes.csv", index=False)
    pd.DataFrame(vwin).to_csv(OUT / "why_A4_vehicle_wins.csv", index=False)
    pd.DataFrame(a5).to_csv(OUT / "why_A5_vehicle_bias.csv", index=False)
    pd.DataFrame(h2).to_csv(OUT / "why_H2_gain_vs_ambiguity.csv", index=False)
    pd.set_option("display.width", 220)
    print(pd.DataFrame(a1).round(4).to_string(index=False)); print()
    print(pd.DataFrame(a2).round(3).to_string(index=False)); print()
    print(pd.DataFrame(h2).round(3).to_string(index=False)); print()
    print(pd.DataFrame(vwin).to_string(index=False)); print()
    print(pd.DataFrame(a5).pivot(index="model", columns="task", values="vehicle_bias_share").round(3).to_string()); print()
    a4 = pd.DataFrame(a4)
    print(a4[a4.task.isin(["co2_h0", "co2_h5"])].round(3).to_string(index=False))


if __name__ == "__main__":
    main()
