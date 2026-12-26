"""Search for a stronger 5-second forecast (results are written up in docs/FORECAST.md).

Protocol
  * every modelling choice is made with grouped cross-validation INSIDE the training split
    (groups = trips for the unseen-trip setting, vehicles for the unseen-vehicle setting);
  * the held-out test split is scored once, in `final_test`;
  * the primary target is the mean rate over the next 5 s ("w5"); the single second t+5 ("y5") is reported too.

This file is a library; the runs themselves are cells/notebooks that import it.
"""
from __future__ import annotations

import pickle
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import GroupKFold

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fuelco2 import config as C, data, features, splits  # noqa: E402

SPD, ACC, RPM, MAF = "Vehicle Speed [km.h-1]", "Acceleration [m.s-2]", "Engine Speed [rpm]", "Mass Air Flow Rate [g.s-1]"
SETTINGS = [(t, k) for t in ("co2", "fuel") for k in ("vehicle", "trip")]
GROUP_COL = {"vehicle": "vehicle_id", "trip": "trip_id"}


# ----------------------------------------------------------------------------- features
def add_long_context(df: pd.DataFrame) -> tuple[pd.DataFrame, list[str], list[str]]:
    """Extra CAUSAL features (current and past seconds of the same trip only).

    Returns (frame, long-context columns, fuel-history columns beyond Stage I's three lags)."""
    g = df.groupby("trip_id")
    new: dict[str, pd.Series] = {}
    src = {"spd": df[SPD], "acc": df[ACC], "rpm": df[RPM], "load": df["engine_load"], "maf": df[MAF]}
    tmp = pd.DataFrame({"trip_id": df["trip_id"], **{f"s_{k}": v for k, v in src.items()}})
    tg = tmp.groupby("trip_id")
    for k in ("spd", "rpm", "load", "maf"):
        for w in (15, 30, 60):
            new[f"lc_{k}_rmax_{w}"] = tg[f"s_{k}"].transform(lambda s, w=w: s.rolling(w, min_periods=1).max())
            new[f"lc_{k}_rmin_{w}"] = tg[f"s_{k}"].transform(lambda s, w=w: s.rolling(w, min_periods=1).min())
    for k in src:
        for w in (90, 120):
            new[f"lc_{k}_rmean_{w}"] = tg[f"s_{k}"].transform(lambda s, w=w: s.rolling(w, min_periods=1).mean())
            new[f"lc_{k}_rstd_{w}"] = tg[f"s_{k}"].transform(lambda s, w=w: s.rolling(w, min_periods=2).std()).fillna(0)
    for w in (5, 10, 15, 30):
        new[f"lc_dspd_{w}"] = df[SPD] - tg["s_spd"].shift(w)
    for w in (10, 30):
        new[f"lc_drpm_{w}"] = df[RPM] - tg["s_rpm"].shift(w)
    flags = pd.DataFrame({
        "trip_id": df["trip_id"],
        "accel": (df[ACC] > 0.3).astype(float), "brake": (df[ACC] < -0.3).astype(float),
        "idle": df["is_idle"].astype(float), "low": (df[SPD] < 20).astype(float),
        "hard": (df["hard_accel"] + df["hard_brake"]).astype(float),
    })
    stopped = df[SPD] < C.STOP_SPEED
    flags["stop_event"] = (stopped & ~stopped.groupby(df["trip_id"]).shift(1, fill_value=False)).astype(float)
    fg = flags.groupby("trip_id")
    for w in (30, 60):
        for k in ("accel", "brake", "idle", "low"):
            new[f"lc_{k}_frac_{w}"] = fg[k].transform(lambda s, w=w: s.rolling(w, min_periods=1).mean())
    new["lc_stops_60"] = fg["stop_event"].transform(lambda s: s.rolling(60, min_periods=1).sum())
    new["lc_hard_60"] = fg["hard"].transform(lambda s: s.rolling(60, min_periods=1).sum())
    if "Altitude [m]" in df:
        for w in (15, 30):
            new[f"lc_dalt_{w}"] = df["Altitude [m]"] - df.groupby("trip_id")["Altitude [m]"].shift(w)
    # fuel-history extras (usable only when the log carries a fuel rate)
    fcol = C.FUEL_HISTORY_SIGNAL
    fuel_new = {}
    fg2 = df.groupby("trip_id")[fcol]
    for w in (15, 30, 60):
        fuel_new[f"lcf_mean_{w}"] = fg2.transform(lambda s, w=w: s.rolling(w, min_periods=1).mean())
    fuel_new["lcf_std_15"] = fg2.transform(lambda s: s.rolling(15, min_periods=2).std()).fillna(0)
    fuel_new["lcf_max_30"] = fg2.transform(lambda s: s.rolling(30, min_periods=1).max())
    fuel_new["lcf_trend_10"] = (fg2.transform(lambda s: s.rolling(5, min_periods=1).mean())
                                - fg2.transform(lambda s: s.shift(5).rolling(5, min_periods=1).mean()))
    allnew = pd.DataFrame({**new, **fuel_new}, index=df.index).fillna(0).astype("float32")
    out = pd.concat([df, allnew], axis=1)
    return out, list(new), list(fuel_new)


