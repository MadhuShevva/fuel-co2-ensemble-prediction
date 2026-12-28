"""M4 diagnosis: findings on constructed trips with injected behaviour, evidence-versus-text lint, tips, language, tone."""
from types import SimpleNamespace

import json

import numpy as np
import pandas as pd
import pytest

from fuelco2 import config as C, diagnose as D
from fuelco2.facts import summarise

from test_facts import build_trip

LABEL = "CO2"
STUB = SimpleNamespace(target="co2", horizon=0, target_kind="point")
REF = {"all": {"mean_rate": 1.0, "p90_rate": 1.5, "per_km": 1.0}}


def findings_for(f: pd.DataFrame, reference=None, label=LABEL):
    """Findings for a constructed trip. The reference defaults to the trip's own per-km rate (so 'in line with typical')."""
    ref = reference
    if ref is None:
        tf0 = summarise(f, "co2")
        ref = {"all": {"mean_rate": tf0.totals["mean_rate_gs"], "p90_rate": tf0.totals["p90_rate_gs"], "per_km": tf0.totals["g_per_km"]}}
    tf = summarise(f, "co2", ref, "Class I - ICEV").to_dict()
    findings, measured = D.build_findings(f, STUB, tf, label, "Class I - ICEV", groups=None)
    return findings, tf


def ids(findings):
    return {x["id"]: x for x in findings}


def clean(seconds=600):
    """No idling, no hard events, steady 50 km/h, nothing special in the first 3 minutes."""
    return build_trip(seconds=seconds, idle=(0, 0), brakes=())


def with_events(kind: str, n: int, seconds=600):
    f = build_trip(seconds=seconds, idle=(0, 0), brakes=())
    acc = f["Acceleration [m.s-2]"].to_numpy().copy()
    for k in range(n):
        acc[30 + 30 * k:33 + 30 * k] = 2.5 if kind == "accel" else -2.5
    f["Acceleration [m.s-2]"] = acc
    f["hard_accel"] = (acc > C.HARD_ACCEL).astype(int)
    f["hard_brake"] = (acc < C.HARD_BRAKE).astype(int)
    return f


# --- each injected behaviour is found, with the right severity ---------------------------------------------

def test_clean_trip_has_nothing_above_info():
    findings, _ = findings_for(clean())
    assert {x["severity"] for x in findings} <= {"info"}
    assert ids(findings)["above_peers"]["title"].endswith("about the same as for similar vehicles")


@pytest.mark.parametrize("idle_s, severity", [(54, "low"), (108, "medium"), (210, "high")])     # 9 %, 18 %, 35 % of 600 s
def test_idling_severity_follows_the_share(idle_s, severity):
    trip = build_trip(idle=(100, 100 + idle_s), brakes=())
    trip.loc[trip["is_idle"] == 1, "pred"] = 0.6                     # a petrol engine idling: a real share of the grams
    findings, _ = findings_for(trip)
    f = ids(findings)["idling"]
    assert f["severity"] == severity
    assert f["evidence"]["idle_seconds"] == idle_s and f["tip"] == D.TIPS["idling"]


def test_idling_that_costs_almost_nothing_is_info_without_a_tip():
    f = build_trip(idle=(100, 310), brakes=())                       # 35 % of the seconds
    f.loc[f["is_idle"] == 1, "pred"] = 0.001                        # engine effectively off, as on a hybrid
    findings, _ = findings_for(f)
    got = ids(findings)["idling"]
    assert got["severity"] == "info" and "tip" not in got and "not treated as a problem" in got["detail"]
    assert D.check_findings(findings) == []


def test_idling_below_the_low_threshold_is_not_reported():
    findings, _ = findings_for(build_trip(idle=(100, 130), brakes=()))      # 5 %
    assert "idling" not in ids(findings)


