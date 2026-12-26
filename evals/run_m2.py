"""M2 evaluation: trip facts against independent references on the held-out vehicles.

Usage: PYTHONPATH=src python evals/run_m2.py --data-dir Dataset/Data [--serving Models/serving]
Gates (docs/stage2/m02-analysis-service.md):
  * distance by integrating speed is within 1 % of an independent reference on the 5 longest real trips. The dataset has no odometer
    column, so two references are computed: the GPS path length (noisy, tends to be longer) and the integral of the GPS receiver's
    Doppler speed. Both are reported; see the note in evals/REPORT.md for how the gate is read
  * the estimated trip total is within 15 % of the measured total on the two largest held-out trips (absolute bias)
  * the facts are deterministic (same input twice gives identical JSON)
Per-vehicle bias and MAE of the trip totals are reported, not gated. The synthetic-trip gates live in tests/test_facts.py.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from fuelco2 import config as C, data
from fuelco2.facts import summarise
from fuelco2.serving import ServingModels
from run_m1 import heldout_frame


def haversine_km(lat: np.ndarray, lon: np.ndarray) -> float:
    lat, lon = np.radians(lat), np.radians(lon)
    a = np.sin(np.diff(lat) / 2) ** 2 + np.cos(lat[:-1]) * np.cos(lat[1:]) * np.sin(np.diff(lon) / 2) ** 2
    return float(np.sum(2 * 6371.0088 * np.arcsin(np.sqrt(a))))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--serving", default="Models/serving")
    ap.add_argument("--out", default="evals/results/m2.json")
    a = ap.parse_args(argv)

    sm = ServingModels(a.serving)
    trips = data.prepare_training_frame(a.data_dir)
    res = {"distance": [], "totals": {}, "gates": {}}

    # --- distance: speed integral against GPS path, five longest trips -----------------------------------------
    long5 = trips.groupby("trip_id").size().sort_values(ascending=False).head(5).index
    for tid in long5:
        g = trips[trips["trip_id"] == tid].sort_values("timestamp")
        speed_km = float((g["Vehicle Speed [km.h-1]"] / 3600).sum())            # 1 Hz
        gps_km = haversine_km(g["Latitude [deg]"].to_numpy(float), g["Longitude [deg]"].to_numpy(float))
        gps_speed_km = float((g["GPS Speed [km.h-1]"] / 3600).sum())              # Doppler speed from the GPS receiver
        res["distance"].append({"trip_id": str(tid), "seconds": int(len(g)), "speed_integral_km": round(speed_km, 3),
                                "gps_path_km": round(gps_km, 3), "gps_speed_integral_km": round(gps_speed_km, 3),
                                "rel_diff": round(abs(speed_km - gps_km) / gps_km, 4),
                                "rel_diff_gps_speed": round(abs(speed_km - gps_speed_km) / gps_speed_km, 4)})

    # --- totals on held-out vehicles --------------------------------------------------------------------------
    rows, det_ok = [], True
    for target in ("co2", "fuel"):
        pr = sm.predictor(target, "estimate")
        test, _ = heldout_frame(pr.bundle, trips, target)
        test = test.reset_index(drop=True)
        test["pred"] = np.clip(pr.model.predict(test[pr.feature_cols].values), 0, None)
        col = C.TARGETS[target]
        for tid, g in test.groupby("trip_id"):
            f1 = summarise(g, target, pr.bundle.get("reference"), g["vehicle_class"].iloc[0])
            if tid == test["trip_id"].iloc[0]:
                det_ok = f1.to_dict() == summarise(g.copy(), target, pr.bundle.get("reference"), g["vehicle_class"].iloc[0]).to_dict()
            measured = float(g[col].clip(lower=0).sum())
            est = f1.totals["estimated_g"]
            rows.append({"target": target, "trip_id": str(tid), "vehicle_id": str(g["vehicle_id"].iloc[0]),
                         "class": g["vehicle_class"].iloc[0], "seconds": int(len(g)), "estimated_g": round(est, 1),
                         "measured_g": round(measured, 1), "bias": round((est - measured) / measured, 4) if measured else None})
    df = pd.DataFrame(rows)
    res["trips"] = rows
    res["per_vehicle"] = [
        {"target": t, "vehicle_id": v, "n_trips": int(len(g)), "mean_bias": round(float(g["bias"].mean()), 4),
         "mae_g": round(float((g["estimated_g"] - g["measured_g"]).abs().mean()), 1)}
        for (t, v), g in df.groupby(["target", "vehicle_id"])]
    largest = {t: df[df["target"] == t].nlargest(2, "seconds") for t in ("co2", "fuel")}
    res["totals"] = {t: {"largest_two_abs_bias": [round(abs(b), 4) for b in g["bias"]], "trips": list(g["trip_id"])} for t, g in largest.items()}

    res["gates"] = {
        "distance_within_1pct_of_gps_path": all(d["rel_diff"] <= 0.01 for d in res["distance"]),
        "distance_within_1pct_of_gps_speed_integral": all(d["rel_diff_gps_speed"] <= 0.01 for d in res["distance"]),
        "largest_two_trip_totals_within_15pct": all(b < 0.15 for t in res["totals"].values() for b in t["largest_two_abs_bias"]),
        "deterministic": bool(det_ok),
    }
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=2))
    print(json.dumps({k: res[k] for k in ("gates", "distance", "totals")}, indent=1))
    return res


if __name__ == "__main__":
    main()
