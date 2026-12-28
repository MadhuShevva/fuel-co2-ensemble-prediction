"""The keyword answers behind the chat: mileage, cost, trips, cars, months, idling, plans, glossary, privacy and so on.

`respond` takes the repaired question, what it was understood to mean (chatnlu.Intent) and the report's facts, and returns
{"text", "extras", "suggest"} or None when the older keyword answers in chat.py should take it. Every number in the text comes from
the facts, or is worked out here and returned in `extras` so the grounding check can see it. Nothing is invented: a figure that is
not there is asked for (a fuel price) or said to be missing (only one drive uploaded).
"""
from __future__ import annotations

import re

from . import mileage as ml
from .chatnlu import Intent

UNIT_NAMES = {"km_per_l": "km per litre", "l_per_100km": "litres per 100 km", "mpg_us": "miles per US gallon", "mpg_uk": "miles per UK gallon"}

GLOSSARY = {
    "idling": "Idling means the engine is running while the car is not going anywhere, for example at a red light or in a queue. It burns fuel and covers no distance.",
    "cold start": "A cold start is the first few minutes after starting a cold engine. The engine runs richer then, so it uses a little more fuel until it warms up.",
    "co2": "CO2 is carbon dioxide, the gas released when fuel burns. Burning one litre of petrol releases about 2.3 kg of it and one litre of diesel about 2.7 kg, so less fuel always means less CO2.",
    "g/km": "Grams per kilometre is how much CO2 (or fuel) was used for each kilometre driven. Lower is better, and it lets you compare drives of different lengths.",
    "grams per second": "Grams per second is how fast fuel or CO2 was being used at one moment. A higher number means the engine was working harder at that moment.",
    "km/l": "Kilometres per litre (km/l) is how far you travel on one litre of fuel. Higher is better. Litres per 100 km is the same thing the other way round, where lower is better.",
    "l/100": "Litres per 100 km is how many litres you burn to drive 100 km. Lower is better. It is the same measure as km per litre, written the other way round.",
    "mpg": "Miles per gallon (mpg) is how many miles you travel on one gallon of fuel. Higher is better. A US gallon is about 3.8 litres and a UK gallon about 4.5 litres, so the two give different numbers.",
    "shap": "SHAP is the method the app uses to show which factors (for example how hard the engine was working) pushed the fuel use or CO2 up or down at a given moment.",
    "lime": "LIME is a second, independent method for explaining the same moment. When it agrees with the first one, you can trust the explanation more.",
    "similar vehicles": "Similar vehicles means other cars of the same kind that the model learned from. Your drive is compared with their typical fuel use to show whether it was high or low.",
    "reliable": "Reliability says how closely the model followed real fuel use or CO2 on cars it had never seen. A single number is always an estimate, not a measurement.",
}
_TERM_RX = {
    "idling": r"idl", "cold start": r"cold", "co2": r"co2|carbon", "g/km": r"g ?/ ?km|grams per k", "grams per second": r"g ?/ ?s\b|grams per second",
    "km/l": r"km ?/ ?l|kmpl|km per l", "l/100": r"l ?/ ?100|per 100", "mpg": r"mpg|miles per gallon", "shap": r"shap", "lime": r"lime",
    "similar vehicles": r"similar (car|vehicle)s?|peer", "reliable": r"reliab|accura|r2|r squared",
}


def _r1(x) -> float:
    return round(float(x), 1)


def drives(n: int) -> str:
    return f"{n} drive" if n == 1 else f"{n} drives"


def when(m: int) -> str:
    return "this month" if m == 0 else "1 month ago" if m == 1 else f"{m} months ago"


def fmt(kml: float, unit: str | None, extras: dict) -> str:
    """One mileage figure in the unit the person asked for; the number shown is registered so the grounding check accepts it."""
    unit = unit or "km_per_l"
    v = {"km_per_l": kml, "l_per_100km": 100 / kml, "mpg_us": kml * ml.KM_PER_L_TO_MPG_US, "mpg_uk": kml * ml.KM_PER_L_TO_MPG_UK}[unit]
    extras.setdefault("shown", []).append(_r1(v))
    return f"{_r1(v)} {UNIT_NAMES[unit]}"


