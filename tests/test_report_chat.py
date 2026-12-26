"""Tests for the trip report (diagnose.py) and the grounded chat (chat.py)."""
import json

import pytest

from fuelco2 import config as C
from fuelco2.chat import (ChatSession, GREETING_REPLY, OUT_OF_SCOPE_REPLY, RuleBasedClient, rule_based_answer,
                          scope_check, ungrounded_numbers)
from fuelco2.diagnose import analyze
from fuelco2.predict import Predictor
from fuelco2.train import parse, run

FACTS = {
    "headline": "This trip used 412 g of CO2 over 3.2 km (129 g/km).",
    "tone": "mixed",
    "summary": {"target": "CO2", "total_g": 412.0, "distance_km": 3.2, "per_km": 129.0},
    "reliability": {"plain": "On unseen vehicles the model explains about 59% of the variation in the 5-second average."},
    "findings": [
        {"id": "idling", "severity": "high", "title": "Idling took 18% of the trip",
         "detail": "The engine idled for 96 s.", "tip": "Switch the engine off if you stop for more than 60 s."},
        {"id": "data_gaps", "severity": "info", "title": "2 short gaps in the log", "detail": "Gaps of 2 s were filled."},
    ],
    "peak_events": [{"time": "08:03:10", "start_elapsed_s": 190.0, "duration_s": 6, "peak": 3.41, "drivers": [
        {"meaning": "engine load", "effect": 0.8, "direction": "raised"}]}],
}


# --- number guard -----------------------------------------------------------------------------

def test_guard_accepts_numbers_from_facts_and_rounding():
    reply = "You used 412 g, about 129 g/km, and idled for 96 s (18%)."
    assert ungrounded_numbers(reply, FACTS) == []
    assert ungrounded_numbers("Roughly 3.2 km, 129.3 g/km.", FACTS) == []


def test_guard_flags_invented_numbers():
    assert ungrounded_numbers("You used 530 g of CO2.", FACTS) == ["530"]
    assert "47" in ungrounded_numbers("Idling was 47 s.", FACTS)


def test_guard_ignores_list_markers_and_tiny_integers():
    assert ungrounded_numbers("1. Stop idling\n2) Drive smoothly\nTry 3 changes.", FACTS) == []


# --- scope gate -------------------------------------------------------------------------------

@pytest.mark.parametrize("q", ["Why was fuel use high on this trip?", "How reliable is this?", "what can I change to save fuel",
                               "why was it so high?", "What is the best thing I can change here?"])
def test_scope_accepts_domain_questions(q):
    assert scope_check(q) == "ok"


@pytest.mark.parametrize("q", ["hi", "Thanks!", "hello"])
def test_scope_greeting(q):
    assert scope_check(q) == "greeting"


@pytest.mark.parametrize("q", ["What is the capital of France?", "write me a python script", "give me a pasta recipe",
                               "tell me a joke", "who won the cricket match", "tell me a good joke", "explain quantum computing",
                               "how do I change my password", "give me investment advice", "how do I fix my laptop"])
def test_scope_rejects_off_topic(q):
    assert scope_check(q) == "off_topic"


def test_scope_allows_short_follow_up_only_with_history():
    assert scope_check("and the other one?") == "off_topic"
    assert scope_check("and the other one?", has_history=True) == "ok"


# --- rule-based answers and the session -------------------------------------------------------

@pytest.mark.parametrize("q", ["How reliable is this?", "Why was there a peak?", "How can I reduce it?", "tell me about idling",
                               "give me an overview of this trip"])
def test_rule_based_answers_only_use_numbers_in_the_facts(q):
    a = rule_based_answer(q, FACTS)
    assert a.strip() and ungrounded_numbers(a, FACTS) == []


class _Fixed:
    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    def complete(self, system, messages):
        self.calls += 1
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


def test_session_uses_llm_when_grounded():
    c = _Fixed("You used 412 g over 3.2 km.")
    out = ChatSession(FACTS, c).ask("Why was fuel use high?")
    assert out["source"] == "llm" and out["ungrounded"] == []


