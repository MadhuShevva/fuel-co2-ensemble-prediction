"""SHAP/LIME helpers (Stage I) and the Stage II explanation payload (M3): names, additivity, group sums, moment payload, LIME limits, cache."""
import json
import time
from pathlib import Path

import numpy as np
import pytest

from fuelco2 import config as C, data, explain, features


def _frame(raw_frame, target="co2", horizon=0):
    trips = data.segment_trips(data.clean(raw_frame, C.TRAINING_REQUIRED))
    return features.build_training_frame(trips, target, horizon, False if horizon == 0 else None, True, "point", False, True)


def _all_profiles(raw_frame):
    trips = data.segment_trips(data.clean(raw_frame, C.TRAINING_REQUIRED))
    for target in ("co2", "fuel"):
        for horizon, kind in ((0, "point"), (5, "point"), (5, "window")):
            for extended, long_ctx, drop_geo in ((False, False, False), (True, False, False), (True, True, True), (True, True, False)):
                _, cols = features.build_training_frame(trips, target, horizon, False if horizon == 0 else None, extended, kind, long_ctx, drop_geo)
                yield (target, horizon, kind, extended, long_ctx, drop_geo), cols


def test_every_feature_has_plain_name_in_all_profiles(raw_frame):
    seen = set()
    for key, cols in _all_profiles(raw_frame):
        for c in cols:
            d, g = explain.describe_feature(c), explain.group_of(c)
            assert d and d != c, (key, c)
            assert not d.startswith(("x_", "lc_")), (key, c, d)
            assert g and g != "Other", (key, c, g)
            seen.add(c)
    assert len(seen) > 60          # the long-context profile alone has over sixty features


@pytest.mark.parametrize("kind", ["lgbm", "rf", "linear"])
def test_shap_contributions_add_up_to_the_prediction(raw_frame, kind):
    df, cols = _frame(raw_frame)
    X, y = df[cols].values.astype(float)[:600], df["y"].values[:600]
    if kind == "lgbm":
        from lightgbm import LGBMRegressor
        model = LGBMRegressor(n_estimators=30, num_leaves=8, verbose=-1).fit(X, y)
    elif kind == "rf":
        from sklearn.ensemble import RandomForestRegressor
        model = RandomForestRegressor(n_estimators=15, max_depth=6, random_state=0).fit(X, y)
    else:
        from sklearn.linear_model import LinearRegression
        model = LinearRegression().fit(X / (np.abs(X).max(0) + 1e-9), y)
        X = X / (np.abs(X).max(0) + 1e-9)
    contrib, base = explain.contributions(model, X[:200])
    assert np.abs(contrib.sum(axis=1) + base - model.predict(X[:200])).max() < 1e-6


def test_group_effects_sum_to_the_mean_total_contribution(raw_frame):
    from lightgbm import LGBMRegressor
    df, cols = _frame(raw_frame)
    X, y = df[cols].values.astype(float)[:600], df["y"].values[:600]
    model = LGBMRegressor(n_estimators=30, num_leaves=8, verbose=-1).fit(X, y)
    contrib, _ = explain.contributions(model, X[:200])
    g = explain.group_effects(contrib, cols, nd=12)
    assert sum(x["mean_effect"] for x in g) == pytest.approx(float(contrib.sum(axis=1).mean()), abs=1e-6)


def test_top_drivers_are_sorted_by_size_and_named(raw_frame):
    from lightgbm import LGBMRegressor
    df, cols = _frame(raw_frame)
    X, y = df[cols].values.astype(float)[:600], df["y"].values[:600]
    model = LGBMRegressor(n_estimators=30, num_leaves=8, verbose=-1).fit(X, y)
    contrib, _ = explain.contributions(model, X[:5])
    d = explain.top_drivers(contrib[0], X[0], cols, k=5)
    assert len(d) == 5 and [abs(x["effect"]) for x in d] == sorted((abs(x["effect"]) for x in d), reverse=True)
    assert all(x["meaning"] and x["group"] != "Other" and x["direction"] in ("raises", "lowers") for x in d)


def test_agreement_counts_shared_features_with_the_same_direction():
    shap_top = [{"feature": "a", "direction": "raises"}, {"feature": "b", "direction": "lowers"}]
    lime = {"items": [{"feature": "a", "direction": "raises"}, {"feature": "b", "direction": "raises"}]}
    assert explain.agreement(shap_top, lime)["n_shared"] == 1


# --- Stage II M3: served bundles, moment payload, contribution cache -------------------------------------

SERVING = Path(__file__).resolve().parents[1] / "Models" / "serving"
# the manifest is committed but the bundles (*.joblib) are not, so the manifest alone does not mean the models are here
HAVE_BUNDLES = (SERVING / "manifest.json").exists() and all(
    (SERVING / e["file"]).exists() for e in json.loads((SERVING / "manifest.json").read_text())["bundles"])


