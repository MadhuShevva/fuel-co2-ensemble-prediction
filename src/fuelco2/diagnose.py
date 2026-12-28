"""Turn a trip's predictions and explanations into a list of findings ("what is wrong").

Everything the chatbot may say comes from here: numbers are computed, never invented. Each
finding has a severity, a one-line title, a detail sentence, the evidence behind it and (where
sensible) a vetted general tip.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import config as C, explain, facts as trip_facts, features
from .evaluate import regression_metrics
from .explain import _r

FUEL_DENSITY_G_PER_L = trip_facts.FUEL_DENSITY_G_PER_L
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}

T = C.FINDINGS   # thresholds live in config.py and are echoed in every report

TIPS = {
    "idling": "Switch the engine off if you will be stopped for more than about a minute (where it is safe and legal); idling burns fuel while going nowhere.",
    "aggressive_driving": "Accelerate smoothly and look ahead so you can coast to a stop instead of braking hard; hard acceleration costs the most fuel and CO2.",
    "cold_start": "Combine short errands into one trip and drive gently for the first few minutes while the engine warms up.",
    "high_speed": "Emissions rise steeply with speed; staying around 90 km/h or below on highways uses noticeably less fuel.",
    "engine_speed": "High engine speed for the road speed suggests a low gear; shift up earlier (or use eco mode) to keep revs down.",
    "excess_emission": "Emissions above what driving explains can come from heavy load or low tyre pressure; check the things you can check yourself and keep up the regular service.",
    "above_peers": "Idling and hard acceleration are usually the biggest things a driver can change, so start with those.",
}


# What a driver can try for each group of things the model relies on (the groups of explain.group_effects). The texts are fixed and vetted, like TIPS:
# they are general eco-driving practice, not a measured saving for this trip. The trip-specific part (which group, how much the model links to higher
# output, whether it matters at the highest moment, whether LIME agrees) is computed from the report's own SHAP effects.
LEVERS = {
    "Engine load and air flow": {
        "control": "partly",
        "try": "Ease onto the accelerator and hold a steady pedal: the engine burns most when it is asked for a lot of power quickly, or when it carries more weight than it needs to.",
        "alternative": "When you can choose, take the route with fewer steep climbs and less stop-and-go, and do not carry weight you do not need.",
    },
    "Engine speed / gear choice": {
        "control": "yes",
        "try": TIPS["engine_speed"],
        "alternative": "In an automatic car, use its eco mode or lift off the accelerator slightly so it shifts up earlier.",
    },
    "Vehicle speed": {
        "control": "yes",
        "try": "Hold a steady, moderate speed: fuel use and CO2 rise quickly as speed goes up.",
        "alternative": "On open roads, cruise control keeps the speed steady without small speeding up and slowing down.",
    },
    "Acceleration and braking": {
        "control": "yes",
        "try": TIPS["aggressive_driving"],
        "alternative": "Leave a longer gap to the vehicle ahead: it gives you room to coast instead of braking hard.",
    },
    "Stops and idling": {
        "control": "yes",
        "try": TIPS["idling"],
        "alternative": "If you know where traffic builds up, leaving at another time or taking another way can mean fewer long waits.",
    },
    "Warm-up and temperature": {
        "control": "partly",
        "try": "Drive gently for the first few minutes while the engine warms up.",
        "alternative": "Combine short errands into one trip, so the engine warms up once instead of several times.",
    },
    "Road and environment": {
        "control": "partly",
        "try": "",
        "alternative": "When you can choose, a flatter and less congested route usually uses less fuel.",
    },
    "Vehicle type": {
        "control": "no",
        "try": "",
        "alternative": "",
        "note": "This is the kind of vehicle you drive. Different kinds of vehicle use different amounts of fuel to begin with, and driving differently does not change it.",
    },
}
LEVERS["Idling"] = LEVERS["Stops and idling"]
LEVERS["Recent fuel rate"] = {
    "control": "no",
    "try": "",
    "alternative": "",
    "note": "This is how much fuel the engine had just been using. It mostly mirrors the other factors listed here, so changing those is what matters.",
}
RECOMMENDATION_BASIS = ("What pushed the output up on this trip comes from the model's explanation of this report (the method is called SHAP). The suggestions are general eco-driving practice "
                        "for each of those factors, not a measured saving: the explanation shows what the model relies on, not what would change if you drove differently.")


def recommendations(groups: list[dict], label: str, highest_moment: dict | None = None, max_items: int = 4) -> dict:
    """Driving suggestions tied to this trip's SHAP group effects: the groups that push the estimate up, largest first, each with its vetted
    suggestion and alternative. Says whether the same group leads at the highest moment and whether LIME agrees there. Never promises a saving."""
    pos = [g for g in groups if g["mean_effect"] > 0 and g["group"] in LEVERS]
    total = sum(g["mean_effect"] for g in pos)
    top_at_moment = None
    lime = None
    if highest_moment:
        ds = highest_moment.get("drivers") or []
        raising = [d for d in ds if d.get("direction") == "raises"]
        if raising:
            top_at_moment = raising[0].get("group")
        a = highest_moment.get("agreement")
        if a and a.get("n_lime"):
            lime = {"n_shared": a["n_shared"], "n_lime": a["n_lime"], "agrees": a["n_shared"] * 2 >= a["n_lime"]}
    items, seen = [], set()
    for g in pos:
        lev = LEVERS[g["group"]]
        key = lev.get("note") or lev["try"] + lev["alternative"]
        if key in seen:                                      # "Stops and idling" and "Idling" share one entry
            continue
        seen.add(key)
        share = g["mean_effect"] / total if total > 0 else 0
        if items and share < 0.03:                           # a group that adds almost nothing is not worth a suggestion
            continue
        item = {
            "group": g["group"], "mean_effect": g["mean_effect"], "share_of_upward_push": round(share, 2), "control": lev["control"],
            "why": f"{_plain_group(g['group']).capitalize()} pushed {label} up on this trip, by about {g['mean_effect']:g} grams per second compared with a typical moment.",
        }
        if top_at_moment == g["group"]:
            item["at_highest_moment"] = "It was also the biggest factor at the trip's highest moment."
        for k in ("try", "alternative", "note"):
            if lev.get(k):
                item[k] = lev[k]
        items.append(item)
        if len(items) >= max_items:
            break
    items.sort(key=lambda it: it["control"] == "no")       # what a driver can act on first; the type of vehicle is context, last (the sort keeps the order otherwise)
    return {"basis": RECOMMENDATION_BASIS, "lime_at_highest_moment": lime, "items": items}


def check_recommendations(rec: dict) -> list[str]:
    """Problems in a recommendations block (empty means clean): every suggestion text must come from LEVERS, no fault language, no promised saving."""
    allowed = {v for lev in LEVERS.values() for k, v in lev.items() if k in ("try", "alternative", "note") and v}
    problems = []
    for it in rec.get("items", []):
        for k in ("try", "alternative", "note"):
            if k in it and it[k] not in allowed:
                problems.append(f"{it['group']}: {k} is not in the vetted list")
        text = " ".join(str(it.get(k, "")) for k in ("why", "try", "alternative", "note", "at_highest_moment")).lower()
        problems += [f"{it['group']}: contains the word '{w}'" for w in FORBIDDEN_WORDS if w in text]
        if re.search(r"\bsav(e|es|ing|ings)\b|\bsave\b|cut your|reduce (it |your )?by", text):
            problems.append(f"{it['group']}: promises a saving")
    return problems


FORBIDDEN_WORDS = ("fault", "defect", "broken", "failure")   # findings describe driving, never the condition of the vehicle
_NUMBER = re.compile(r"(?<![A-Za-z\d.\-])\d+(?:\.\d+)?")


def _numbers_in(text: str) -> list[str]:
    """Numbers written in a sentence. Units in square brackets (column names such as [g.s-1]) and tokens glued to letters (CO2, R2) are not numbers here."""
    return _NUMBER.findall(re.sub(r"\[[^\]]*\]", " ", text))


def _evidence_values(o) -> list[float]:
    if isinstance(o, bool) or o is None:
        return []
    if isinstance(o, (int, float)):
        return [float(o)]
    if isinstance(o, dict):
        return [v for x in o.values() for v in _evidence_values(x)]
    if isinstance(o, (list, tuple)):
        return [v for x in o for v in _evidence_values(x)]
    return []


def check_finding(f: dict) -> list[str]:
    """Problems with one finding (empty list means clean): a number in the title or detail that the evidence does not carry,
    a tip that is not in TIPS, a forbidden word, or an unknown severity."""
    problems = []
    vals = _evidence_values(f.get("evidence", {}))
    for tok in _numbers_in(f["title"] + " " + f["detail"]):
        nd = len(tok.split(".")[1]) if "." in tok else 0
        x, half = float(tok), 0.5 * 10 ** -nd
        # The text was rounded from the unrounded value and the evidence was rounded again, so allow for both roundings (the evidence
        # keeps at least 2 decimals, or 3 for shares). A figure may be written as is, as a percentage of a share, or without its sign.
        if not any(abs(abs(v) - x) <= half + 0.0051 or abs(100 * abs(v) - x) <= half + 0.051 for v in vals):
            problems.append(f"{f['id']}: number {tok} is not in the evidence")
    if "tip" in f and f["tip"] not in TIPS.values():
        problems.append(f"{f['id']}: tip is not in the vetted list")
    text = " ".join(str(f.get(k, "")) for k in ("title", "detail", "tip")).lower()
    problems += [f"{f['id']}: contains the word '{w}'" for w in FORBIDDEN_WORDS if w in text]
    if f["severity"] not in SEVERITY_ORDER:
        problems.append(f"{f['id']}: unknown severity {f['severity']}")
    return problems


def check_findings(findings: list[dict], headline: str = "") -> list[str]:
    """check_finding over a list, plus ordering (severity, then grams) and the headline's language."""
    problems = [p for f in findings for p in check_finding(f)]
    keys = [(SEVERITY_ORDER[f["severity"]], -_impact_g(f)) for f in findings]
    if keys != sorted(keys):
        problems.append("findings are not sorted by severity then by impact")
    problems += [f"headline contains the word '{w}'" for w in FORBIDDEN_WORDS if w in headline.lower()]
    return problems


