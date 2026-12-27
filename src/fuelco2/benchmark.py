"""Machinery for the Stage I paper benchmark (see docs/paper/stage1-benchmark-prereg.md).

Three pieces, all deterministic given a seed:

* ``make_folds``: the three split protocols (P1 random rows, P2 unseen trips, P3 unseen vehicles).
* ``run_job``: fit every model on one training fold and store the test predictions, plus the
  inner out-of-fold predictions of the stack members, so that every ensemble can be derived
  afterwards without refitting.
* ``derive_ensembles``: Voting, Stacking, literature-style multi-meta stacking and the new designs
  (N1 regime-gated, N2 physics-anchored) from the stored predictions.

Nothing here reads a score to make a choice; it only fits and stores.
"""
from __future__ import annotations

import time
from typing import Callable

import numpy as np

from . import config as C
from . import models as M

PROTOCOLS = {"P1": ("row", 1), "P2": ("trip_id", 5), "P3": ("vehicle_id", 9)}

STACK_MEMBERS = ["rf", "et", "xgb", "lgbm", "cat", "dt", "lr"]
TREE5 = ["rf", "et", "xgb", "lgbm", "cat"]
PHYS = "phys"
SINGLES = ["ridge", "enet", "knn", "svr", "mlp"]
INNER_FOLDS = 3
SVR_ROWS = 15_000

# Compute-only settings (prereg amendment 2): the Stage I RF/ET settings take 178 s per fit here.
RF_BENCH = dict(n_estimators=100, max_depth=14, min_samples_leaf=5, max_features=0.15)
ET_BENCH = dict(n_estimators=100, max_depth=16, min_samples_leaf=5, max_features=0.15)

PHYSICS_KEYS = ("air_fuel_est", "Mass Air Flow", "maf_per_rpm", "Phi", "x_afe_")
REGIME_KEYS = ("Vehicle Speed [km.h-1]", "Acceleration [m.s-2]", "is_idle", "engine_load", "class_Class I - HEV")


# --------------------------------------------------------------------------- folds
def _assign_groups(group_values: np.ndarray, k: int, rng: np.random.RandomState) -> np.ndarray:
    """Fold index (0..k-1) for every row; whole groups go to one fold, balanced by row count."""
    groups, inv, counts = np.unique(group_values, return_inverse=True, return_counts=True)
    if len(groups) < k:
        raise ValueError(f"need at least {k} groups, got {len(groups)}")
    order = rng.permutation(len(groups))
    load = np.zeros(k, dtype=np.int64)
    fold_of_group = np.empty(len(groups), dtype=np.int64)
    for g in order:
        f = int(np.argmin(load))
        fold_of_group[g] = f
        load[f] += counts[g]
    return fold_of_group[inv]


def make_folds(protocol: str, trip_ids: np.ndarray, vehicle_ids: np.ndarray, repeat: int,
               seed: int = C.SEED) -> list[tuple[np.ndarray, np.ndarray]]:
    """List of (train_idx, test_idx). P1 gives one 80/20 random split per repeat; P2 and P3 give
    5 and 9 folds that cover every row once."""
    unit, k = PROTOCOLS[protocol]
    n = len(trip_ids)
    rng = np.random.RandomState(seed + 1000 * repeat + {"P1": 1, "P2": 2, "P3": 3}[protocol])
    if protocol == "P1":
        perm = rng.permutation(n)
        n_test = int(round(0.2 * n))
        te = np.sort(perm[:n_test])
        tr = np.sort(perm[n_test:])
        return [(tr, te)]
    values = trip_ids if unit == "trip_id" else vehicle_ids
    fold = _assign_groups(np.asarray(values), k, rng)
    return [(np.where(fold != f)[0], np.where(fold == f)[0]) for f in range(k)]