def build_frame(trips: pd.DataFrame, target: str) -> dict:
    """Feature frame for one target with all candidate columns and the three target definitions."""
    f = features.add_features(trips, with_fuel_history=True, extended=True)
    base = features.feature_columns(f, target)                 # Stage I inputs (co2: no fuel signal at all)
    f, lc, lcf = add_long_context(f)
    col = C.TARGETS[target]
    g = f.groupby("trip_id")[col]
    f["y0"] = f[col]                                            # current second (reference only)
    f["y5"] = g.shift(-5)                                       # single second t+5
    f["w5"] = sum(g.shift(-k) for k in range(1, 6)) / 5         # mean of t+1 .. t+5
    f["cur_fuel"] = f[C.FUEL_HISTORY_SIGNAL]
    fuel_in = [C.FUEL_HISTORY_SIGNAL] + [c for c in f.columns if c.startswith("fuel_lag")] + lcf
    keep_ids = ["trip_id", "vehicle_id", "vehicle_class", "timestamp", "y0", "y5", "w5"]
    cols = list(dict.fromkeys(keep_ids + base + lc + (fuel_in if target == "co2" else lcf)))
    f = f.dropna(subset=base + ["y5", "w5", "trip_id"]).copy()
    num = [c for c in cols if c not in ("trip_id", "vehicle_id", "vehicle_class", "timestamp")]
    f[num] = f[num].astype("float32")
    # fuel-history columns that exist for the fuel target are part of `base`; for co2 they are the optional extra
    fuel_extra = [c for c in fuel_in if c not in base] if target == "co2" else []
    lcf_cols = lcf if target == "fuel" else []
    return {"frame": f[cols], "base": base, "lc": lc, "lcf": lcf_cols, "fuel_extra": fuel_extra, "target": target}


def load_frames(data_dir: str, cache_dir: str = "/home/claude/forecast_cache", rebuild: bool = False) -> dict:
    cache = Path(cache_dir)
    cache.mkdir(parents=True, exist_ok=True)
    out = {}
    trips = None
    for t in ("co2", "fuel"):
        p = cache / f"frame_{t}.pkl"
        if p.exists() and not rebuild:
            out[t] = pickle.loads(p.read_bytes())
            continue
        if trips is None:
            trips = data.prepare_training_frame(data_dir)
        out[t] = build_frame(trips, t)
        p.write_bytes(pickle.dumps(out[t], protocol=4))
    return out


def split_indices(frame: pd.DataFrame, kind: str) -> tuple[np.ndarray, np.ndarray]:
    """Row positions of the Stage I train and test splits (same seed, same rule)."""
    tr, te, _, _ = splits.split(frame.reset_index(drop=True), kind)
    return tr.index.to_numpy(), te.index.to_numpy()


# ----------------------------------------------------------------------------- scoring
def score(df: pd.DataFrame, pred, prefix: str = "") -> dict:
    p = np.clip(np.asarray(pred, dtype=float), 0, None)
    out = {}
    for name in ("w5", "y5"):
        out[f"{prefix}R2_{name}"] = float(r2_score(df[name], p))
        out[f"{prefix}MAE_{name}"] = float(mean_absolute_error(df[name], p))
    return out


def cv_oof(df: pd.DataFrame, cols: list[str], y_col: str, group_col: str, fit_predict,
           n_splits: int = 5, stride: int = 3) -> tuple[np.ndarray, list[dict]]:
    """Out-of-fold predictions with GroupKFold. `fit_predict(Xtr, ytr, Xte) -> preds`."""
    X = df[cols].to_numpy(dtype=np.float32)
    y = df[y_col].to_numpy(dtype=np.float64)
    groups = df[group_col].to_numpy()
    oof = np.zeros(len(df))
    folds = []
    for k, (a, b) in enumerate(GroupKFold(n_splits).split(X, y, groups)):
        a = a[::stride]
        oof[b] = fit_predict(X[a], y[a], X[b])
        folds.append({"fold": k, **score(df.iloc[b], oof[b])})
    return oof, folds