@pytest.mark.skipif(not HAVE_BUNDLES, reason="served bundles are generated, not in git (run `make serving`)")
@pytest.mark.parametrize("target", ["co2", "fuel"])
@pytest.mark.parametrize("task", ["estimate", "forecast"])
def test_shap_additivity_on_served_bundles(target, task):
    from fuelco2.serving import ServingModels
    pr = ServingModels(SERVING).predictor(target, task)
    X = np.asarray(pr.bundle["background"], dtype=float)[:500]
    contrib, base = explain.contributions(pr.model, X)
    assert abs(contrib.sum(axis=1) + base - pr.model.predict(X)).max() < 1e-6


@pytest.mark.skipif(not HAVE_BUNDLES, reason="served bundles are generated, not in git (run `make serving`)")
@pytest.mark.parametrize("target", ["co2", "fuel"])
@pytest.mark.parametrize("task", ["estimate", "forecast"])
def test_served_bundles_have_plain_names_for_every_feature(target, task):
    from fuelco2.serving import ServingModels
    for c in ServingModels(SERVING).predictor(target, task).feature_cols:
        d, g = explain.describe_feature(c), explain.group_of(c)
        assert d and not d.startswith(("x_", "lc_")) and g != "Other", c


@pytest.fixture(scope="module")
def small_model(raw_frame):
    """A quick LightGBM, its feature matrix and exact contributions, for the payload tests."""
    from lightgbm import LGBMRegressor
    df, cols = _frame(raw_frame)
    X, y = df[cols].values.astype(float)[:600], df["y"].values[:600]
    model = LGBMRegressor(n_estimators=30, num_leaves=8, verbose=-1).fit(X, y)
    contrib, base = explain.contributions(model, X)
    return model, X, cols, contrib, base


def _payload(small_model, lime_fn, **kw):
    model, X, cols, contrib, base = small_model
    i = int(np.argmax(model.predict(X)))
    return explain.moment_payload(model, contrib[i], X[i], cols, base, float(model.predict(X[i:i + 1])[0]),
                                  with_lime=True, time_limit_s=kw.get("time_limit_s", 0.3), lime_fn=lime_fn)


def test_moment_payload_schema(small_model):
    model, X, cols, contrib, base = small_model
    i = int(np.argmax(model.predict(X)))
    m = explain.moment_payload(model, contrib[i], X[i], cols, base, float(model.predict(X[i:i + 1])[0]),
                               background=X[:100], with_lime=True, time_limit_s=20)
    assert {"predicted", "typical_prediction", "drivers", "caveat", "lime_status"} <= set(m)
    assert m["caveat"] == explain.CAVEAT and len(m["drivers"]) == 5
    assert {"meaning", "effect", "direction", "group"} <= set(m["drivers"][0])
    json.dumps(m)
    if m["lime_status"] == "ok":
        assert {"local_r2", "items"} <= set(m["lime"]) and "agreement" in m


def test_moment_without_lime_says_so(small_model):
    model, X, cols, contrib, base = small_model
    m = explain.moment_payload(model, contrib[0], X[0], cols, base, 1.0, with_lime=False)
    assert m["lime_status"] == "not requested" and "lime" not in m and "agreement" not in m


def test_lime_timeout_returns_payload_without_lime(small_model):
    t0 = time.time()
    m = _payload(small_model, lambda: time.sleep(2))
    assert time.time() - t0 < 1.5
    assert m["lime_status"].startswith("timed out") and "lime" not in m and m["drivers"]


def test_lime_failure_is_reported_not_raised(small_model):
    def boom():
        raise RuntimeError("no lime")
    m = _payload(small_model, boom)
    assert "RuntimeError" in m["lime_status"] and m["drivers"]


def test_weak_lime_fit_is_flagged_and_agreement_omitted(small_model):
    m = _payload(small_model, lambda: {"local_r2": 0.1, "items": []})
    assert m["lime_status"] == "weak fit" and m["lime"]["weak"] is True and "agreement" not in m


def test_good_lime_fit_adds_agreement(small_model):
    first = _payload(small_model, lambda: {"local_r2": 0.8, "items": []})["drivers"][0]
    fake = {"local_r2": 0.8, "items": [{"feature": first["feature"], "direction": first["direction"], "effect": 0.1}]}
    m = _payload(small_model, lambda: fake)
    assert m["lime_status"] == "ok" and m["agreement"]["n_shared"] == 1


def test_contribution_cache_roundtrip(tmp_path, small_model):
    _, _, cols, contrib, base = small_model
    p = tmp_path / "contrib.npz"
    explain.save_contributions(p, contrib, cols, base)
    c, cols2, base2 = explain.load_contributions(p)
    assert cols2 == cols and base2 == pytest.approx(base)
    assert np.abs(c - contrib).max() < 1e-4                      # float32 storage
    assert p.stat().st_size < contrib.nbytes
