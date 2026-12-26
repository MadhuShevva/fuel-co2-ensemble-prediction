"""Can the 5-second forecast be improved?  Compares forecast designs on the same rows and splits.

Variants (all LightGBM, tuned parameters, same features unless stated):
  persist      naive: rate at t used as the forecast for t+5 (measured rate; reference only)
  direct       baseline: predict the rate at t+5 directly (the Stage I forecast)
  delta        predict the CHANGE from the current-second estimate, forecast = estimate + change
  window       predict the mean rate over the next 5 s (t+1..t+5) instead of one single second
  window+est   window target with the current-second estimate (out-of-fold) as an extra feature

Each variant is scored against the single-second target (y5) and against the 5-second-mean target (w5),
so they can be compared fairly. Also reported: how often the predicted direction of change is right.

    python scripts/forecast_experiments.py --data-dir Dataset/Data --stride 2
"""
import argparse, json, sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fuelco2 import config as C, data, features, models, splits  # noqa: E402
from fuelco2.evaluate import regression_metrics  # noqa: E402

TUNED = json.loads((ROOT / "results" / "tuned_params.json").read_text())


def lgbm(h):
    return models.make_base("lgbm", **TUNED[f"T+{h}"]["lgbm"])


def build(trips, target):
    hist = target == "fuel"
    f = features.add_features(trips, with_fuel_history=hist, extended=True)
    col = C.TARGETS[target]
    cols_fc = features.feature_columns(f, target)                       # chosen BEFORE adding targets (no leakage)
    g = f.groupby("trip_id")[col]
    f["y0"] = f[col]
    f["y5"] = g.shift(-5)
    f["w5"] = sum(g.shift(-k) for k in range(1, 6)) / 5
    assert not {"y0", "y5", "w5"} & set(cols_fc), "target leaked into features"
    cols_now = [c for c in cols_fc if c != C.FUEL_HISTORY_SIGNAL and not c.startswith("fuel_lag")] if hist else cols_fc
    df = f.dropna(subset=cols_fc + ["y0", "y5", "w5", "trip_id"]).copy()
    return df, cols_fc, cols_now


def direction(pred, true, ref, thr):
    d_true, d_pred = true - ref, pred - ref
    m = np.abs(d_true) > thr
    return float((np.sign(d_pred[m]) == np.sign(d_true[m])).mean()) if m.sum() else float("nan")


def run(trips, target, kind, stride, out):
    df, cols_fc, cols_now = build(trips, target)
    train, test, _, _ = splits.split(df, kind)
    tr = train.iloc[::stride]
    groups = tr["trip_id" if kind == "trip" else "vehicle_id"].values
    # current-second estimate: out-of-fold for training rows, full-train model for test rows
    est_tr = np.zeros(len(tr))
    for a, b in GroupKFold(3).split(tr, groups=groups):
        est_tr[b] = lgbm(0).fit(tr.iloc[a][cols_now].values, tr.iloc[a]["y0"].values).predict(tr.iloc[b][cols_now].values)
    now_model = lgbm(0).fit(tr[cols_now].values, tr["y0"].values)
    est_te = now_model.predict(test[cols_now].values)
    tr = tr.assign(est=est_tr)
    te = test.assign(est=est_te)
    thr = 0.25 * float(te["y5"].mean())

    preds = {"persist": te["y0"].values}
    preds["direct"] = lgbm(5).fit(tr[cols_fc].values, tr["y5"].values).predict(te[cols_fc].values)
    d = lgbm(5).fit(tr[cols_fc + ["est"]].values, (tr["y5"] - tr["est"]).values)
    preds["delta"] = te["est"].values + d.predict(te[cols_fc + ["est"]].values)
    preds["window"] = lgbm(5).fit(tr[cols_fc].values, tr["w5"].values).predict(te[cols_fc].values)
    preds["window+est"] = lgbm(5).fit(tr[cols_fc + ["est"]].values, tr["w5"].values).predict(te[cols_fc + ["est"]].values)
    preds["delta_window"] = te["est"].values + lgbm(5).fit(tr[cols_fc + ["est"]].values, (tr["w5"] - tr["est"]).values).predict(te[cols_fc + ["est"]].values)

    rows = []
    for name, p in preds.items():
        for tgt_name in ("y5", "w5"):
            m = regression_metrics(te[tgt_name].values, p)
            rows.append(dict(target=target, split=kind, variant=name, scored_against=tgt_name, R2=m["R2"], MAE=m["MAE"],
                             direction_hit=direction(np.clip(p, 0, None), te[tgt_name].values, te["est"].values, thr),
                             n_test=len(te)))
    res = pd.DataFrame(rows)
    out.append(res)
    print(res.pivot_table(index="variant", columns="scored_against", values="R2").round(3).to_string(), flush=True)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--stride", type=int, default=2)
    ap.add_argument("--out", default=str(ROOT / "results" / "forecast_experiments.csv"))
    a = ap.parse_args()
    trips = data.prepare_training_frame(a.data_dir)
    out = []
    for target in ("co2", "fuel"):
        for kind in ("trip", "vehicle"):
            print(f"\n== {target} {kind}", flush=True)
            run(trips, target, kind, a.stride, out)
    pd.concat(out).to_csv(a.out, index=False)
    print("saved", a.out)


if __name__ == "__main__":
    main()