@pytest.mark.parametrize("n_events, severity", [(4, "low"), (8, "medium"), (16, "high")])     # 2 %, 4 %, 8 % of 600 s
def test_hard_acceleration_severity_follows_the_share(n_events, severity):
    findings, _ = findings_for(with_events("accel", n_events))
    f = ids(findings)["aggressive_driving"]
    assert f["severity"] == severity and f["evidence"]["hard_accel_events"] == n_events


def test_three_events_are_reported_even_when_the_share_is_small():
    findings, _ = findings_for(with_events("accel", 3))                       # 1.5 % of the seconds
    assert ids(findings)["aggressive_driving"]["severity"] == "low"
    findings, _ = findings_for(with_events("accel", 2))
    assert "aggressive_driving" not in ids(findings)


def test_hard_braking_alone_is_not_a_finding():
    findings, _ = findings_for(with_events("brake", 8))
    assert "aggressive_driving" not in ids(findings)


@pytest.mark.parametrize("factor, expected", [(1.5, "medium"), (1.2, "low"), (1.05, None)])
def test_cold_start_severity_follows_the_ratio(factor, expected):
    f = clean()
    f.loc[f["cold_start"] == 1, "pred"] = 1.0 * factor
    findings, _ = findings_for(f)
    got = ids(findings).get("cold_start")
    assert (got["severity"] if got else None) == expected


def test_cold_start_needs_enough_seconds_on_both_sides():
    f = clean(seconds=200)                                                    # only 19 s after the 3-minute mark
    f.loc[f["cold_start"] == 1, "pred"] = 3.0
    findings, _ = findings_for(f)
    assert "cold_start" not in ids(findings)


def test_high_speed_is_reported_at_a_tenth_of_the_trip_and_always_low():
    f = clean()
    f.loc[f.index[:120], "Vehicle Speed [km.h-1]"] = 110.0                    # 20 %
    f["high_speed"] = (f["Vehicle Speed [km.h-1]"] > C.HIGH_SPEED).astype(int)
    findings, _ = findings_for(f)
    assert ids(findings)["high_speed"]["severity"] == "low"
    f.loc[f.index[:120], "Vehicle Speed [km.h-1]"] = 50.0
    f.loc[f.index[:30], "Vehicle Speed [km.h-1]"] = 110.0                     # 5 %
    f["high_speed"] = (f["Vehicle Speed [km.h-1]"] > C.HIGH_SPEED).astype(int)
    findings, _ = findings_for(f)
    assert "high_speed" not in ids(findings)


@pytest.mark.parametrize("ratio, severity", [(1.35, "high"), (1.2, "medium"), (1.0, "info"), (0.7, "info")])
def test_peer_comparison_severity(ratio, severity):
    f = clean()
    tf0 = summarise(f, "co2")
    ref = {"all": {"mean_rate": tf0.totals["mean_rate_gs"] / ratio, "p90_rate": 1.0, "per_km": tf0.totals["g_per_km"] / ratio}}
    findings, _ = findings_for(f, reference=ref)
    got = ids(findings)["above_peers"]
    assert got["severity"] == severity
    if ratio < 0.9:
        assert "lower than for similar vehicles" in got["title"]


def test_no_peer_finding_without_a_reference_for_the_vehicle():
    f = clean()
    tf = summarise(f, "co2").to_dict()
    findings, _ = D.build_findings(f, STUB, tf, LABEL, "Class II", None)
    assert "above_peers" not in ids(findings)


# --- the model against the measurement ---------------------------------------------------------------------

def test_measured_disagreement_and_excess_stretch_are_found():
    f = clean()
    rng = np.random.RandomState(0)
    f["pred"] = 1.0 + 0.3 * np.sin(np.arange(len(f)) / 15) + rng.normal(0, 0.02, len(f))
    meas = f["pred"].to_numpy().copy()
    meas[200:260] += 1.5                                                      # 60 s well above what the model explains
    f[C.TARGETS["co2"]] = meas
    tf = summarise(f, "co2").to_dict()
    findings, measured = D.build_findings(f, STUB, tf, LABEL, "Class I - ICEV", None)
    got = ids(findings)
    assert "excess_emission" in got and got["excess_emission"]["evidence"]["n_windows"] >= 1
    assert got["excess_emission"]["evidence"]["excess_g"] > 50
    assert measured is not None and "model_vs_measured" in got


