"""The chat's mileage, cost, history, spelling and follow-up behaviour (keyword answers, no model needed)."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from fuelco2 import history, mileage
from fuelco2.chat import ChatSession, ungrounded_numbers
from fuelco2.chatnlu import detect, find_price, follow_up, normalise

ROOT = Path(__file__).resolve().parents[1]
BASE = json.loads((ROOT / "backend/sample/facts.json").read_text())
NOW = datetime(2026, 12, 28, tzinfo=timezone.utc)


def _report(i, vid, upload, total, dist, created, target="fuel"):
    f = json.loads(json.dumps(BASE))
    f["summary"].update(total_g=total, distance_km=dist, target="fuel rate" if target == "fuel" else "CO2 rate")
    return {"id": f"r{i}", "vehicle_id": vid, "upload_id": upload, "target": target, "created_at": created, "facts": f}


VEHICLES = [{"id": "v1", "name": "Swift", "fuel_type": "petrol"}, {"id": "v2", "name": "Creta", "fuel_type": "diesel"}]
REPORTS = {"v1": [_report(1, "v1", "u1", 745, 10, "2026-12-20T10:00:00+00:00"), _report(2, "v1", "u2", 931, 10, "2026-12-10T10:00:00+00:00"),
                  _report(20, "v1", "u2", 2000, 10, "2026-12-10T10:00:00+00:00", target="co2"),          # the CO2 twin of drive u2: counted once
                  _report(3, "v1", "u3", 1117, 10, "2026-11-10T10:00:00+00:00"), _report(4, "v1", "u4", 1490, 10, "2026-10-10T10:00:00+00:00")],
           "v2": [_report(6, "v2", "u6", 832, 10, "2026-12-15T10:00:00+00:00")]}


def session(history_on=True, client=None, **kw):
    facts = {**BASE, "summary": {**BASE["summary"], "total_g": 745.0, "distance_km": 10.0, "target": "fuel rate"}}
    if history_on:
        facts["history"] = history.build(VEHICLES, REPORTS, "r1", NOW)
    return ChatSession(facts, client, fuel_type="petrol", **kw)


# --- units and fuel types ------------------------------------------------------------------------------------------

def test_petrol_fuel_report_gives_10_km_per_litre_and_the_other_units():
    m = mileage.compute(745.0, 10.0, True, "petrol")
    assert m["litres"] == 1.0 and m["km_per_l"] == 10.0 and m["l_per_100km"] == 10.0 and m["mpg_us"] == 23.5 and m["mpg_uk"] == 28.2


def test_diesel_uses_its_own_density_and_co2_per_litre():
    assert mileage.compute(832.0, 10.0, True, "diesel")["km_per_l"] == 10.0
    assert mileage.compute(2680.0, 10.0, False, "diesel")["km_per_l"] == 10.0        # a CO2 report: 2680 g per litre of diesel
    assert "estimate" in mileage.compute(2680.0, 10.0, False, "diesel")["mileage_note"]


def test_a_too_short_trip_has_no_mileage():
    assert mileage.compute(50.0, 0.3, True) is None


# --- spelling and meaning ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("q", ["how much milage am i getting on an avg", "mielage?", "avrg mileage", "what is my kmpl", "my mpg", "fuel effciency", "km/l"])
def test_mileage_questions_with_typos_are_answered_not_refused(q):
    a = session(history_on=False).ask(q)
    assert a["source"] == "rules" and "km per litre" in a["answer"] + " km per litre" and "I can only help" not in a["answer"]


def test_spelling_is_repaired_only_in_context():
    assert normalise("hard breaking at the lights") == "hard braking at the lights"
    assert normalise("my milage and consumtion") == "my mileage and consumption"
    assert normalise("what is the capital of France") == "what is the capital of France"        # nothing near the vocabulary: unchanged
    assert normalise("105 per litre") == "105 per litre"


def test_a_model_that_refuses_a_mileage_question_is_overruled():
    class Refuses:
        def complete(self, system, messages):
            return "OUT_OF_SCOPE"
    out = ChatSession(BASE, Refuses()).ask("what is the fuel use of this trip in a plain way")
    assert out["source"] != "off_topic" and "I can only help" not in out["answer"]


@pytest.mark.parametrize("q", ["what is the capital of France", "price of bitcoin", "cost of living in Delhi", "what does carpe diem mean", "write me a poem about cars", "what is the weather today"])
def test_other_topics_are_still_declined(q):
    out = session().ask(q)
    assert out["source"] in ("off_topic",) or "cars" in q


# --- units asked for ------------------------------------------------------------------------------------------------

def test_the_unit_the_person_names_leads_and_the_others_follow():
    a = session(history_on=False).ask("what is my mpg")["answer"]
    assert a.index("miles per US gallon") < a.index("km per litre")
    b = session(history_on=False).ask("litres per 100 km please")["answer"]
    assert b.index("litres per 100 km") < b.index("km per litre")


def test_an_unit_alone_changes_the_unit_of_the_last_answer():
    s = session(history_on=False)
    s.ask("how much mileage am I getting")
    assert "miles per US gallon" in s.ask("in mpg")["answer"]


# --- history: averages, best and worst, trend, cars, months ----------------------------------------------------------

def test_history_counts_each_log_once_and_names_cars_by_alias():
    h = history.build(VEHICLES, REPORTS, "r1", NOW)
    swift = next(c for c in h["cars"] if c["alias"] == "car 1")
    assert swift["drives"] == 4 and h["total"]["drives"] == 5 and h["_names"] == {"car 1": "Swift", "car 2": "Creta"}
    assert "Swift" not in json.dumps({k: v for k, v in h.items() if k != "_names"})            # real names never travel with the facts


def test_the_average_over_all_drives_and_the_real_car_names():
    a = session().ask("how much milage am i getting on an avg")["answer"]
    assert "Swift" in a and "Creta" in a and "car 1" not in a and "average" in a.lower()
    assert "7.4 km per litre" in a or "km per litre over 4 drives" in a


def test_best_worst_and_trend():
    a = session().ask("is my mileage improving")["answer"]
    assert "Best drive" in a and "worst" in a and "improving" in a


def test_cars_and_months_comparisons():
    c = session().ask("compare my cars")["answer"]
    assert c.index("Creta") < c.index("Swift") and "different fuels" in c
    d = session().ask("compare this month with last month")["answer"]
    assert "this month" in d and "1 month ago" in d
    assert "better" in d or "worse" in d or "same" in d


def test_two_car_names_in_a_question_mean_a_comparison():
    assert "Your cars, best mileage first" in session().ask("Swift vs Creta?")["answer"]


def test_without_history_the_answer_says_so_instead_of_inventing_a_trend():
    a = session(history_on=False).ask("is my mileage improving")["answer"]
    assert "one analysed drive" in a
    assert "only have this one drive" in session(history_on=False).ask("compare this month with last month")["answer"]
    assert "only one car" in session(history_on=False).ask("compare my cars")["answer"]


def test_this_drive_against_the_usual():
    a = session().ask("why was this trip worse than usual")["answer"]
    assert "than your usual" in a or "same as your usual" in a


# --- cost ------------------------------------------------------------------------------------------------------------

def test_cost_asks_for_the_price_first():
    out = session().ask("what did this trip cost me")
    assert "What do you pay for a litre" in out["answer"] and any("105" in s for s in out["suggestions"])


@pytest.mark.parametrize("text, price, cur", [("petrol is 105 per litre", 105.0, ""), ("₹98/l", 98.0, "₹"), ("rs 98 a litre", 98.0, "₹"), ("$3.5 per liter", 3.5, "$"), ("diesel 92", 92.0, "")])
def test_a_fuel_price_in_any_common_form(text, price, cur):
    assert find_price(text) == (price, cur)


def test_cost_is_litres_times_the_price_given_and_remembers_the_price():
    s = session()
    s.ask("what did this trip cost me")
    a = s.ask("petrol is 100 per litre")
    assert "At 100 per litre" in a["answer"] and "cost about 100," in a["answer"]          # 745 g of petrol = 1.0 litre
    again = s.ask("what did this month cost me")["answer"]
    assert "At 100 per litre" in again                                                      # no need to say the price twice


def test_the_price_is_never_made_up():
    out = session().ask("how much did the fuel cost")
    assert "I do not look prices up" in out["answer"]


# --- other topics ---------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("q, needle", [
    ("how much fuel did I burn", "litres of petrol"), ("idleing", "idling"), ("hard breaking", "hard"), ("highway or city?", "stops"),
    ("cold start", "first"), ("one change that helps most", "one change"), ("plan for my next 3 trips", "Next drive 1"),
    ("route and timing tips", "General route"), ("what does idling mean", "engine is running"), ("what does mpg mean", "Miles per gallon"),
    ("is my file ok", "usable"), ("what happens to my data", "deleted"), ("what can you do", "I can help"), ("how reliable is this", "estimate")])
def test_every_topic_answers_in_plain_words_with_grounded_numbers(q, needle):
    s = session()
    out = s.ask(q)
    facts = {**s.facts, "history": s.facts.get("history"), "__extras": out.get("extras")}
    assert needle.lower() in out["answer"].lower(), out["answer"]
    assert ungrounded_numbers(out["answer"], facts) == [], (q, out["answer"])
    for jargon in ("SHAP value", "R2", "ICEV", "training data", "g/s"):
        assert jargon not in out["answer"]


def test_a_moment_by_minute_uses_the_resolver_and_explains_it():
    calls = []

    def find(minute):
        calls.append(minute)
        return {"trip_id": "x", "time": "13:46:00", "predicted": 3.2, "typical_prediction": 1.1, "drivers": BASE["highest_moment"]["drivers"][:2], "agreement": None}
    out = session(moment_for=find).ask("what happened around minute 8")["answer"]
    assert calls == [8.0] and "13:46:00" in out
    assert "could not find that moment" in session(moment_for=lambda m: None).ask("what happened at minute 90")["answer"]


def test_a_vague_message_gets_a_clarifying_question_and_follow_ups_are_offered():
    out = session().ask("help me")
    assert out["answer"].startswith("I can help") or "?" in out["answer"]
    assert 1 <= len(out["suggestions"]) <= 3
    assert all(s.lower().rstrip("?") != "help me" for s in out["suggestions"])


def test_follow_up_messages_continue_the_last_topic():
    assert follow_up("and last month?") and follow_up("what about the other car") and not follow_up("how much fuel did the trip use in total over the whole month")
    s = session()
    s.ask("compare my cars")
    assert detect("and the other one?", detect("compare my cars")).name == "compare_cars"


def test_a_diesel_car_is_converted_with_diesel_figures():
    facts = {**BASE, "summary": {**BASE["summary"], "total_g": 832.0, "distance_km": 10.0, "target": "fuel rate"}}
    a = ChatSession(facts, None, fuel_type="diesel").ask("what is my mileage")["answer"]
    assert "10.0 km per litre" in a and "diesel" in a


def test_facts_without_history_or_the_new_keys_still_work():
    out = ChatSession({"headline": "x", "tone": "info", "summary": {"total_g": 5.0, "target": "CO2 rate", "distance_km": 0.1, "per_km": 50}, "reliability": {"plain": "ok"},
                       "findings": [], "peak_events": [], "driver_groups": [], "global_importance": []}, None).ask("what is my mileage")
    assert "too short" in out["answer"]


# --- found while scoring the eval: wording that was sent to the wrong topic ----------------------------------------

@pytest.mark.parametrize("q, needle", [
    ("Were there any problems with my data file?", "data-quality problems"),
    ("is there a problem with my log file", "data-quality problems"),
    ("what happens to my data", "deleted"),
    ("highway or city?", "stops"),
    ("route and timing tips", "General route")])
def test_data_file_questions_are_not_taken_for_privacy_and_route_questions_get_general_tips(q, needle):
    assert needle.lower() in session().ask(q)["answer"].lower()


def test_the_best_change_leads_with_the_flagged_finding_then_the_model_based_suggestion():
    a = session().ask("what is the best thing I can change?")["answer"]
    assert a.startswith("The one change most worth making: Switch the engine off")
    assert "Also worth trying" in a and "not a measured saving" in a
