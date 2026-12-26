"""M2 trip facts: constructed trips with known idle, events, gaps and cold start; consistency with the report."""
import json

import numpy as np
import pandas as pd
import pytest

from fuelco2 import config as C, data
from fuelco2.diagnose import analyze
from fuelco2.facts import summarise, runs

from test_report_chat import predictor_and_upload  # noqa: F401  (fixture reuse)


def build_trip(seconds=600, idle=(100, 190), brakes=(250, 300, 350, 400, 450), start="2022-01-01 08:00:00", trip_id="t1", pred_level=1.0):
    """A trip with a known structure: 90 idle seconds, five 3-second hard brakes, nothing else special."""
    t = pd.date_range(start, periods=seconds, freq="s")
    speed = np.full(seconds, 50.0)
    rpm = np.full(seconds, 2000.0)
    acc = np.zeros(seconds)
    speed[idle[0]:idle[1]], rpm[idle[0]:idle[1]] = 0.0, 700.0
    for b in brakes:
        acc[b:b + 3] = -2.5
    f = pd.DataFrame({"trip_id": trip_id, "timestamp": t, "elapsed": np.arange(seconds, dtype=float),
                      "Vehicle Speed [km.h-1]": speed, "Engine Speed [rpm]": rpm, "Acceleration [m.s-2]": acc})
    f["dist_inc"] = f["Vehicle Speed [km.h-1]"] / 3600
    f["is_idle"] = ((speed < C.IDLE_SPEED) & (rpm < C.IDLE_RPM)).astype(int)
    f["hard_accel"] = (acc > C.HARD_ACCEL).astype(int)
    f["hard_brake"] = (acc < C.HARD_BRAKE).astype(int)
    f["high_speed"] = (speed > C.HIGH_SPEED).astype(int)
    f["cold_start"] = (f["elapsed"] <= C.COLD_START_SECONDS).astype(int)
    f["pred"] = np.where(f["is_idle"] == 1, 0.2, pred_level)
    return f


def test_idle_share_known_trip():
    facts = summarise(build_trip(), "co2")
    assert facts.idle["seconds"] == 90
    assert facts.idle["share"] == pytest.approx(90 / 600)
    assert facts.idle["estimated_g_while_idle"] == pytest.approx(90 * 0.2)


def test_event_counts_known_trip():
    facts = summarise(build_trip(), "co2")
    assert len(facts.events["hard_brake"]) == 5
    assert all(e["duration_s"] == 3 and e["peak_value"] == -2.5 for e in facts.events["hard_brake"])
    assert facts.events["hard_accel"] == [] and facts.events["hard_accel_seconds"] == 0


def test_stops_are_counted_once_each():
    facts = summarise(build_trip(), "co2")
    assert facts.speed["stops"] == 1                      # one idle stretch of 90 s is one stop
    assert facts.speed["stops_per_km"] == pytest.approx(1 / facts.totals["distance_km"])


def test_totals_equal_sum_of_estimates_and_distance_integrates_speed():
    f = build_trip()
    facts = summarise(f, "co2")
    assert facts.totals["estimated_g"] == pytest.approx(float(f["pred"].sum()))
    assert facts.totals["distance_km"] == pytest.approx(510 * 50 / 3600)       # 510 s at 50 km/h, 90 s stopped
    assert facts.totals["g_per_km"] == pytest.approx(facts.totals["estimated_g"] / facts.totals["distance_km"])
    assert facts.totals["measured_g"] is None                                  # no measured column: null, not an error


def test_measured_total_when_the_log_has_it():
    f = build_trip()
    f[C.TARGETS["co2"]] = 1.5
    assert summarise(f, "co2").totals["measured_g"] == pytest.approx(900.0)


def test_cold_start_extra_grams():
    f = build_trip()
    f.loc[f["cold_start"] == 1, "pred"] = 2.0
    cs = summarise(f, "co2").cold_start
    assert cs["seconds_in_window"] == 181 and cs["ratio"] > 1
    assert cs["extra_g_vs_warm"] == pytest.approx((cs["mean_rate_cold_gs"] - cs["mean_rate_warm_gs"]) * 181)


def test_short_trip_has_no_cold_start_estimate():
    cs = summarise(build_trip(seconds=100, idle=(10, 20), brakes=(50,)), "co2").cold_start
    assert cs["extra_g_vs_warm"] is None and cs["ratio"] is None