@dataclass
class TripReport:
    facts: dict
    feats: pd.DataFrame = field(repr=False)
    contrib: np.ndarray = field(repr=False)
    base: float = 0.0
    predictor: object = field(default=None, repr=False)

    def moment(self, trip_id: str, elapsed_s: float, with_lime: bool = True, k: int = 5) -> dict:
        """Explain one second of one trip (what the dashboard sends when a point is clicked)."""
        f = self.feats
        sub = f[f["trip_id"] == trip_id]
        if sub.empty:
            raise KeyError(f"unknown trip_id: {trip_id}")
        i = (sub["elapsed"] - elapsed_s).abs().idxmin()
        cols = self.predictor.feature_cols
        bg = self.predictor.bundle.get("background")
        bg = bg if bg is not None else f[cols].values
        out = explain.moment_payload(
            self.predictor.model, self.contrib[i], f.loc[i, cols].values.astype(float), cols, self.base, f.loc[i, "pred"],
            background=bg, with_lime=with_lime, k=k)
        out.update({"trip_id": trip_id, "elapsed_s": _r(f.loc[i, "elapsed"]), "time": f.loc[i, "timestamp"].strftime("%H:%M:%S")})
        return out


def analyze(predictor, raw: pd.DataFrame, vehicle_class: str, vehicle_id: str = "uploaded_vehicle",
            top_events: int = 5, with_lime: bool = True) -> TripReport:
    feats = predictor.build_features(raw, vehicle_class, vehicle_id).reset_index(drop=True)
    cols = predictor.feature_cols
    X = feats[cols].values.astype(float)
    contrib, base = explain.contributions(predictor.model, X)
    pred = np.clip(predictor.model.predict(X), 0, None)
    feats["pred"] = pred

    label = LABEL[predictor.target]
    summary = _summary(feats, predictor, label, base)
    groups = explain.group_effects(contrib, cols)
    tf = trip_facts.summarise(feats, predictor.target, predictor.bundle.get("reference"), vehicle_class, raw)
    findings, measured = build_findings(feats, predictor, tf.to_dict(), label, vehicle_class, groups)

    events = _peak_events(feats, contrib, cols, top_events)
    report = TripReport(facts={}, feats=feats, contrib=contrib, base=base, predictor=predictor)
    facts = {
        "headline": _headline(findings),
        "tone": _tone(findings),
        "summary": summary,
        "reliability": _reliability(predictor, vehicle_class),
        "findings": findings,
        "peak_events": events,
        "driver_groups": groups,
        "global_importance": explain.global_importance(contrib, cols),
        "measured_vs_predicted": measured,
        "how_to_read": (
            "Effects are in the target's units (g/s). A positive effect pushed the prediction above the "
            f"typical prediction of {_r(base)} g/s; a negative effect pulled it below."
        ),
    }
    if with_lime and len(feats):
        try:
            i = int(feats["pred"].idxmax())
            facts["highest_moment"] = report_moment(report, facts, i, cols)
        except Exception as exc:  # LIME is a bonus, never block the report
            facts["highest_moment_error"] = f"LIME unavailable: {type(exc).__name__}"
    facts["recommendations"] = recommendations(groups, label, facts.get("highest_moment"))
    facts["trip_facts"] = tf.to_dict()
    facts["thresholds"] = C.FINDINGS
    report.facts = to_jsonable(facts)
    return report