def test_good_agreement_is_info_and_has_no_excess_stretch():
    f = clean()
    f["pred"] = 1.0 + 0.3 * np.sin(np.arange(len(f)) / 15)
    f[C.TARGETS["co2"]] = f["pred"] + np.random.RandomState(1).normal(0, 0.01, len(f))
    findings, _ = findings_for(f)
    assert ids(findings)["model_vs_measured"]["severity"] == "info"
    assert "excess_emission" not in ids(findings)


# --- data warnings -----------------------------------------------------------------------------------------

def quality(**kw):
    q = {"rows_uploaded": 1000, "rows_used": 950, "share_used": 0.95, "median_step_s": 1.0, "missing_share": {}, "out_of_range": {}}
    q.update(kw)
    return q


def data_findings(**kw):
    out = []
    D._data_findings(out, quality(**kw))
    return ids(out)


def test_clean_data_has_no_warnings():
    assert data_findings() == {}


def test_each_data_problem_is_reported():
    assert data_findings(median_step_s=5.0)["data_sampling"]["severity"] == "high"
    assert "data_missing" in data_findings(missing_share={"Engine Speed [rpm]": 0.4, "Phi": 0.01})
    assert "data_out_of_range" in data_findings(out_of_range={"Vehicle Speed [km.h-1]": 40})
    assert "data_rows_lost" in data_findings(share_used=0.5, rows_used=500)
    assert "data_out_of_range" not in data_findings(out_of_range={"Vehicle Speed [km.h-1]": 3})   # under 1 % of the rows


def test_praise_tone_does_not_hide_a_data_problem():
    f = clean()
    findings, tf = findings_for(f)
    D._data_findings(findings, quality(median_step_s=5.0))
    findings.sort(key=lambda x: D.SEVERITY_ORDER[x["severity"]])
    assert D._tone(findings) == "concern"                                     # a high-severity data warning outranks a good trip
    assert any(x["id"] == "data_sampling" for x in findings)


# --- tone, headline, ordering ------------------------------------------------------------------------------

def test_praise_tone_for_an_efficient_trip():
    f = clean()
    tf0 = summarise(f, "co2")
    ref = {"all": {"mean_rate": tf0.totals["mean_rate_gs"] / 0.9, "p90_rate": 1.0, "per_km": tf0.totals["g_per_km"] / 0.9}}
    findings, _ = findings_for(f, reference=ref)
    assert D._tone(findings) == "praise" and D._headline(findings) == "No major problems found in this trip."


def test_concern_tone_when_a_finding_is_high():
    findings, _ = findings_for(build_trip(idle=(100, 400), brakes=()))        # half of the trip idling
    assert D._tone(findings) == "concern" and "main issue" in D._headline(findings)


def test_findings_are_sorted_by_severity_then_by_grams():
    f = build_trip(idle=(100, 400), brakes=())
    f.loc[f["cold_start"] == 1, "pred"] = 3.0
    findings, _ = findings_for(f)
    assert D.check_findings(findings) == []
    order = [D.SEVERITY_ORDER[x["severity"]] for x in findings]
    assert order == sorted(order) and len(set(order)) > 1


# --- evidence, tips and language ---------------------------------------------------------------------------