def _also(kml: float, unit: str | None, extras: dict) -> str:
    others = [u for u in ("km_per_l", "l_per_100km", "mpg_us") if u != (unit or "km_per_l")][:2]
    return " or ".join(fmt(kml, u, extras) for u in others)


def _cars(facts: dict) -> list[dict]:
    return (facts.get("history") or {}).get("cars") or []


def _label(facts: dict, car: dict) -> str:
    return car["alias"] if len(_cars(facts)) > 1 else "your car"


def _fuel_word(facts: dict) -> str:
    cars = _cars(facts)
    ft = (cars[0]["fuel_type"] if cars else facts["summary"].get("fuel_type")) or "petrol"
    return "diesel" if ft == "diesel" else "petrol"


def _out(text: str, extras: dict | None = None, suggest: list[str] | None = None) -> dict:
    return {"text": text, "extras": extras or {}, "suggest": suggest or []}


def _need_distance(s: dict) -> dict | None:
    if s.get("km_per_l"):
        return None
    return _out("This drive is too short (under half a kilometre) to work out mileage reliably, so I won't guess. "
                "Upload a longer drive and I can tell you.", suggest=["How reliable is this report?", "What can you help me with?"])


# --- topics ----------------------------------------------------------------------------------------------------------

def mileage_answer(facts: dict, it: Intent) -> dict:
    s, h = facts["summary"], facts.get("history")
    ex: dict = {}
    short = _need_distance(s)
    unit = it.unit
    parts = []
    if short and not (h and h["total"]["km_per_l"]):
        return short
    if s.get("km_per_l"):
        trips = "these trips" if s.get("trips", 1) > 1 else "this drive"
        parts.append(f"For {trips} ({s['distance_km']} km) you got about {fmt(s['km_per_l'], unit, ex)}, "
                     f"which is {_also(s['km_per_l'], unit, ex)}.")
    if h and h["total"]["drives"] > 1:
        cars = h["cars"]
        if len(cars) == 1:
            c = cars[0]
            parts.append(f"Across all {c['drives']} of your drives ({c['distance_km']} km) your average is {fmt(c['km_per_l'], unit, ex)}.")
        else:
            lines = [f"- {c['alias']}: {fmt(c['km_per_l'], unit, ex)} over {drives(c['drives'])} ({c['distance_km']} km)" for c in cars]
            parts.append("Your average for each car:\n" + "\n".join(lines))
        v = h.get("this_drive_vs_usual")
        if v:
            pct = abs(v["percent_difference"])
            if pct < 3:
                parts.append("This drive is about the same as your usual.")
            else:
                parts.append(f"This drive is {pct}% {'better' if v['percent_difference'] > 0 else 'worse'} than your usual of {fmt(v['km_per_l_usual'], unit, ex)}.")
                ex.setdefault("shown", []).append(pct)
    else:
        parts.append("This is the only drive I have for this car so far, so there is no average yet. Upload more drives and I can show your average and trend.")
    if s.get("mileage_note"):
        parts.append(s["mileage_note"])
    sug = ["How has my mileage changed over time?", "What did this drive cost me?", "How can I get better mileage?"] if h else \
          ["What did this drive cost me?", "Why was fuel use high on this trip?", "How can I get better mileage?"]
    return _out("\n".join(parts), ex, sug)