def cv_summary(df: pd.DataFrame, oof: np.ndarray, folds: list[dict]) -> dict:
    s = score(df, oof)
    f = pd.DataFrame(folds)
    s.update({"fold_R2_w5_mean": float(f["R2_w5"].mean()), "fold_R2_w5_sd": float(f["R2_w5"].std())})
    return s


def timed(fn, *a, **k):
    t0 = time.time()
    r = fn(*a, **k)
    return r, round(time.time() - t0, 1)


# ----------------------------------------------------------------------------- model families
from sklearn.ensemble import ExtraTreesRegressor  # noqa: E402
from sklearn.linear_model import LinearRegression  # noqa: E402
from sklearn.neural_network import MLPRegressor  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

STAGE1_PARAMS = {  # results/tuned_params.json, T+5 (what Stage I used)
    "lgbm": dict(num_leaves=31, n_estimators=300, max_depth=8, learning_rate=0.03),
    "xgb": dict(subsample=0.7, n_estimators=300, max_depth=4, learning_rate=0.05),
    "cat": dict(learning_rate=0.03, l2_leaf_reg=1, iterations=400, depth=4),
}
SPACES = {
    "lgbm": dict(num_leaves=[15, 31, 63, 127], max_depth=[-1, 6, 8, 10], learning_rate=[0.02, 0.03, 0.05, 0.08],
                 n_estimators=[200, 300, 500, 700], min_child_samples=[20, 50, 100, 200], subsample=[0.7, 0.85, 1.0],
                 colsample_bytree=[0.3, 0.5, 0.7, 1.0], reg_lambda=[0, 1, 5, 20]),
    "xgb": dict(max_depth=[3, 4, 6, 8], learning_rate=[0.03, 0.05, 0.08], n_estimators=[200, 300, 500],
                min_child_weight=[1, 5, 20], subsample=[0.6, 0.8, 1.0], colsample_bytree=[0.3, 0.5, 0.7, 1.0],
                reg_lambda=[1, 5, 20]),
    "cat": dict(depth=[4, 6, 8], learning_rate=[0.03, 0.06, 0.1], iterations=[300, 500, 700],
                l2_leaf_reg=[1, 3, 10], rsm=[0.3, 0.6, 1.0]),
}


def sample_params(name: str, rng: np.random.RandomState) -> dict:
    return {k: v[rng.randint(len(v))] for k, v in SPACES[name].items()}


def make_model(name: str, params: dict | None = None, **extra):
    p = dict(params or {})
    if name == "lgbm":
        from lightgbm import LGBMRegressor
        if p.get("subsample", 1.0) < 1.0:
            p["subsample_freq"] = 1
        return LGBMRegressor(random_state=C.SEED, n_jobs=2, verbose=-1, **p, **extra)
    if name == "xgb":
        from xgboost import XGBRegressor
        return XGBRegressor(random_state=C.SEED, n_jobs=2, tree_method="hist", **p, **extra)
    if name == "cat":
        from catboost import CatBoostRegressor
        return CatBoostRegressor(random_seed=C.SEED, verbose=0, thread_count=2, **p, **extra)
    if name == "et":
        return ExtraTreesRegressor(n_estimators=60, min_samples_leaf=10, max_features=0.3, n_jobs=2,
                                   random_state=C.SEED, **p)
    if name == "mlp":
        return make_pipeline(StandardScaler(), MLPRegressor(
            hidden_layer_sizes=(128, 64), early_stopping=True, max_iter=60, n_iter_no_change=6,
            random_state=C.SEED, learning_rate_init=1e-3, alpha=1e-4, **p))
    raise ValueError(name)


def fp_for(name: str, params: dict | None = None, loss: str = "l2", transform: str | None = None):
    """fit_predict closure for `cv_oof`: optional Huber loss (LightGBM) or log1p target."""
    def fp(Xtr, ytr, Xte):
        extra = {}
        if loss == "huber" and name == "lgbm":
            extra = dict(objective="huber", alpha=float(np.std(ytr)) * 0.5)
        m = make_model(name, params, **extra)
        yt = np.log1p(ytr) if transform == "log1p" else ytr
        p = m.fit(Xtr, yt).predict(Xte)
        return np.expm1(p) if transform == "log1p" else p
    return fp