def busy_trip():
    """A trip that triggers most findings at once."""
    f = with_events("accel", 16)
    f.loc[f.index[300:420], "Vehicle Speed [km.h-1]"] = 110.0
    f.loc[f.index[450:560], "Vehicle Speed [km.h-1]"] = 0.0
    f.loc[f.index[450:560], "Engine Speed [rpm]"] = 700.0
    f["is_idle"] = ((f["Vehicle Speed [km.h-1]"] < C.IDLE_SPEED) & (f["Engine Speed [rpm]"] < C.IDLE_RPM)).astype(int)
    f["high_speed"] = (f["Vehicle Speed [km.h-1]"] > C.HIGH_SPEED).astype(int)
    f.loc[f["cold_start"] == 1, "pred"] = 2.0
    return f


def test_evidence_numbers_match_the_text():
    findings, _ = findings_for(busy_trip())
    assert len(findings) >= 5
    assert D.check_findings(findings) == []


def test_lint_catches_a_number_that_is_not_in_the_evidence():
    bad = {"id": "idling", "severity": "high", "title": "Idling for 99% of the trip", "detail": "250 s spent idling.",
           "evidence": {"idle_share": 0.18, "idle_seconds": 96}}
    problems = D.check_finding(bad)
    assert any("99" in p for p in problems) and any("250" in p for p in problems)


def test_lint_accepts_percentages_of_shares_and_rounding():
    ok = {"id": "idling", "severity": "low", "title": "Idling for 18% of the trip", "detail": "96 s, about 41 g of CO2 (R2 0.62, 1.5x).",
          "evidence": {"idle_share": 0.183, "idle_seconds": 96, "g": 41.2, "r2": 0.618, "ratio": 1.52}}
    assert D.check_finding(ok) == []


def test_lint_catches_a_tip_outside_the_vetted_list():
    bad = {"id": "idling", "severity": "low", "title": "x", "detail": "y", "evidence": {}, "tip": "Replace the engine."}
    assert any("vetted" in p for p in D.check_finding(bad))


@pytest.mark.parametrize("word", ["fault", "defect", "broken", "failure"])
def test_lint_catches_fault_language(word):
    bad = {"id": "idling", "severity": "low", "title": f"A {word} was found", "detail": "y", "evidence": {}}
    assert any(word in p for p in D.check_finding(bad))
    assert any(word in p for p in D.check_findings([], headline=f"Probable {word}"))


def test_every_tip_in_the_code_is_free_of_fault_language_and_repair_instructions():
    for key, tip in D.TIPS.items():
        low = tip.lower()
        assert not any(w in low for w in D.FORBIDDEN_WORDS), key
        assert not any(w in low for w in ("replace", "repair", "fix the", "tighten", "disassemble")), key


def test_every_finding_id_has_a_tip_or_is_informational():
    findings, _ = findings_for(busy_trip())
    for x in findings:
        assert "tip" in x or x["severity"] in ("info",) or x["id"].startswith("data_") or x["id"] == "model_vs_measured", x["id"]


# --- thresholds are in config and echoed -------------------------------------------------------------------

def test_thresholds_live_in_config_and_are_complete():
    assert set(C.FINDINGS) >= {"peer_ratio", "idle_share", "hard_accel_share", "cold_ratio", "high_speed_share", "excess", "fit", "data"}
    assert C.FINDINGS["idle_share"] == {"low": 0.08, "medium": 0.15, "high": 0.30}


def test_thresholds_are_echoed_in_the_report(predictor_and_upload):
    predictor, upload = predictor_and_upload
    report = D.analyze(predictor, upload, C.VEHICLE_CLASSES[0], with_lime=False)
    assert report.facts["thresholds"] == C.FINDINGS
    assert D.check_findings(report.facts["findings"], report.facts["headline"]) == []



def test_report_has_the_expected_sections_and_is_json_safe(predictor_and_upload):
    predictor, upload = predictor_and_upload
    f = D.analyze(predictor, upload, C.VEHICLE_CLASSES[0], with_lime=False).facts
    assert {"headline", "tone", "summary", "reliability", "findings", "peak_events", "driver_groups"} <= set(f)
    json.dumps(f)                                           # must serialise: it goes to the API and to the LLM
    assert f["summary"]["distance_km"] > 0 and f["summary"]["total_g"] > 0
    assert all(x["severity"] in ("high", "medium", "low", "info") for x in f["findings"])


