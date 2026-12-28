"""Serving layer (M1): manifest integrity, output shapes, baseline, no fuel input for CO2."""
import shutil

import numpy as np
import pytest

from fuelco2 import config as C
from fuelco2.serving import ServingModels, write_manifest, sha256
from fuelco2.train import parse, run


@pytest.fixture(scope="module")
def serving_root(raw_frame, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("serving")
    csv_dir = tmp / "Dataset"
    for (cls, exp), g in raw_frame.groupby(["vehicle_class", "experiment_id"]):
        (csv_dir / cls).mkdir(parents=True, exist_ok=True)
        g.drop(columns=["vehicle_class", "vehicle_id", "experiment_id"]).to_csv(csv_dir / cls / f"{exp}.csv", index=False)
    models = tmp / "Models"
    for horizon, kind, src, dst in [(0, "point", "lgbm_vehicle_h0", "lgbm_vehicle_h0"),
                                    (5, "window", "lgbm_vehicle_h5_win", "lgbm_vehicle_h5_win")]:
        run(parse(["--data-dir", str(csv_dir), "--target", "co2", "--horizon", str(horizon), "--split", "vehicle",
                   "--model", "lgbm", "--features", "long", "--target-kind", kind, "--out-dir", str(models)]))
    root = tmp / "serving" / "Co2"
    root.mkdir(parents=True)
    for name in ("lgbm_vehicle_h0", "lgbm_vehicle_h5_win"):
        shutil.copy(models / "Co2" / f"{name}.joblib", root / f"{name}.joblib")
    write_manifest(tmp / "serving")
    return tmp / "serving"


@pytest.fixture(scope="module")
def upload(raw_frame):
    return raw_frame[raw_frame["vehicle_id"] == "B"].drop(
        columns=["vehicle_class", "vehicle_id", "experiment_id", "Latitude [deg]", "Longitude [deg]"])


def test_manifest_hash_matches_files(serving_root):
    m = ServingModels(serving_root)
    assert {b["task"] for b in m.manifest["bundles"]} == {"estimate", "forecast"}
    for b in m.manifest["bundles"]:
        assert sha256(serving_root / b["file"]) == b["sha256"]


def test_changed_bundle_fails_verification(serving_root, tmp_path):
    shutil.copytree(serving_root, tmp_path / "s")
    with open(tmp_path / "s" / "Co2" / "lgbm_vehicle_h0.joblib", "ab") as f:
        f.write(b"x")
    with pytest.raises(ValueError, match="manifest"):
        ServingModels(tmp_path / "s")


def test_estimate_and_forecast_shapes_and_columns(serving_root, upload):
    m = ServingModels(serving_root)
    est = m.estimate(upload, "co2", C.VEHICLE_CLASSES[0])
    fc = m.forecast(upload, "co2", C.VEHICLE_CLASSES[0])
    assert {"trip_id", "timestamp", "estimate_gs", "model_version"} <= set(est.columns)
    assert {"window_start", "window_end", "forecast_gs", "stays_as_now_gs", "baseline_source"} <= set(fc.columns)
    assert len(est) > 100 and len(fc) > 100
    assert (est["estimate_gs"] >= 0).all() and (fc["forecast_gs"] >= 0).all()
    assert ((fc["window_end"] - fc["window_start"]).dt.total_seconds() == 4).all()   # t+1 .. t+5


def test_forecast_baseline_is_measured_current_rate_when_log_has_it(serving_root, upload):
    m = ServingModels(serving_root)
    fc = m.forecast(upload, "co2", C.VEHICLE_CLASSES[0])
    assert (fc["baseline_source"] == "measured").all()
    truth = upload.assign(timestamp=__import__("pandas").to_datetime(upload["DateTime"]))
    joined = fc.merge(truth[["timestamp", "CO2 Rate [g.s-1]"]], on="timestamp")
    assert np.allclose(joined["stays_as_now_gs"], joined["CO2 Rate [g.s-1]"].clip(lower=0), equal_nan=True)


def test_forecast_baseline_falls_back_to_estimate_without_measured_rate(serving_root, upload):
    m = ServingModels(serving_root)
    no_truth = upload.drop(columns=[c for c in upload.columns if c.startswith("CO2") or c.startswith("Fuel Rate")])
    fc = m.forecast(no_truth, "co2", C.VEHICLE_CLASSES[0])
    assert (fc["baseline_source"] == "estimated").all()
    assert fc["stays_as_now_gs"].notna().all()


def test_co2_serving_never_requires_fuel_columns(serving_root, upload):
    m = ServingModels(serving_root)
    for task in ("estimate", "forecast"):
        pr = m.predictor("co2", task)
        # `air_fuel_est` is a physics feature from air flow and Phi, not a fuel-rate signal; fuel-history features start with `fuel_`
        assert not [c for c in pr.feature_cols if "Fuel Rate" in c or c.startswith("fuel_")]
        assert not pr.needs_fuel_history


def test_forecast_without_gps_columns(serving_root, upload):
    m = ServingModels(serving_root)
    assert not [c for c in upload.columns if "Latitude" in c or "Longitude" in c]
    assert len(m.forecast(upload, "co2", C.VEHICLE_CLASSES[0])) > 0


def test_reliability_and_version_report_what_the_bundle_says(serving_root):
    m = ServingModels(serving_root)
    r = m.reliability("co2", "forecast")
    assert r["split"] == "vehicle" and r["r2"] is not None and any("5-second" in c for c in r["cautions"])
    v = m.version()
    assert len(v["bundles"]) == 2