def tune(name: str, d: pd.DataFrame, cols: list[str], group_col: str, n_iter: int, stride: int = 4,
         n_splits: int = 3, seed: int = C.SEED, log=print) -> tuple[dict, pd.DataFrame]:
    """Random search by grouped CV on the training rows; draw 0 is Stage I's parameters (the reference)."""
    rng = np.random.RandomState(seed)
    trace = []
    for i in range(n_iter + 1):
        p = STAGE1_PARAMS[name] if i == 0 else sample_params(name, rng)
        oof, _ = cv_oof(d, cols, "w5", group_col, fp_for(name, p), n_splits, stride)
        r2 = float(r2_score(d["w5"], np.clip(oof, 0, None)))
        trace.append({"draw": i, "R2_w5": r2, **p})
        log(f"   {name} draw {i:2d} R2={r2:.4f} {p}")
    tr = pd.DataFrame(trace)
    best = tr.sort_values("R2_w5", ascending=False).iloc[0]
    params = {k: (None if pd.isna(best[k]) else best[k]) for k in tr.columns if k not in ("draw", "R2_w5")}
    params = {k: (int(v) if isinstance(v, (np.integer,)) or (isinstance(v, float) and float(v).is_integer() and k not in
              ("learning_rate", "subsample", "colsample_bytree", "reg_lambda", "l2_leaf_reg", "rsm")) else v)
              for k, v in params.items() if v is not None}
    return params, tr


def cross_fitted_blend(oofs: dict[str, np.ndarray], y: np.ndarray, groups: np.ndarray, n_splits: int = 5):
    """Non-negative linear blend of out-of-fold predictions, weights fitted on other folds (no self-scoring)."""
    names = list(oofs)
    P = np.clip(np.column_stack([oofs[n] for n in names]), 0, None)
    pred = np.zeros(len(y))
    for a, b in GroupKFold(n_splits).split(P, y, groups):
        lr = LinearRegression(positive=True, fit_intercept=False).fit(P[a], y[a])
        pred[b] = lr.predict(P[b])
    full = LinearRegression(positive=True, fit_intercept=False).fit(P, y)
    return pred, dict(zip(names, map(float, full.coef_)))


def summarize_pred(d: pd.DataFrame, pred: np.ndarray, group_col: str, n_splits: int = 5) -> dict:
    """Pooled and per-fold scores for any out-of-fold prediction vector (same folds as `cv_oof`)."""
    folds = []
    for k, (_, b) in enumerate(GroupKFold(n_splits).split(d, groups=d[group_col].to_numpy())):
        folds.append({"fold": k, **score(d.iloc[b], pred[b])})
    return cv_summary(d, pred, folds)


OOF_DIR = Path("/home/claude/forecast_cache/oof")


def oof_path(target: str, kind: str, cand: str) -> Path:
    OOF_DIR.mkdir(parents=True, exist_ok=True)
    return OOF_DIR / f"{target}_{kind}_{cand}.npy"


def r2_by_cluster_bootstrap(te: pd.DataFrame, pred_a, pred_b, y_col: str, cluster: str = "trip_id",
                            n_boot: int = 2000, seed: int = 0) -> dict:
    """Cluster bootstrap of R2(b) - R2(a): whole trips (or vehicles) are resampled, rows inside are kept."""
    y = te[y_col].to_numpy(float)
    pa, pb = (np.clip(np.asarray(p, float), 0, None) for p in (pred_a, pred_b))
    g, _ = pd.factorize(te[cluster])
    k = int(g.max()) + 1
    cnt = np.bincount(g, minlength=k).astype(float)
    sy, syy = np.bincount(g, y, k), np.bincount(g, y * y, k)
    sea, seb = np.bincount(g, (y - pa) ** 2, k), np.bincount(g, (y - pb) ** 2, k)
    idx = np.random.RandomState(seed).randint(0, k, (n_boot, k))
    n, s1, s2 = cnt[idx].sum(1), sy[idx].sum(1), syy[idx].sum(1)
    sst = s2 - s1 ** 2 / n
    diff = (1 - seb[idx].sum(1) / sst) - (1 - sea[idx].sum(1) / sst)
    point = float(r2_score(y, pb) - r2_score(y, pa))
    lo, hi = np.percentile(diff, [2.5, 97.5])
    return {"gain": point, "ci_lo": float(lo), "ci_hi": float(hi), "share_positive": float((diff > 0).mean()), "clusters": k}