def inner_folds(protocol: str, train_idx: np.ndarray, trip_ids: np.ndarray, vehicle_ids: np.ndarray,
                seed: int) -> list[np.ndarray]:
    """Validation positions (indices into train_idx) for the inner out-of-fold predictions.
    The grouping unit matches the protocol: rows (P1), trips (P2), vehicles (P3)."""
    rng = np.random.RandomState(seed)
    if protocol == "P1":
        fold = rng.permutation(len(train_idx)) % INNER_FOLDS
    else:
        vals = (trip_ids if protocol == "P2" else vehicle_ids)[train_idx]
        fold = _assign_groups(np.asarray(vals), INNER_FOLDS, rng)
    return [np.where(fold == f)[0] for f in range(INNER_FOLDS)]


# --------------------------------------------------------------------------- models
class _Subsample:
    """Fit an estimator on a random subsample of the training rows (for SVR)."""

    def __init__(self, est, rows: int, seed: int):
        self.est, self.rows, self.seed = est, rows, seed

    def fit(self, X, y):
        if len(y) > self.rows:
            idx = np.random.RandomState(self.seed).choice(len(y), self.rows, replace=False)
            X, y = X[idx], y[idx]
        self.est.fit(X, y)
        return self

    def predict(self, X):
        return self.est.predict(X)


class _Columns:
    """Use only some columns (the physics member)."""

    def __init__(self, est, idx):
        self.est, self.idx = est, np.asarray(idx)

    def fit(self, X, y):
        self.est.fit(X[:, self.idx], y)
        return self

    def predict(self, X):
        return self.est.predict(X[:, self.idx])


def make_model(name: str, phys_idx=None, seed: int = C.SEED, quick: bool = False):
    """Un-fitted model with the benchmark settings. ``quick`` shrinks the ensembles for tests only."""
    from sklearn.compose import TransformedTargetRegressor
    from sklearn.ensemble import ExtraTreesRegressor, RandomForestRegressor
    from sklearn.linear_model import ElasticNet, LinearRegression, Ridge
    from sklearn.neighbors import KNeighborsRegressor
    from sklearn.neural_network import MLPRegressor
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.svm import SVR
    from sklearn.tree import DecisionTreeRegressor

    shrink = (lambda d: {**d, "n_estimators": 10}) if quick else (lambda d: d)
    if name == "rf":
        return RandomForestRegressor(random_state=seed, n_jobs=-1, **shrink(RF_BENCH))
    if name == "et":
        return ExtraTreesRegressor(random_state=seed, n_jobs=-1, **shrink(ET_BENCH))
    if name == "rf_full":
        return M.make_base("rf", **M.DEFAULT_PARAMS["rf"])
    if name in ("xgb", "lgbm", "cat"):
        p = dict(M.DEFAULT_PARAMS[name])
        if quick:
            p["n_estimators" if name != "cat" else "iterations"] = 20
        return M.make_base(name, **p)
    if name == "dt":
        return DecisionTreeRegressor(random_state=seed)
    if name == "lr":
        return LinearRegression()
    if name == PHYS:
        return _Columns(make_pipeline(StandardScaler(), Ridge(alpha=1.0)), phys_idx)
    if name == "ridge":
        return make_pipeline(StandardScaler(), Ridge(alpha=10.0))
    if name == "enet":
        return TransformedTargetRegressor(
            regressor=make_pipeline(StandardScaler(), ElasticNet(alpha=0.01, l1_ratio=0.5, max_iter=3000)),
            transformer=StandardScaler())
    if name == "knn":
        return make_pipeline(StandardScaler(), KNeighborsRegressor(n_neighbors=15, n_jobs=-1))
    if name == "svr":
        est = TransformedTargetRegressor(regressor=make_pipeline(StandardScaler(), SVR()),
                                         transformer=StandardScaler())
        return _Subsample(est, 500 if quick else SVR_ROWS, seed)
    if name == "mlp":
        return TransformedTargetRegressor(
            regressor=make_pipeline(StandardScaler(), MLPRegressor(
                hidden_layer_sizes=(128, 64), early_stopping=True, max_iter=30 if quick else 100,
                random_state=seed)),
            transformer=StandardScaler())
    raise ValueError(f"unknown model {name}")