def report_moment(report: TripReport, facts: dict, i: int, cols: list[str]) -> dict:
    row = report.feats.loc[i]
    return report.moment(row["trip_id"], float(row["elapsed"]), with_lime=True)


# --- pieces ----------------------------------------------------------------------------------

def _summary(feats, predictor, label, base) -> dict:
    n = len(feats)
    dist = float(feats["dist_inc"].sum())
    total = float(feats["pred"].sum())  # 1 Hz -> grams
    out = {
        "target": f"{label} rate", "unit": "g/s", "horizon_s": predictor.horizon,
        "meaning": ("current-second estimate" if predictor.horizon == 0
                    else f"forecast made {predictor.horizon} s ahead"),
        "seconds_analysed": n, "trips": int(feats["trip_id"].nunique()),
        "distance_km": _r(dist, 2), "total_g": _r(total, 1),
        "mean_rate": _r(feats["pred"].mean()), "peak_rate": _r(feats["pred"].max()),
        "per_km": _r(total / dist, 1) if dist >= 0.5 else None,
        "typical_prediction": _r(base),
    }
    if predictor.target == "fuel" and dist >= 0.5:
        litres = total / FUEL_DENSITY_G_PER_L
        out["litres"] = _r(litres, 2)
        out["l_per_100km"] = _r(100 * litres / dist, 1)
        out["km_per_l"] = _r(dist / litres, 1)
        out["mileage_note"] = f"Mileage assumes petrol (density {FUEL_DENSITY_G_PER_L:g} g/L)."
    elif predictor.target != "fuel" and dist >= 0.5:
        # A CO2 report has no litres, so mileage is an estimate: burning one litre of petrol releases about 2310 g of CO2.
        litres = total / CO2_G_PER_L_PETROL
        out["litres"] = _r(litres, 2)
        out["l_per_100km"] = _r(100 * litres / dist, 1)
        out["km_per_l"] = _r(dist / litres, 1)
        out["mileage_note"] = (f"Estimated from the CO2 released, assuming petrol (about {CO2_G_PER_L_PETROL:g} g of CO2 per litre). "
                               "Diesel releases more CO2 per litre, so a diesel car would get a few more kilometres per litre than this.")
    return out


