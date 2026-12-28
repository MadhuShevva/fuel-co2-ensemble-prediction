"""SHAP/LIME helpers: plain-language names for every feature, exact additivity of the contributions, group sums."""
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