def column_indices(cols: list[str], keys: tuple[str, ...]) -> list[int]:
    return [i for i, c in enumerate(cols) if any(c.startswith(k) or c == k for k in keys)]


def run_job(X: np.ndarray, y: np.ndarray, train_idx: np.ndarray, test_idx: np.ndarray, inner_val: list[np.ndarray],
            cols: list[str], extra: list[str] | None = None, seed: int = C.SEED, quick: bool = False,
            log: Callable[[str], None] = lambda s: None) -> dict[str, np.ndarray]:
    """Fit everything on one training fold. Returns arrays ready for ``np.savez_compressed``."""
    Xtr, ytr, Xte = X[train_idx], y[train_idx], X[test_idx]
    phys_idx = column_indices(cols, PHYSICS_KEYS)
    out: dict[str, np.ndarray] = {
        "train_idx": train_idx, "test_idx": test_idx,
        "y_train": ytr.astype(np.float32), "y_test": y[test_idx].astype(np.float32),
        "regime_cols": np.array([cols[i] for i in column_indices(cols, REGIME_KEYS)]),
    }
    ridx = column_indices(cols, REGIME_KEYS)
    out["regime_train"] = Xtr[:, ridx].astype(np.float32)
    out["regime_test"] = Xte[:, ridx].astype(np.float32)
    for name in STACK_MEMBERS + [PHYS]:
        t = time.time()
        out[f"pred__{name}"] = make_model(name, phys_idx, seed, quick).fit(Xtr, ytr).predict(Xte).astype(np.float32)
        oof = np.zeros(len(ytr), dtype=np.float32)
        for val in inner_val:
            fit_rows = np.setdiff1d(np.arange(len(ytr)), val)
            oof[val] = make_model(name, phys_idx, seed, quick).fit(Xtr[fit_rows], ytr[fit_rows]).predict(Xtr[val])
        out[f"oof__{name}"] = oof
        log(f"{name} {time.time() - t:.0f}s")
    for name in SINGLES + list(extra or []):
        t = time.time()
        out[f"pred__{name}"] = make_model(name, phys_idx, seed, quick).fit(Xtr, ytr).predict(Xte).astype(np.float32)
        log(f"{name} {time.time() - t:.0f}s")
    return out


# --------------------------------------------------------------------------- ensembles
def _ridge(oof, y, test, positive=False, alpha=1.0):
    from sklearn.linear_model import Ridge
    m = Ridge(alpha=alpha, positive=positive).fit(oof, y)
    return m.predict(test), m


def gated_stack(oof, y, regime_tr, regime_te, test, max_depth=3, min_leaf=300, min_rows=200):
    """N1: non-negative stack weights that depend on the operating regime (a depth-3 tree on regime
    inputs decides which weight set a second belongs to). Uses training-fold information only."""
    from sklearn.linear_model import Ridge
    from sklearn.tree import DecisionTreeClassifier

    best = np.abs(oof - y[:, None]).argmin(axis=1)
    tree = DecisionTreeClassifier(max_depth=max_depth, min_samples_leaf=min_leaf, random_state=C.SEED)
    tree.fit(regime_tr, best)
    leaf_tr, leaf_te = tree.apply(regime_tr), tree.apply(regime_te)
    glob = Ridge(alpha=1.0, positive=True).fit(oof, y)
    pred = np.empty(len(test))
    for leaf in np.unique(leaf_te):
        rows = leaf_tr == leaf
        model = Ridge(alpha=1.0, positive=True).fit(oof[rows], y[rows]) if rows.sum() >= min_rows else glob
        sel = leaf_te == leaf
        pred[sel] = model.predict(test[sel])
    return pred