def _reliability(predictor, vehicle_class) -> dict:
    b = predictor.bundle
    m = b.get("metrics", {})
    r2 = m.get("R2")
    out = {
        "model": b.get("model_name"), "evaluated_on": f"unseen {b.get('split', '?')}s",
        "r2": _r(r2) if r2 is not None else None, "mae": _r(m["MAE"]) if "MAE" in m else None,
        "class_seen_in_training": f"class_{vehicle_class}" in predictor.feature_cols,
    }
    out["plain"] = (
        f"When tested on {b.get('split', 'vehicle')}s it had never seen, the model followed {round(100 * r2)}% of the ups and downs in real {('fuel use' if predictor.target == 'fuel' else 'CO2')}. The rest is estimation error, so treat single numbers as estimates."
        if r2 is not None else "No held-out accuracy is stored with this model."
    )
    if predictor.horizon > 0:
        out["plain"] += " Forecasts are much less accurate than current-second estimates; treat them as a guide."
    return out


def _tone(findings) -> str:
    """praise: nothing to fix and output at or below typical; concern: a high-severity issue; otherwise mixed."""
    sev = {f["severity"] for f in findings}
    below = any(f["id"] == "above_peers" and f["evidence"]["ratio"] <= 1.05 for f in findings)
    if "high" in sev:
        return "concern"
    if "medium" in sev or not below:
        return "mixed"
    return "praise"


def _headline(findings) -> str:
    highs = [f["title"] for f in findings if f["severity"] == "high"]
    meds = [f["title"] for f in findings if f["severity"] == "medium"]
    if highs:
        return (f"{len(highs)} main issue: " if len(highs) == 1 else f"{len(highs)} main issues: ") + "; ".join(highs)
    if meds:
        return ("1 thing worth a look: " if len(meds) == 1 else f"{len(meds)} things worth a look: ") + "; ".join(meds)
    return "No major problems found in this trip."