def test_peaks_ranked_by_extra_grams():
    f = build_trip()
    f.loc[300:320, "pred"] = 6.0          # 21 s and 16 s of high output: more than 5 % of the trip, so the 95th percentile sits inside them
    f.loc[500:515, "pred"] = 4.0
    peaks = summarise(f, "co2").peaks
    assert [p["row_start"] for p in peaks] == [300, 500] and peaks[0]["duration_s"] == 21
    assert peaks[0]["extra_g_vs_median"] > peaks[1]["extra_g_vs_median"]


def test_peer_ratios_use_the_class_reference():
    f = build_trip()
    ref = {"all": {"mean_rate": 1.0, "per_km": 100.0, "p90_rate": 2.0}, "Class II": {"mean_rate": 2.0, "per_km": 200.0, "p90_rate": 4.0}}
    peer = summarise(f, "co2", ref, "Class II").peer
    assert peer["class"] == "Class II" and peer["training_mean_rate_gs"] == 2.0
    assert peer["vs_peer_ratio_rate"] == pytest.approx(f["pred"].mean() / 2.0)
    assert summarise(f, "co2", ref, "unknown class").peer["class"] == "all"
    assert summarise(f, "co2").peer is None


def test_fuel_mileage_assumes_petrol_and_co2_has_none():
    f = build_trip()
    m = summarise(f, "fuel").mileage
    assert m["assumption"] == "petrol" and m["l_per_100km"] == pytest.approx(100 * m["litres"] / summarise(f, "fuel").totals["distance_km"])
    assert summarise(f, "co2").mileage is None


def test_two_trips_are_reported_separately():
    a, b = build_trip(trip_id="a"), build_trip(trip_id="b", start="2022-01-01 10:00:00")
    facts = summarise(pd.concat([a, b], ignore_index=True), "co2")
    assert [t["trip_id"] for t in facts.trips] == ["a", "b"] and all(t["duration_s"] == 600 for t in facts.trips)
    assert facts.idle["seconds"] == 180


def test_runs_do_not_join_across_trips_or_long_gaps():
    ids = np.array(["a", "a", "b", "b", "b"])
    ts = pd.to_datetime(["2022-01-01 08:00:00", "2022-01-01 08:00:01", "2022-01-01 08:00:02", "2022-01-01 08:00:03", "2022-01-01 08:00:10"]).to_numpy()
    assert runs(np.ones(5, bool), ids, ts) == [(0, 1), (2, 3), (4, 4)]


def test_gap_makes_a_new_trip_and_a_short_fragment_is_dropped(raw_frame):
    exp = raw_frame[raw_frame["vehicle_id"] == "B"].drop(columns=["vehicle_class", "vehicle_id", "experiment_id"]).reset_index(drop=True)
    # 200 s, 70 s gap, 130 s, 70 s gap, 20 s fragment
    pieces = [exp.iloc[0:200], exp.iloc[270:400], exp.iloc[470:490]]
    broken = pd.concat(pieces, ignore_index=True)
    trips = data.prepare_upload_frame(broken, C.VEHICLE_CLASSES[0])
    assert trips["trip_id"].nunique() == 2
    assert len(trips) == 200 + 130                      # the 20 s fragment is under MIN_TRIP_SECONDS and is dropped


def test_facts_are_deterministic_and_json_roundtrip():
    f = build_trip()
    a, b = summarise(f, "co2").to_dict(), summarise(f.copy(), "co2").to_dict()
    assert a == b
    assert json.loads(json.dumps(a)) == a


def test_report_carries_trip_facts_that_agree_with_its_findings(predictor_and_upload):  # noqa: F811
    predictor, upload = predictor_and_upload
    facts = analyze(predictor, upload, C.VEHICLE_CLASSES[0], with_lime=False).facts
    tf = facts["trip_facts"]
    assert tf["totals"]["estimated_g"] == pytest.approx(facts["summary"]["total_g"], abs=0.06)
    assert tf["totals"]["distance_km"] == pytest.approx(facts["summary"]["distance_km"], abs=0.006)
    idle = next((x for x in facts["findings"] if x["id"] == "idling"), None)
    if idle:
        assert idle["evidence"]["idle_seconds"] == tf["idle"]["seconds"]
    assert tf["quality"]["rows_used"] == facts["summary"]["seconds_analysed"]