def persistence_gate(train_pred, naive_train, y_train, regime_tr, regime_te, test_pred, naive_te,
                     max_depth=3, min_leaf=300):
    """N3 (window targets): per second, use "stays as now" or the stack, whichever a depth-3 tree on
    regime features says had the smaller error on the training rows (out-of-fold member predictions)."""
    from sklearn.tree import DecisionTreeClassifier

    use_naive = (np.abs(naive_train - y_train) < np.abs(train_pred - y_train)).astype(int)
    if use_naive.min() == use_naive.max():
        return naive_te.copy() if use_naive[0] == 1 else test_pred.copy()
    tree = DecisionTreeClassifier(max_depth=max_depth, min_samples_leaf=min_leaf, random_state=C.SEED)
    tree.fit(regime_tr, use_naive)
    return np.where(tree.predict(regime_te) == 1, naive_te, test_pred)


def derive_ensembles(job: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Every ensemble variant of the benchmark from one job's stored predictions."""
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.linear_model import ElasticNet, Lasso, LinearRegression
    from sklearn.neighbors import KNeighborsRegressor
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from sklearn.tree import DecisionTreeRegressor

    y = job["y_train"].astype(np.float64)
    P = lambda names: np.column_stack([job[f"pred__{n}"] for n in names]).astype(np.float64)  # noqa: E731
    O = lambda names: np.column_stack([job[f"oof__{n}"] for n in names]).astype(np.float64)  # noqa: E731
    out: dict[str, np.ndarray] = {}
    out["voting5"] = P(TREE5).mean(axis=1)
    out["voting_ext"] = P(STACK_MEMBERS).mean(axis=1)
    for label, names in (("stack5", TREE5), ("stack_ext", STACK_MEMBERS), ("stack_ext_phys", STACK_MEMBERS + [PHYS])):
        for pos in (False, True):
            out[label + ("_pos" if pos else "")] = _ridge(O(names), y, P(names), positive=pos)[0]
    # literature-style stacking: several meta-regressors on the same out-of-fold member predictions
    Og, Pg = O(STACK_MEMBERS), P(STACK_MEMBERS)
    metas = {
        "ridge": None,  # same as stack_ext
        "lasso": Lasso(alpha=1e-3, max_iter=5000),
        "enet": ElasticNet(alpha=1e-3, l1_ratio=0.5, max_iter=5000),
        "linear": LinearRegression(),
        "knn": make_pipeline(StandardScaler(), KNeighborsRegressor(n_neighbors=25)),
        "tree": DecisionTreeRegressor(max_depth=6, min_samples_leaf=50, random_state=C.SEED),
        "rf": RandomForestRegressor(n_estimators=50, max_depth=8, min_samples_leaf=20, n_jobs=-1,
                                    random_state=C.SEED),
    }
    for name, meta in metas.items():
        if meta is None:
            out["stackmeta_ridge"] = out["stack_ext"]
        else:
            out[f"stackmeta_{name}"] = meta.fit(Og, y).predict(Pg)
    from lightgbm import LGBMRegressor
    out["stackmeta_lgbm"] = LGBMRegressor(n_estimators=100, num_leaves=15, learning_rate=0.05, verbose=-1,
                                          random_state=C.SEED, n_jobs=-1).fit(Og, y).predict(Pg)
    out["gated_stack"] = gated_stack(Og, y, job["regime_train"], job["regime_test"], Pg)
    if "naive_train" in job:
        pred_pos, meta = _ridge(Og, y, Pg, positive=True)
        out["persistence_gate"] = persistence_gate(
            meta.predict(Og), job["naive_train"].astype(np.float64), y, job["regime_train"], job["regime_test"],
            pred_pos, job["naive_test"].astype(np.float64))
    return out


def r2(y, p) -> float:
    y, p = np.asarray(y, dtype=np.float64), np.asarray(p, dtype=np.float64)
    ss = ((y - y.mean()) ** 2).sum()
    return float(1 - ((y - p) ** 2).sum() / ss) if ss > 0 else float("nan")