_runs = trip_facts.runs   # one implementation of run detection, shared with the facts module


LABEL = {"co2": "CO2", "fuel": "fuel"}


def build_findings(feats: pd.DataFrame, predictor, tf: dict, label: str, vehicle_class: str,
                   groups: list[dict] | None = None) -> tuple[list[dict], dict | None]:
    """Findings for one analysed trip set, from the shared facts ``tf`` (``TripFacts.to_dict()``) plus the per-second frame.
    Returns (findings sorted by severity then impact, the measured-versus-model block or None)."""
    findings: list[dict] = []
    _peer_finding(findings, tf, label)
    _idle_finding(findings, tf, label)
    _driving_finding(findings, tf, label)
    _cold_finding(findings, tf, label)
    _speed_finding(findings, tf, label)
    if groups:
        _group_finding(findings, groups, label)
    measured = _measured_findings(findings, feats, predictor, label)
    _data_findings(findings, tf["quality"])
    findings.sort(key=lambda f: (SEVERITY_ORDER[f["severity"]], -_impact_g(f)))
    return findings, measured


def _impact_g(f: dict) -> float:
    """Grams the finding is about, where it has a number for that; used to order findings within a severity."""
    e = f.get("evidence", {})
    return float(e.get("excess_g") or e.get("idle_g") or e.get("extra_g_vs_warm") or e.get("hard_accel_g") or 0.0)


CO2_G_PER_L_PETROL = 2310.0   # grams of CO2 released by burning one litre of petrol (standard figure, about 2.31 kg)


PEERS_PLAIN = {"all": "all vehicles", "Class I - ICEV": "ordinary petrol or diesel cars", "Class I - HEV": "hybrid cars", "Class II": "Class II vehicles"}


def peer_plain(name: str) -> str:
    return PEERS_PLAIN.get(name, name)


# What each explanation group means in everyday words (used wherever a group is named for the driver).
GROUP_PLAIN = {
    "Vehicle type": "the kind of vehicle",
    "Engine load and air flow": "how hard the engine was working",
    "Warm-up and temperature": "engine warm-up and temperature",
    "Engine speed / gear choice": "engine revs and gear choice",
    "Vehicle speed": "how fast the car was going",
    "Acceleration and braking": "how firmly you accelerated and braked",
    "Road and environment": "the road and the weather",
    "Stops and idling": "stopping and standing with the engine on",
    "Idling": "standing with the engine on",
    "Recent fuel rate": "how much fuel the engine had just been using",
}


def _plain_group(g: str) -> str:
    return GROUP_PLAIN.get(g, g.lower())


def _peer_finding(findings, tf, label):
    peer = tf.get("peer")
    if not peer:
        return
    tot = tf["totals"]
    if tot["g_per_km"] and peer.get("training_g_per_km"):
        ratio, metric = peer["vs_peer_ratio_per_km"], "per_km"
        mine, theirs = tot["g_per_km"], peer["training_g_per_km"]
    elif peer.get("vs_peer_ratio_rate") is not None:
        ratio, metric = peer["vs_peer_ratio_rate"], "mean_rate"
        mine, theirs = tot["mean_rate_gs"], peer["training_mean_rate_gs"]
    else:
        return
    pct = round(100 * (ratio - 1))
    r = T["peer_ratio"]
    per = "per km" if metric == "per_km" else "per second of driving"
    if ratio >= r["high"]:
        sev, title = "high", f"{label} {per} is {pct}% higher than for similar vehicles"
    elif ratio >= r["medium"]:
        sev, title = "medium", f"{label} {per} is {pct}% higher than for similar vehicles"
    elif ratio <= r["below"]:
        sev, title = "info", f"{label} {per} is {abs(pct)}% lower than for similar vehicles"
    else:
        sev, title = "info", f"{label} {per} is about the same as for similar vehicles"
    who = peer_plain(peer["class"])
    if metric == "per_km":
        detail = (f"This trip released {mine:.0f} grams of {label} for every kilometre driven. "
                  f"Other {who} in our data averaged {theirs:.0f} grams per kilometre.")
    else:
        detail = (f"This trip released {mine:.2f} grams of {label} every second on average. "
                  f"Other {who} in our data averaged {theirs:.2f} grams per second.")
    findings.append({
        "id": "above_peers", "severity": sev, "title": title,
        "detail": detail,
        "evidence": {"trip": _r(mine, 2), "typical": _r(theirs, 2), "ratio": _r(ratio, 2), "pct_vs_typical": pct, "metric": metric},
        **({"tip": TIPS["above_peers"]} if sev in ("high", "medium") else {}),
    })