def trend_answer(facts: dict, it: Intent) -> dict:
    h = facts.get("history")
    ex: dict = {}
    if not h or h["total"]["drives"] < 2:
        return _out("I only have one analysed drive so far, so there is no trend to show yet. Upload more drives of the same car and I will show your best and "
                    "worst drive and whether your mileage is improving.", suggest=["How much mileage am I getting?", "How can I get better mileage?"])
    lines = []
    for c in h["cars"]:
        who = _label(facts, c)
        b, w = c["best_drive"], c["worst_drive"]
        line = (f"{who[0].upper() + who[1:]}: {drives(c['drives'])}, average {fmt(c['km_per_l'], it.unit, ex)}. Best drive {fmt(b['km_per_l'], it.unit, ex)} ({when(b['months_ago'])}), "
                f"worst {fmt(w['km_per_l'], it.unit, ex)} ({when(w['months_ago'])}).")
        if c["trend"] == "improving":
            line += f" Your mileage is improving: the newer drives are about {abs(c['trend_change_percent'])}% better than the older ones."
            ex.setdefault("shown", []).append(abs(c["trend_change_percent"]))
        elif c["trend"] == "getting worse":
            line += f" Your mileage is getting worse: the newer drives are about {abs(c['trend_change_percent'])}% worse than the older ones."
            ex.setdefault("shown", []).append(abs(c["trend_change_percent"]))
        elif c["trend"] == "steady":
            line += " Your mileage has been steady."
        else:
            line += " There are too few drives to call a trend yet."
        lines.append(line)
    return _out("\n".join(lines), ex, ["Compare this month with last month", "Why was this drive worse than usual?", "What is the one change that helps most?"])


def cars_answer(facts: dict, it: Intent) -> dict:
    h = facts.get("history")
    ex: dict = {}
    cars = (h or {}).get("cars") or []
    if len(cars) < 2:
        peer = next((f for f in facts["findings"] if f["id"] == "above_peers"), None)
        txt = "You have only one car with analysed drives, so there is nothing to compare it with yet. Add another car under Vehicles and upload a drive for it."
        if peer:
            txt += f"\nWhat I can do is compare this drive with similar vehicles: {peer['title']}. {peer['detail']}"
        return _out(txt, suggest=["How much mileage am I getting?", "How can I get better mileage?"])
    ranked = sorted(cars, key=lambda c: -c["km_per_l"])
    lines = [f"- {c['alias']} ({c['fuel_type']}): {fmt(c['km_per_l'], it.unit, ex)} over {drives(c['drives'])} ({c['distance_km']} km)" for c in ranked]
    top, low = ranked[0], ranked[-1]
    gap = round(100 * (top["km_per_l"] - low["km_per_l"]) / low["km_per_l"], 0)
    ex.setdefault("shown", []).append(gap)
    txt = "Your cars, best mileage first:\n" + "\n".join(lines) + f"\n{top['alias']} goes about {gap:.0f}% further on a litre than {low['alias']}."
    if len({c["fuel_type"] for c in cars}) > 1:
        txt += " They use different fuels, so a litre is not the same price or CO2, and cost per kilometre is a fairer comparison."
    return _out(txt, ex, ["What does a drive cost me?", "How can I get better mileage?", "Compare this month with last month"])


def months_answer(facts: dict, it: Intent) -> dict:
    h = facts.get("history")
    ex: dict = {}
    if not h:
        return _out("I only have this one drive, so I cannot compare months yet. Upload drives from different weeks or months and I will compare them.",
                    suggest=["How much mileage am I getting?", "How can I get better mileage?"])
    car = next((c for c in h["cars"] if c["this_car"]), h["cars"][0])
    by = {m["months_ago"]: m for m in car["by_month"]}
    a, b = (it.month if it.month is not None else 0), (1 if it.month in (None, 0) else 0)
    if it.month is not None and it.month >= 1:
        a, b = it.month, 0
    ma, mb = by.get(a), by.get(b)
    who = _label(facts, car)
    if not ma or not mb:
        have = ", ".join(when(m) for m in sorted(by))
        return _out(f"I do not have drives for both {when(a)} and {when(b)} for {who}. I have drives from: {have}.", ex, ["How has my mileage changed over time?"])
    lo, hi = sorted([(a, ma), (b, mb)])      # (months_ago, data): the smaller months_ago is the newer one
    newer, older = lo[1], hi[1]
    pct = round(100 * (newer["km_per_l"] - older["km_per_l"]) / older["km_per_l"], 1)
    ex.setdefault("shown", []).append(abs(pct))
    words = "about the same" if abs(pct) < 3 else f"{abs(pct)}% {'better' if pct > 0 else 'worse'}"
    txt = (f"For {who}, {when(lo[0])}: {fmt(newer['km_per_l'], it.unit, ex)} over {drives(newer['drives'])} ({newer['distance_km']} km). "
           f"{when(hi[0]).capitalize()}: {fmt(older['km_per_l'], it.unit, ex)} over {drives(older['drives'])} ({older['distance_km']} km). "
           f"So {when(lo[0])} is {words}.")
    return _out(txt, ex, ["How has my mileage changed over time?", "What did this month cost me?", "What is the one change that helps most?"])