def test_report_shap_adds_up_to_the_prediction(predictor_and_upload):
    predictor, upload = predictor_and_upload
    r = D.analyze(predictor, upload, C.VEHICLE_CLASSES[0], with_lime=False)
    raw_pred = predictor.model.predict(r.feats[predictor.feature_cols].values.astype(float))
    assert abs((r.contrib.sum(axis=1) + r.base - raw_pred)).max() < 1e-6


# --- recommendations: what to try, tied to the SHAP group effects --------------------------------------------

GROUPS = [{"group": "Vehicle type", "mean_effect": 0.22}, {"group": "Engine load and air flow", "mean_effect": 0.203},
          {"group": "Warm-up and temperature", "mean_effect": 0.068}, {"group": "Engine speed / gear choice", "mean_effect": 0.03},
          {"group": "Acceleration and braking", "mean_effect": -0.002}, {"group": "Road and environment", "mean_effect": 0.0004}]
MOMENT = {"drivers": [{"group": "Engine load and air flow", "direction": "raises"}], "agreement": {"n_shared": 4, "n_lime": 5}}


def test_recommendations_follow_the_shap_effects_largest_first_with_what_driving_cannot_change_last():
    rec = D.recommendations(GROUPS, "CO2 rate", MOMENT)
    got = [(i["group"], i["control"]) for i in rec["items"]]
    assert got[:3] == [("Engine load and air flow", "partly"), ("Warm-up and temperature", "partly"), ("Engine speed / gear choice", "yes")]
    assert got[-1] == ("Vehicle type", "no") and "try" not in rec["items"][-1] and "does not change it" in rec["items"][-1]["note"]
    assert all(i["mean_effect"] > 0 for i in rec["items"])                         # a group that pulls the estimate down is not a thing to fix
    assert [i["group"] for i in rec["items"] if "at_highest_moment" in i] == ["Engine load and air flow"]
    assert rec["lime_at_highest_moment"] == {"n_shared": 4, "n_lime": 5, "agrees": True}


def test_recommendations_report_when_lime_only_partly_agrees_and_cope_without_lime():
    weak = D.recommendations(GROUPS, "CO2 rate", {"drivers": [], "agreement": {"n_shared": 1, "n_lime": 5}})
    assert weak["lime_at_highest_moment"]["agrees"] is False
    assert D.recommendations(GROUPS, "CO2 rate", None)["lime_at_highest_moment"] is None
    assert D.recommendations([{"group": "Something new", "mean_effect": 1.0}], "CO2 rate")["items"] == []          # an unknown group gets no invented advice


def test_recommendation_texts_are_vetted_and_never_promise_a_saving_or_talk_of_faults():
    rec = D.recommendations(GROUPS, "CO2 rate", MOMENT)
    assert D.check_recommendations(rec) == []
    tampered = {"items": [{**rec["items"][0], "try": "Replace the engine and you will save 30% fuel."}]}
    problems = D.check_recommendations(tampered)
    assert any("not in the vetted list" in p for p in problems)
    said = {"items": [{**rec["items"][0], "why": "You will save fuel if the engine fault is repaired."}]}
    assert any("fault" in p for p in D.check_recommendations(said)) and any("promises a saving" in p for p in D.check_recommendations(said))
    assert "not a measured saving" in rec["basis"]


def test_every_group_the_explainer_can_produce_has_a_lever_or_is_deliberately_left_out():
    from fuelco2 import explain
    produced = set(explain.GROUP_OF.values()) if hasattr(explain, "GROUP_OF") else set()
    left_out = set()
    assert produced - set(D.LEVERS) - left_out == set(), produced - set(D.LEVERS)