def _idle_finding(findings, tf, label):
    idle, tot = tf["idle"], tf["totals"]
    share = idle["share"]
    if share is None or share < T["idle_share"]["low"]:
        return
    g, total = idle["estimated_g_while_idle"], tot["estimated_g"] or 1.0
    sev = "high" if share >= T["idle_share"]["high"] else "medium" if share >= T["idle_share"]["medium"] else "low"
    sec = idle["seconds"]
    how_long = f"{sec} seconds" if sec < 90 else f"{round(sec / 60, 1):g} minutes"
    detail = (f"The engine was running while the car stood still for about {how_long}. That released about {g:.0f} grams of {label} "
              f"({round(100 * g / total)}% of the trip's total) without taking you anywhere.")
    out = {
        "id": "idling",
        "title": f"Idling for {round(100 * share)}% of the trip",
        "evidence": {"idle_seconds": idle["seconds"], "idle_minutes": _r(idle["seconds"] / 60, 1), "idle_share": _r(share), "idle_g": _r(g, 1), "share_of_total": _r(g / total),
                     "min_share_of_total": T["idle_min_g_share"]},
    }
    if g / total < T["idle_min_g_share"]:
        # Stopped with almost no output (typical of a hybrid with the engine off): worth knowing, not worth a warning.
        out.update(severity="info", detail=detail + f" That is under {round(100 * T['idle_min_g_share'])}% of the total, so it is not treated as a problem.")
    else:
        out.update(severity=sev, detail=detail, tip=TIPS["idling"])
    findings.append(out)


def _driving_finding(findings, tf, label):
    ev = tf["events"]
    n_acc, n_brake, share = len(ev["hard_accel"]), len(ev["hard_brake"]), ev["hard_accel_share"] or 0.0
    if share < T["hard_accel_share"]["low"] and n_acc < T["hard_accel_events_low"]:
        return
    others, during = ev["mean_rate_otherwise_gs"], ev["mean_rate_during_hard_accel_gs"]
    sev = "high" if share >= T["hard_accel_share"]["high"] else "medium" if share >= T["hard_accel_share"]["medium"] else "low"
    ratio = during / others if during is not None and others else None
    findings.append({
        "id": "aggressive_driving", "severity": sev,
        "title": f"Hard acceleration {n_acc} times and hard braking {n_brake} times",
        "detail": (f"While accelerating hard the car released {during:.2f} grams of {label} every second, about {ratio:.1f} times as much as the rest of the trip ({others:.2f} grams per second)."
                   if ratio is not None else "Hard braking was detected."),
        "evidence": {"hard_accel_events": n_acc, "hard_accel_seconds": ev["hard_accel_seconds"], "hard_accel_share": _r(share),
                     "hard_brake_events": n_brake, "rate_during": _r(during), "rate_otherwise": _r(others),
                     "rate_ratio": _r(ratio, 1) if ratio is not None else None},
        "tip": TIPS["aggressive_driving"],
    })


def _cold_finding(findings, tf, label):
    c = tf["cold_start"]
    ratio = c["ratio"]
    if ratio is None or not ratio >= T["cold_ratio"]["low"]:
        return
    findings.append({
        "id": "cold_start", "severity": "medium" if ratio >= T["cold_ratio"]["medium"] else "low",
        "title": f"Higher {label} in the first {C.COLD_START_SECONDS // 60} minutes, while the engine warms up",
        "detail": f"In the first {C.COLD_START_SECONDS // 60} minutes the car released {c['mean_rate_cold_gs']:.2f} grams of {label} per second, against {c['mean_rate_warm_gs']:.2f} grams per second once warm. A cold engine uses more fuel.",
        "evidence": {"cold_mean": _r(c["mean_rate_cold_gs"]), "warm_mean": _r(c["mean_rate_warm_gs"]), "ratio": _r(ratio, 2),
                     "cold_seconds": c["seconds_in_window"], "window_minutes": C.COLD_START_SECONDS // 60,
                     "extra_g_vs_warm": _r(c["extra_g_vs_warm"], 1)},
        "tip": TIPS["cold_start"],
    })