def vs_usual_answer(facts: dict, it: Intent) -> dict:
    h = facts.get("history")
    ex: dict = {}
    v = (h or {}).get("this_drive_vs_usual")
    reasons = [f for f in facts["findings"] if f["severity"] in ("high", "medium") and f["id"] != "above_peers"][:2]
    why = "\n".join(f"- {f['title']}. {f['detail']}" for f in reasons)
    if not v:
        txt = "I have no earlier drives of this car to compare with, so I cannot say if this one was worse than usual."
        peer = next((f for f in facts["findings"] if f["id"] == "above_peers"), None)
        if peer:
            txt += f" Against similar vehicles: {peer['title']}. {peer['detail']}"
        if why:
            txt += "\nWhat stood out in this drive:\n" + why
        return _out(txt, ex, ["How can I get better mileage?", "How reliable is this report?"])
    pct = abs(v["percent_difference"])
    ex.setdefault("shown", []).extend([pct, v["rank"], v["out_of"]])
    head = (f"This drive got {fmt(v['km_per_l_this'], it.unit, ex)}, "
            + ("about the same as your usual" if pct < 3 else f"{pct}% {'better' if v['percent_difference'] > 0 else 'worse'} than your usual")
            + f" of {fmt(v['km_per_l_usual'], it.unit, ex)}. It ranks {v['rank']} out of {v['out_of']} drives for this car.")
    txt = head + (("\nWhat stood out in this drive:\n" + why) if why else "")
    return _out(txt, ex, ["How can I get better mileage?", "What is the one change that helps most?"])


def fuel_used_answer(facts: dict, it: Intent) -> dict:
    s, h = facts["summary"], facts.get("history")
    ex: dict = {}
    if not s.get("litres"):
        return _need_distance(s) or _out("This report has no fuel total.")
    fuel = _fuel_word(facts)
    txt = (f"This drive used about {s['litres']} litres of {fuel} over {s['distance_km']} km, which released about {s['co2_kg']} kg of CO2 "
           f"({s['per_km']:.0f} grams for every kilometre).")
    if h and h["total"]["drives"] > 1:
        t = h["total"]
        txt += f"\nAcross all {t['drives']} of your drives ({t['distance_km']} km) that comes to about {t['litres']} litres and {t['co2_kg']} kg of CO2."
    if s.get("mileage_note") and "estimate" in s["mileage_note"]:
        txt += "\n" + s["mileage_note"]
    return _out(txt, ex, ["What did this drive cost me?", "How much mileage am I getting?", "How can I cut fuel and CO2?"])