def test_session_replaces_invented_numbers_with_rule_based_answer():
    c = _Fixed("You used 999 g of CO2, a record.")
    out = ChatSession(FACTS, c).ask("Why was fuel use high?")
    assert out["source"] == "rules" and "999" not in out["answer"] and out["ungrounded"] == ["999"]
    assert c.calls == 2                         # one retry before falling back


def test_session_falls_back_when_the_llm_fails():
    out = ChatSession(FACTS, _Fixed(RuntimeError("network down"))).ask("How reliable is this?")
    assert out["source"] == "rules" and out["answer"]


def test_session_never_calls_the_llm_for_off_topic_or_greetings():
    c = _Fixed("should not be used")
    s = ChatSession(FACTS, c)
    assert s.ask("What is the capital of France?")["answer"] == OUT_OF_SCOPE_REPLY
    assert s.ask("hi")["answer"] == GREETING_REPLY
    assert c.calls == 0


def test_session_maps_model_out_of_scope_marker():
    out = ChatSession(FACTS, _Fixed("OUT_OF_SCOPE")).ask("Why was fuel use high?")
    assert out["source"] == "off_topic" and out["answer"] == OUT_OF_SCOPE_REPLY


def test_session_works_without_any_client():
    out = ChatSession(FACTS, None).ask("How reliable is this?")
    assert out["source"] == "rules"
    assert isinstance(RuleBasedClient(FACTS).complete("", [{"role": "user", "content": "how reliable"}]), str)


# --- trip report ------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def predictor_and_upload(raw_frame, tmp_path_factory):
    tmp = tmp_path_factory.mktemp("report")
    csv_dir = tmp / "Dataset"
    for (cls, exp), g in raw_frame.groupby(["vehicle_class", "experiment_id"]):
        (csv_dir / cls).mkdir(parents=True, exist_ok=True)
        g.drop(columns=["vehicle_class", "vehicle_id", "experiment_id"]).to_csv(csv_dir / cls / f"{exp}.csv", index=False)
    run(parse(["--data-dir", str(csv_dir), "--target", "co2", "--horizon", "5", "--split", "trip", "--model", "lgbm",
               "--features", "long", "--target-kind", "window", "--out-dir", str(tmp / "Models")]))
    predictor = Predictor.load(tmp / "Models" / "Co2" / "lgbm_trip_h5_win.joblib")
    upload = raw_frame[raw_frame["vehicle_id"] == "B"].drop(
        columns=["vehicle_class", "vehicle_id", "experiment_id", "CO2 Rate [g.s-1]", "CO2 Conc. [%]", "CO2 Conc. [ppm]",
                 "CO2 Conc. [mg.m-3]", "CO2 Rate [kg.s-1]", "Latitude [deg]", "Longitude [deg]"])
    return predictor, upload


def test_report_has_the_expected_sections_and_is_json_safe(predictor_and_upload):
    predictor, upload = predictor_and_upload
    report = analyze(predictor, upload, C.VEHICLE_CLASSES[0], with_lime=False)
    f = report.facts
    assert {"headline", "tone", "summary", "reliability", "findings", "peak_events", "driver_groups"} <= set(f)
    json.dumps(f)                                           # must serialise: it goes to the API and to the LLM
    assert f["summary"]["distance_km"] > 0 and f["summary"]["total_g"] > 0
    assert all(x["severity"] in ("high", "medium", "low", "info") for x in f["findings"])


def test_report_shap_adds_up_to_the_prediction(predictor_and_upload):
    predictor, upload = predictor_and_upload
    r = analyze(predictor, upload, C.VEHICLE_CLASSES[0], with_lime=False)
    raw_pred = predictor.model.predict(r.feats[predictor.feature_cols].values.astype(float))
    assert abs((r.contrib.sum(axis=1) + r.base - raw_pred)).max() < 1e-6


def test_chat_over_a_real_report_never_shows_ungrounded_numbers(predictor_and_upload):
    predictor, upload = predictor_and_upload
    facts = analyze(predictor, upload, C.VEHICLE_CLASSES[0], with_lime=False).facts
    session = ChatSession(facts, None)
    for q in ["Give me an overview", "How reliable is this?", "Why was the highest peak so high?", "How can I save fuel?"]:
        out = session.ask(q)
        assert out["answer"] and ungrounded_numbers(out["answer"], facts) == [], q