def _speed_finding(findings, tf, label):
    sp = tf["speed"]
    share = sp["high_speed_share"]
    if share is None or share < T["high_speed_share"] or sp["mean_rate_high_speed_gs"] is None:
        return
    findings.append({
        "id": "high_speed", "severity": "low",
        "title": f"{round(100 * share)}% of the trip above {C.HIGH_SPEED} km/h",
        "detail": f"At those speeds the car released {sp['mean_rate_high_speed_gs']:.2f} grams of {label} per second, against {sp['mean_rate_other_speed_gs']:.2f} grams per second below them.",
        "evidence": {"high_speed_share": _r(share), "threshold_kmh": C.HIGH_SPEED, "rate_high": _r(sp["mean_rate_high_speed_gs"]),
                     "rate_other": _r(sp["mean_rate_other_speed_gs"])},
        "tip": TIPS["high_speed"],
    })


def _group_finding(findings, groups, label):
    pos = [g for g in groups if g["mean_effect"] > 0][:2]
    if not pos:
        return
    names = " and ".join(_plain_group(g["group"]) for g in pos)
    f = {
        "id": "top_drivers", "severity": "info",
        "title": f"What pushed {label} up most on this trip: {names}",
        "detail": "; ".join(f"{g['group']} ({_plain_group(g['group'])}) added about {g['mean_effect']:.3f} grams per second compared with a typical moment" for g in pos),
        "evidence": {"groups": pos},
    }
    if any(g["group"] == "Engine speed / gear choice" for g in pos):
        f["tip"] = TIPS["engine_speed"]
    findings.append(f)