def cost_answer(facts: dict, it: Intent, price: tuple[float, str] | None) -> dict:
    s, h = facts["summary"], facts.get("history")
    if price is None:
        return _out("What do you pay for a litre of fuel? Tell me, for example \"petrol is 105 per litre\", and I will work out what this drive cost "
                    "(and your month, if you have more drives). I do not look prices up, so the answer is only as good as the price you give.",
                    suggest=["Petrol is 105 per litre", "Petrol is 100 per litre", "How much mileage am I getting?"])
    if not s.get("litres"):
        return _need_distance(s) or _out("This report has no fuel total.")
    p, cur = price
    ex: dict = {"price": [_r1(p)], "shown": []}
    c = ml.cost(s["litres"], s["distance_km"], p, cur)
    ex["cost"] = c
    sym = cur or ""
    amt = f"{sym}{c['amount']:.0f}" if c["amount"] >= 100 else f"{sym}{c['amount']:.1f}"
    txt = f"At {sym}{p:g} per litre, this drive ({s['litres']} litres over {s['distance_km']} km) cost about {amt}, or {sym}{c['per_km']:.2f} for every kilometre."
    if not cur:
        txt += " (In whatever currency your price was in.)"
    idle = (facts.get("trip_facts") or {}).get("idle") or {}
    if idle.get("litres"):
        ic = ml.cost(idle["litres"], s["distance_km"], p, cur)
        ex["idle_cost"] = ic
        txt += f"\nStanding with the engine running used about {idle['litres']} litres, which is about {sym}{ic['amount']:.1f} of that."
    if h:
        this_month = next((m for c_ in h["cars"] for m in c_["by_month"] if m["months_ago"] == 0), None)
        if this_month and this_month["drives"] > 1:
            mc = ml.cost(this_month["litres"], this_month["distance_km"], p, cur)
            ex["month_cost"] = mc
            txt += f"\nThis month so far ({this_month['drives']} drives, {this_month['distance_km']} km, {this_month['litres']} litres) you have spent about {sym}{mc['amount']:.0f}."
    return _out(txt, ex, ["How can I cut this cost?", "How much mileage am I getting?", "What is the one change that helps most?"])


def idling_answer(facts: dict, it: Intent, price: tuple[float, str] | None) -> dict | None:
    f = next((x for x in facts["findings"] if x["id"] == "idling"), None)
    idle = (facts.get("trip_facts") or {}).get("idle") or {}
    if not f and not idle:
        return None
    ex: dict = {}
    if f:
        txt = f"{f['title']}. {f['detail']}"
    else:
        txt = f"The engine was idling for {idle['share'] * 100:.0f}% of the drive."
        ex["shown"] = [round(idle["share"] * 100)]
    if idle.get("litres"):
        txt += f" That wasted about {idle['litres']} litres of fuel."
        if price:
            ic = ml.cost(idle["litres"], 0, price[0], price[1])
            ex["idle_cost"] = ic
            txt += f" At {price[1]}{price[0]:g} per litre that is about {price[1]}{ic['amount']:.1f}."
    if f and f.get("tip"):
        txt += " " + f["tip"]
    return _out(txt, ex, ["What did this drive cost me?", "What is the one change that helps most?", "How can I get better mileage?"])


def aggressive_answer(facts: dict, it: Intent) -> dict | None:
    f = next((x for x in facts["findings"] if x["id"] == "aggressive_driving"), None)
    ev = ((facts.get("trip_facts") or {}).get("events")) or {}
    if not f:
        n = ev.get("hard_accel_count"), ev.get("hard_brake_count")
        if n[0] is None:
            return None
        return _out(f"I counted {n[0]} hard accelerations and {n[1]} hard brakings in this drive, which is not enough to change fuel use noticeably.",
                    {"shown": [n[0], n[1]]}, ["How can I get better mileage?"])
    txt = f"{f['title']}. {f['detail']}"
    if ev.get("hard_accel_count") is not None and str(ev["hard_accel_count"]) not in f["title"]:
        txt += f" I counted {ev['hard_accel_count']} hard accelerations and {ev['hard_brake_count']} hard brakings."
    if f.get("tip"):
        txt += " " + f["tip"]
    return _out(txt, {}, ["What is the one change that helps most?", "What did this drive cost me?"])


def speed_answer(facts: dict, it: Intent) -> dict | None:
    sp = (facts.get("trip_facts") or {}).get("speed")
    if not sp:
        return None
    ex = {"shown": [round(sp["stops_per_km"], 1)]}
    txt = (f"Your average speed was {sp['mean_speed_kmh']:.1f} km/h with {sp['stops']} stops ({sp['stops_per_km']:.1f} for every kilometre).")
    if sp["stops_per_km"] >= 1.5:
        txt += " That is stop-and-go city driving, which uses more fuel per kilometre than steady driving because the car keeps slowing down and speeding up again."
    if sp.get("high_speed_share"):
        txt += f" About {sp['high_speed_share'] * 100:.0f}% of the drive was at high speed (over 90 km/h), where fuel use per kilometre rises again."
        ex["shown"].append(round(sp["high_speed_share"] * 100))
    elif sp["stops_per_km"] < 1.5:
        txt += " That is mostly steady driving, which is the easiest on fuel."
    return _out(txt, ex, ["Any route or timing tips?", "How can I get better mileage?"])


