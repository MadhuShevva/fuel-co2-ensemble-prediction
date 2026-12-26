"""M3 explanations: additivity, plain names everywhere, group sums, moment payload, LIME limits, contribution cache."""
import json
import time
from pathlib import Path

import numpy as np
import pytest

from fuelco2 import config as C, data, explain, features
from fuelco2.diagnose import analyze

from test_report_chat import predictor_and_upload  # noqa: F401  (fixture reuse)

SERVING = Path(__file__).resolve().parents[1] / "Models" / "serving"
# the manifest is committed but the bundles (*.joblib) are not, so the manifest alone does not mean the models are here
HAVE_BUNDLES = (SERVING / "manifest.json").exists() and all((SERVING / e["file"]).exists() for e in json.loads((SERVING / "manifest.json").read_text())["bundles"])


# --- additivity -------------------------------------------------------------------------------

def test_shap_additivity_on_a_quick_trained_bundle(predictor_and_upload):  # noqa: F811
    predictor, upload = predictor_and_upload
    r = analyze(predictor, upload, C.VEHICLE_CLASSES[0], with_lime=False)
    raw_pred = predictor.model.predict(r.feats[predictor.feature_cols].values.astype(float))
    assert abs(r.contrib.sum(axis=1) + r.base - raw_pred).max() < 1e-6


@pytest.mark.skipif(not HAVE_BUNDLES, reason="served bundles are generated, not in git (run training first)")
@pytest.mark.parametrize("target", ["co2", "fuel"])
@pytest.mark.parametrize("task", ["estimate", "forecast"])
def test_shap_additivity_on_served_bundles(target, task):
    from fuelco2.serving import ServingModels
    pr = ServingModels(SERVING).predictor(target, task)
    X = np.asarray(pr.bundle["background"], dtype=float)[:500]
    contrib, base = explain.contributions(pr.model, X)
    assert abs(contrib.sum(axis=1) + base - pr.model.predict(X)).max() < 1e-6


# --- naming ----------------------------------------------------------------------------------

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


@pytest.mark.skipif(not HAVE_BUNDLES, reason="served bundles are generated, not in git")
def test_served_bundles_have_plain_names_for_every_feature():
    import joblib
    for p in SERVING.glob("*/*.joblib"):
        for c in joblib.load(p)["feature_cols"]:
            assert explain.group_of(c) != "Other", (p.name, c)
            assert not explain.describe_feature(c).startswith(("x_", "lc_")), (p.name, c)


# --- group effects ---------------------------------------------------------------------------

def test_group_effects_sum(predictor_and_upload):  # noqa: F811
    predictor, upload = predictor_and_upload
    r = analyze(predictor, upload, C.VEHICLE_CLASSES[0], with_lime=False)
    g = explain.group_effects(r.contrib, predictor.feature_cols, nd=12)
    assert sum(x["mean_effect"] for x in g) == pytest.approx(float(r.contrib.sum(axis=1).mean()), abs=1e-6)


# --- moment payload --------------------------------------------------------------------------

def _row(predictor_and_upload):
    predictor, upload = predictor_and_upload
    r = analyze(predictor, upload, C.VEHICLE_CLASSES[0], with_lime=False)
    i = int(r.feats["pred"].idxmax())
    return predictor, r, i


def test_moment_payload_schema(predictor_and_upload):  # noqa: F811
    predictor, r, i = _row(predictor_and_upload)
    m = r.moment(r.feats.loc[i, "trip_id"], float(r.feats.loc[i, "elapsed"]), with_lime=True)
    assert {"trip_id", "elapsed_s", "time", "predicted", "typical_prediction", "drivers", "caveat", "lime_status"} <= set(m)
    assert m["caveat"] == explain.CAVEAT and len(m["drivers"]) == 5
    assert {"meaning", "effect", "direction", "group"} <= set(m["drivers"][0])
    json.dumps(m)
    if m["lime_status"] == "ok":
        assert {"local_r2", "items"} <= set(m["lime"]) and "agreement" in m


def test_moment_without_lime_says_so(predictor_and_upload):  # noqa: F811
    predictor, r, i = _row(predictor_and_upload)
    m = r.moment(r.feats.loc[i, "trip_id"], float(r.feats.loc[i, "elapsed"]), with_lime=False)
    assert m["lime_status"] == "not requested" and "lime" not in m and "agreement" not in m


def _payload(predictor_and_upload, lime_fn):
    predictor, r, i = _row(predictor_and_upload)
    cols = predictor.feature_cols
    return explain.moment_payload(predictor.model, r.contrib[i], r.feats.loc[i, cols].values.astype(float), cols, r.base,
                                  r.feats.loc[i, "pred"], with_lime=True, time_limit_s=0.3, lime_fn=lime_fn)


def test_lime_timeout_returns_payload_without_lime(predictor_and_upload):  # noqa: F811
    t0 = time.time()
    m = _payload(predictor_and_upload, lambda: time.sleep(2))
    assert time.time() - t0 < 1.5
    assert m["lime_status"].startswith("timed out") and "lime" not in m and m["drivers"]


def test_lime_failure_is_reported_not_raised(predictor_and_upload):  # noqa: F811
    def boom():
        raise RuntimeError("no lime")
    m = _payload(predictor_and_upload, boom)
    assert "RuntimeError" in m["lime_status"] and m["drivers"]


def test_weak_lime_fit_is_flagged_and_agreement_omitted(predictor_and_upload):  # noqa: F811
    m = _payload(predictor_and_upload, lambda: {"local_r2": 0.1, "items": []})
    assert m["lime_status"] == "weak fit" and m["lime"]["weak"] is True and "agreement" not in m


def test_good_lime_fit_adds_agreement(predictor_and_upload):  # noqa: F811
    predictor, r, i = _row(predictor_and_upload)
    first = r.moment(r.feats.loc[i, "trip_id"], float(r.feats.loc[i, "elapsed"]), with_lime=False)["drivers"][0]
    fake = {"local_r2": 0.8, "items": [{"feature": first["feature"], "direction": first["direction"], "effect": 0.1}]}
    m = _payload(predictor_and_upload, lambda: fake)
    assert m["lime_status"] == "ok" and m["agreement"]["n_shared"] == 1


# --- contribution cache ----------------------------------------------------------------------

def test_contribution_cache_roundtrip(tmp_path, predictor_and_upload):  # noqa: F811
    predictor, r, _ = _row(predictor_and_upload)
    p = tmp_path / "contrib.npz"
    explain.save_contributions(p, r.contrib, predictor.feature_cols, r.base)
    c, cols, base = explain.load_contributions(p)
    assert cols == predictor.feature_cols and base == pytest.approx(r.base)
    assert np.abs(c - r.contrib).max() < 1e-4                      # float32 storage
    assert p.stat().st_size < r.contrib.nbytes