def _measured_findings(findings, feats, predictor, label) -> dict | None:
    col = C.TARGETS[predictor.target]
    if col not in feats.columns:
        return None
    y = features.add_target(feats, predictor.target, predictor.horizon, predictor.target_kind)["y"].values
    ok = np.isfinite(y)
    if ok.sum() < 30:
        return None
    m = regression_metrics(y[ok], feats["pred"].values[ok])
    bias = float((feats["pred"].values[ok] - y[ok]).mean() / (y[ok].mean() or 1))
    r2, mae = m["R2"], m["MAE"]
    out = {"rows": int(ok.sum()), "r2": _r(r2), "mae": _r(mae), "bias_vs_measured": _r(bias)}
    if r2 >= T["fit"]["good"]:
        sev, title = "info", "Model agrees well with the measured values"
    elif r2 >= T["fit"]["ok"]:
        sev, title = "medium", "Model only partly agrees with the measured values"
    else:
        sev, title = "high", "Model disagrees with the measured values"
    findings.append({
        "id": "model_vs_measured", "severity": sev, "title": title,
        "detail": f"On this trip the model's estimate followed {round(100 * max(r2, 0))}% of the ups and downs in the {label} measured by your car; it was off by {mae:.2f} grams per second on average."
                  + ("" if sev == "info" else " Treat the explanations below with extra caution; a sensor problem or an unusual vehicle are possible reasons."),
        "evidence": out,
    })

    # sustained stretches where the measurement sits well above what driving explains
    X_ = T["excess"]
    resid = pd.Series(np.where(ok, y - feats["pred"].values, np.nan)).rolling(X_["smooth_s"], min_periods=X_["smooth_s"] // 2).mean().values
    thr = X_["rel"] * float(np.nanmean(y))
    mask = np.nan_to_num(resid, nan=-1) > thr
    runs = [r for r in _runs(mask, feats["trip_id"].values, feats["timestamp"].values.astype("datetime64[ns]"))
            if r[1] - r[0] + 1 >= X_["window_s"]]
    if runs:
        wins = []
        for s, e in runs:
            seg = slice(s, e + 1)
            wins.append({"start_elapsed_s": _r(feats["elapsed"].iloc[s], 0), "duration_s": int(e - s + 1),
                         "measured_mean": _r(np.nanmean(y[seg])), "expected_mean": _r(feats["pred"].values[seg].mean()),
                         "excess_g": _r(np.nansum(y[seg] - feats["pred"].values[seg]), 1)})
        wins.sort(key=lambda w: -w["excess_g"])
        excess = sum(w["excess_g"] for w in wins)
        share = excess / float(np.nansum(y))
        findings.append({
            "id": "excess_emission", "severity": "high" if share >= X_["high_share"] else "medium",
            "title": f"{label} output above what driving style explains in {len(wins)} stretch(es)",
            "detail": f"About {excess:.0f} g of extra {label} ({round(100 * share)}% of the measured total) that the model cannot explain from speed, revs, load and acceleration.",
            "evidence": {"windows": wins[:3], "n_windows": len(wins), "excess_g": _r(excess, 1), "share_of_measured": _r(share)},
            "tip": TIPS["excess_emission"],
        })
    return out


def _data_findings(findings, q: dict):
    D = T["data"]
    step = q["median_step_s"]
    if step is not None and abs(step - 1.0) > D["step_tolerance_s"]:
        findings.append({
            "id": "data_sampling", "severity": "high",
            "title": f"The log is not recorded once per second (typically every {step:g} seconds)",
            "detail": "The model expects one reading per second, so its estimates for this file can be off.",
            "evidence": {"median_step_s": _r(step, 2)},
        })
    bad = {c: _r(v, 3) for c, v in q["missing_share"].items() if v > D["max_missing"]}
    if bad:
        findings.append({
            "id": "data_missing", "severity": "medium",
            "title": ("1 sensor reading is" if len(bad) == 1 else f"{len(bad)} sensor readings are") + f" more than {round(100 * D['max_missing'])}% empty",
            "detail": f"Gaps of up to {C.INTERPOLATION_LIMIT} seconds are filled in; longer gaps are skipped. Affected readings: " + ", ".join(sorted(bad)),
            "evidence": {"missing_share": bad, "n_columns": len(bad), "limit_share": D["max_missing"], "fill_limit_s": C.INTERPOLATION_LIMIT},
        })
    oor = q["out_of_range"]
    if oor and sum(oor.values()) / max(q["rows_uploaded"], 1) > D["out_of_range_share"]:
        findings.append({
            "id": "data_out_of_range", "severity": "medium",
            "title": "Some sensor readings have impossible values",
            "detail": "Those values were ignored. Affected readings (number of values): " + ", ".join(f"{c} ({n})" for c, n in oor.items()),
            "evidence": {"counts": oor},
        })
    if q["share_used"] is not None and q["share_used"] < 1 - D["max_rows_lost"]:
        findings.append({
            "id": "data_rows_lost", "severity": "medium",
            "title": f"Only {round(100 * q['share_used'])}% of the uploaded rows could be used",
            "detail": "The rest were dropped: gaps, missing values, the first seconds of each trip (the model needs a short run-up) or trips shorter than the minimum length.",
            "evidence": {"rows_uploaded": q["rows_uploaded"], "rows_used": q["rows_used"], "share_used": _r(q["share_used"], 3)},
        })


def _peak_events(feats, contrib, cols, k) -> list[dict]:
    pred = feats["pred"].values
    if len(pred) == 0:
        return []
    thr = max(np.percentile(pred, 95), 1e-9)
    med = float(np.median(pred))
    runs = _runs(pred >= thr, feats["trip_id"].values, feats["timestamp"].values.astype("datetime64[ns]"))
    events = []
    for s, e in runs:
        seg = slice(s, e + 1)
        sub = feats.iloc[seg]
        mean_c = contrib[seg].mean(axis=0)
        mean_x = sub[cols].mean().values
        drivers = explain.top_drivers(mean_c, mean_x, cols, 4)
        pos = [d for d in drivers if d["direction"] == "raises"]
        events.append({
            "trip_id": sub["trip_id"].iloc[0], "start_elapsed_s": _r(sub["elapsed"].iloc[0], 0),
            "time": sub["timestamp"].iloc[0].strftime("%H:%M:%S"), "duration_s": int(e - s + 1),
            "peak": _r(pred[seg].max()), "mean": _r(pred[seg].mean()),
            "extra_g_vs_median": _r(float(np.clip(pred[seg] - med, 0, None).sum()), 1),
            "context": {"speed_kmh": _r(sub["Vehicle Speed [km.h-1]"].mean(), 1), "rpm": _r(sub["Engine Speed [rpm]"].mean(), 0),
                        "acceleration": _r(sub["Acceleration [m.s-2]"].mean(), 2),
                        "hard_accel_share": _r(sub["hard_accel"].mean(), 2), "idle_share": _r(sub["is_idle"].mean(), 2)},
            "drivers": drivers,
            "main_cause": pos[0]["group"] if pos else None,
        })
    events.sort(key=lambda ev: -ev["extra_g_vs_median"])
    return events[:k]


to_jsonable = trip_facts.to_jsonable