def cold_answer(facts: dict, it: Intent) -> dict | None:
    f = next((x for x in facts["findings"] if x["id"] == "cold_start"), None)
    cs = (facts.get("trip_facts") or {}).get("cold_start")
    if f:
        return _out(f"{f['title']}. {f['detail']} {f.get('tip', '')}".strip(), {}, ["Any route or timing tips?", "How can I get better mileage?"])
    if not cs:
        return None
    pct = round((cs["ratio"] - 1) * 100)
    ex = {"shown": [pct, cs["seconds_in_window"]]}
    txt = (f"In the first {cs['seconds_in_window']} seconds after starting, the engine used " +
           ("about the same as" if abs(pct) < 5 else f"about {abs(pct)}% {'more' if pct > 0 else 'less'} than") +
           " it did once warm, so the cold start did not change this drive much.")
    return _out(txt, ex, ["Any route or timing tips?", "How can I get better mileage?"])


def plan_answer(facts: dict, it: Intent) -> dict:
    rec = facts.get("recommendations") or {}
    items = [i for i in rec.get("items", []) if i["control"] != "no" and i.get("try")]
    tips = [(i["try"], i["why"]) for i in items]
    for f in facts["findings"]:
        if f.get("tip") and f["severity"] in ("high", "medium") and f["tip"] not in [t for t, _ in tips]:
            tips.append((f["tip"], f["title"] + "."))
    tips = tips[:3]
    if not tips:
        return _out("Nothing in this drive stands out as worth changing, so keep driving the way you do. Upload a few more drives and I will build a plan from the trends.",
                    suggest=["How much mileage am I getting?"])
    lines = [f"Next drive {i}: {t}" if i == 1 else f"Drive {i}: {t}" for i, (t, _) in enumerate(tips, 1)]
    txt = ("A simple plan, one change at a time so you can see what works:\n" + "\n".join(lines) +
           "\nAfter the three drives, upload the logs and I will show if your mileage moved. These are general eco-driving habits, not a promised saving.")
    return _out(txt, {}, ["What is the one change that helps most?", "How has my mileage changed over time?"])


def best_change_answer(facts: dict, it: Intent) -> dict:
    rec = facts.get("recommendations") or {}
    items = [i for i in rec.get("items", []) if i["control"] != "no" and i.get("try")]
    top = max(items, key=lambda i: i.get("share_of_upward_push") or 0) if items else None
    flagged = next((x for x in facts["findings"] if x.get("tip") and x["severity"] in ("high", "medium") and x["id"] != "above_peers"), None)
    note = "This is general eco-driving practice for what this drive showed, not a measured saving."
    if flagged:                                              # a vetted finding comes first: it is the clearest thing on this drive
        txt = f"The one change most worth making: {flagged['tip']}\nWhy: {flagged['title']}. {flagged['detail']}"
        if top and top.get("try") and top["try"] != flagged["tip"]:
            txt += f"\nAlso worth trying: {top['try']}"
        return _out(txt + "\n" + note, {}, ["Give me a plan for my next 3 drives", "What did this drive cost me?"])
    if top:
        txt = f"The one change most worth making: {top['try']}\nWhy: {top['why']}"
        if top.get("alternative"):
            txt += f"\nIf that is hard, an alternative: {top['alternative']}"
        return _out(txt + "\n" + note, {}, ["Give me a plan for my next 3 drives", "What did this drive cost me?"])
    f = next((x for x in facts["findings"] if x.get("tip")), None)
    if f:
        return _out(f"{f['title']}. {f['tip']}", {}, ["Give me a plan for my next 3 drives"])
    return _out("Nothing in this drive stands out as the one thing to change.", {}, ["How much mileage am I getting?"])


def route_answer(facts: dict, it: Intent) -> dict:
    sp = (facts.get("trip_facts") or {}).get("speed") or {}
    tips = ["Combine short errands into one trip. A warm engine uses less fuel than several cold starts.",
            "If you can choose, travel outside rush hour. Queues mean idling and stop-and-go, which cost the most fuel.",
            "Prefer a route with fewer stops and signals over the shortest one, and keep a steady speed on open roads."]
    if sp.get("stops_per_km"):
        tips.insert(0, f"This drive had {sp['stops_per_km']:.1f} stops for every kilometre, so a smoother route is where you would gain most.")
    return _out("General route and timing habits that save fuel:\n" + "\n".join(f"- {t}" for t in tips) +
                "\nThese are general practice. I cannot see live traffic, so I cannot say which road or time is best for you.",
                {"shown": [round(sp["stops_per_km"], 1)] if sp.get("stops_per_km") else []}, ["What is the one change that helps most?", "How has my mileage changed over time?"])


def glossary_answer(q: str, facts: dict) -> dict | None:
    hits = [k for k, rx in _TERM_RX.items() if re.search(rx, q, re.I)]
    if not hits:
        return None
    return _out("\n".join(GLOSSARY[k] for k in hits[:3]), {}, ["How reliable is this report?", "How much mileage am I getting?"])


def numbers_answer(facts: dict) -> dict:
    s, rel = facts["summary"], facts["reliability"]
    what = "fuel" if str(s.get("target", "")).lower().startswith("fuel") else "CO2"
    txt = (f"In plain words: this report analysed {s['seconds_analysed']} seconds of driving over {s['distance_km']} km and estimates {s['total_g']:.0f} grams of {what} "
           f"({s['per_km']:.0f} grams for each kilometre).\n{rel['plain']}")
    return _out(txt, {}, ["What does idling mean?", "How much mileage am I getting?"])


def data_answer(facts: dict, it: Intent) -> dict:
    q = ((facts.get("trip_facts") or {}).get("quality")) or {}
    ex: dict = {}
    parts = []
    if q:
        share = round(q["share_used"] * 100, 1)
        ex["shown"] = [share]
        parts.append(f"{q['rows_used']} of the {q['rows_uploaded']} rows in your file were usable ({share}%).")
        gaps = sorted(((k, v) for k, v in (q.get("missing_share") or {}).items() if v > 0.05), key=lambda kv: -kv[1])[:4]
        if gaps:
            parts.append("Columns with a lot of missing readings: " + ", ".join(f"{k} ({round(v * 100)}% missing)" for k, v in gaps) + ".")
            ex.setdefault("shown", []).extend(round(v * 100) for _, v in gaps)
    d = [f for f in facts["findings"] if f["id"].startswith("data_")]
    if d:
        parts.append("\n".join(f"- {f['title']}. {f['detail']}" for f in d))
    if not d and not any("missing" in p for p in parts):
        parts.append("No data-quality problems were found in the uploaded file.")
    parts.append("If the numbers look strange, the usual cause is a column matched to the wrong measurement or the wrong unit. You can check that in the column step when you upload.")
    return _out("\n".join(parts), ex, ["How reliable is this report?", "What does the report say overall?"])


def privacy_answer(facts: dict) -> dict:
    return _out("What happens to your data:\n"
                "- The file you upload is used to make the report. The raw file is then deleted, unless you set the car to keep raw files, and even then for at most 30 days.\n"
                "- The report (totals, findings, charts) stays in your account until you delete it. Locations and file names are not part of what the chat uses.\n"
                "- If a hosted AI model is switched on, it only receives a cleaned summary of the report, never the file, your location or your car's name. Without it, I answer from keyword rules on your own server.\n"
                "- You can delete a report, a car, or your whole account and everything in it from the Account page.",
                {"shown": [30]}, ["What can you help me with?", "How reliable is this report?"])


def help_answer(facts: dict) -> dict:
    return _out("I can help with your analysed drives. For example:\n"
                "- Your mileage: average, best and worst drive, trend, compare two cars or two months (in km per litre, litres per 100 km or mpg)\n"
                "- What a drive or a month cost (tell me your fuel price)\n"
                "- Why a drive or a moment was high or low, idling, hard braking, city or highway, cold starts\n"
                "- What to change: the one thing that helps most, or a plan for your next 3 drives\n"
                "- How reliable the report is, what the terms mean, problems with your file, and what happens to your data\n"
                "Ask in your own words, short or messy is fine.",
                {"shown": [3]}, ["How much mileage am I getting?", "What did this drive cost me?", "What is the one change that helps most?"])


def clarify_answer(facts: dict) -> dict:
    return _out("Do you want to know about your mileage, what a drive cost, why this drive was high or low, or how to drive more efficiently? Pick one or tell me more.",
                {}, ["How much mileage am I getting?", "What did this drive cost me?", "Why was fuel use high on this trip?"])


def moment_answer(facts: dict, it: Intent, minute_missing: bool) -> dict | None:
    from .chat import _why_text
    s, ev = facts["summary"], facts.get("peak_events") or []
    foc = facts.get("focus")
    if foc and all(k in foc for k in ("time", "predicted", "typical_prediction", "drivers")):
        t = _why_text("why this moment", facts, s, ev)
        if t:
            return _out(t, {}, ["How can I get better mileage?", "What is the one change that helps most?"])
    if foc and not minute_missing:
        return None                                     # a moment the older answers can describe
    if minute_missing:
        secs = (facts.get("trip_facts") or {}).get("totals", {}).get("seconds")
        return _out(f"I could not find that moment. This drive lasts {secs} seconds, so pick a point inside it by clicking the chart, or tell me a minute such as \"around minute 5\".",
                    {}, ["Why was fuel use high on this trip?"])
    if it.minute is None:
        return _out("Which moment do you mean? Click a point on the chart, or tell me a minute, for example \"what happened around minute 5?\". I can also explain the biggest peak: ask \"why was fuel use high?\".",
                    {}, ["Why was fuel use high on this trip?"])
    t = _why_text("why peak", facts, s, ev)
    return _out(t, {}, ["How can I get better mileage?"]) if t else None


SUGGEST_DEFAULT = ["How much mileage am I getting?", "What did this drive cost me?", "How can I get better mileage?"]


def respond(q: str, facts: dict, it: Intent, price: tuple[float, str] | None = None, minute_missing: bool = False) -> dict | None:
    """The answer for what the person asked, or None to leave it to the older keyword answers. `price` is the fuel price they gave (here or earlier)."""
    n = it.name
    if it.vague and not n:
        return clarify_answer(facts)
    if n == "help":
        return help_answer(facts)
    if n == "privacy":
        return privacy_answer(facts)
    if n == "glossary":
        return glossary_answer(q, facts)
    if n == "cost":
        return cost_answer(facts, it, price)
    if n == "mileage_trend" or n == "drives_list":
        return trend_answer(facts, it)
    if n == "compare_cars":
        return cars_answer(facts, it)
    if n == "compare_months":
        return months_answer(facts, it)
    if n == "vs_usual":
        return vs_usual_answer(facts, it)
    if n == "mileage":
        return mileage_answer(facts, it)
    if n == "fuel_used" and re.search(r"how much|used|burn|consum|release|emit|litre|liter|plain|simple|footprint|equivalent", q, re.I):
        if re.search(r"plain|simple", q, re.I) and re.search(r"mean|number|report|result", q, re.I):
            return numbers_answer(facts)
        return fuel_used_answer(facts, it)
    if n == "moment":
        return moment_answer(facts, it, minute_missing)
    if n == "plan":
        return plan_answer(facts, it)
    if n == "route_timing":
        return route_answer(facts, it)
    if n == "best_change":
        return best_change_answer(facts, it)
    if n == "speed_roads":
        return speed_answer(facts, it)
    if n == "cold_start":
        return cold_answer(facts, it)
    if n == "idling":
        return idling_answer(facts, it, price)
    if n == "aggressive":
        return aggressive_answer(facts, it)
    if n == "data_problems":
        return data_answer(facts, it)
    return None
