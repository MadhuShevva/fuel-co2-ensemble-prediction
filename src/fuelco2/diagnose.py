"""Turn a trip's predictions and explanations into a list of findings ("what is wrong").

Everything the chatbot may say comes from here: numbers are computed, never invented. Each
finding has a severity, a one-line title, a detail sentence, the evidence behind it and (where
sensible) a vetted general tip.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import config as C, explain, features
from .evaluate import regression_metrics
from .explain import _r

FUEL_DENSITY_G_PER_L = 745.0   # petrol; the vehicle's fuel type will override this in the app
SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2, "info": 3}

# thresholds (kept in one place so they can be explained and tuned)
ABOVE_PEERS_HIGH, ABOVE_PEERS_MED = 1.30, 1.10
IDLE_HIGH, IDLE_MED, IDLE_LOW = 0.30, 0.15, 0.08
HARD_ACCEL_HIGH, HARD_ACCEL_MED, HARD_ACCEL_LOW = 0.08, 0.04, 0.02
COLD_RATIO_MED, COLD_RATIO_LOW = 1.30, 1.15
HIGH_SPEED_SHARE = 0.10
EXCESS_WINDOW_S, EXCESS_REL = 20, 0.25
FIT_GOOD, FIT_OK = 0.80, 0.50
MAX_MISSING, MAX_ROWS_LOST = 0.10, 0.20

TIPS = {
    "idling": "Switch the engine off if you will be stopped for more than about a minute (where it is safe and legal); idling burns fuel while going nowhere.",
    "aggressive_driving": "Accelerate smoothly and look ahead so you can coast to a stop instead of braking hard; hard acceleration costs the most fuel and CO2.",
    "cold_start": "Combine short errands into one trip and drive gently for the first few minutes while the engine warms up.",
    "high_speed": "Emissions rise steeply with speed; staying around 90 km/h or below on highways uses noticeably less fuel.",
    "engine_speed": "High engine speed for the road speed suggests a low gear; shift up earlier (or use eco mode) to keep revs down.",
    "excess_emission": "Emissions above what driving explains can come from heavy load, low tyre pressure or an engine that needs servicing; it is worth checking these.",
    "above_peers": "See the biggest drivers listed for this trip; reducing idling and hard acceleration usually gives the largest saving.",
}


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
        out = {
            "trip_id": trip_id, "elapsed_s": _r(f.loc[i, "elapsed"]),
            "time": f.loc[i, "timestamp"].strftime("%H:%M:%S"),
            "predicted": _r(f.loc[i, "pred"]), "typical_prediction": _r(self.base),
            "drivers": explain.top_drivers(self.contrib[i], f.loc[i, cols].values.astype(float), cols, k),
        }
        if with_lime:
            bg = self.predictor.bundle.get("background")
            bg = bg if bg is not None else f[cols].values
            lime = explain.lime_explain(self.predictor.model, f.loc[i, cols].values.astype(float), cols, bg, k=k)
            out["lime"] = lime
            out["agreement"] = explain.agreement(out["drivers"], lime)
        return out


def analyze(predictor, raw: pd.DataFrame, vehicle_class: str, vehicle_id: str = "uploaded_vehicle",
            top_events: int = 5, with_lime: bool = True) -> TripReport:
    feats = predictor.build_features(raw, vehicle_class, vehicle_id).reset_index(drop=True)
    cols = predictor.feature_cols
    X = feats[cols].values.astype(float)
    contrib, base = explain.contributions(predictor.model, X)
    pred = np.clip(predictor.model.predict(X), 0, None)
    feats["pred"] = pred

    label = {"co2": "CO2", "fuel": "fuel"}[predictor.target]
    findings: list[dict] = []
    summary = _summary(feats, predictor, label, base)

    _peer_finding(findings, summary, predictor, vehicle_class, label)
    _idle_finding(findings, feats, label)
    _driving_finding(findings, feats, label)
    _cold_finding(findings, feats, label)
    _speed_finding(findings, feats, label)
    groups = explain.group_effects(contrib, cols)
    _group_finding(findings, groups, label)
    measured = _measured_findings(findings, feats, predictor, label)
    _data_findings(findings, raw, feats)
    findings.sort(key=lambda f: SEVERITY_ORDER[f["severity"]])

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
        f"On held-out {b.get('split', '')}s this model explained {round(100 * r2)}% of the variation (R2 {r2:.2f})."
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
        return f"{len(highs)} main issue(s): " + "; ".join(highs)
    if meds:
        return f"{len(meds)} thing(s) to watch: " + "; ".join(meds)
    return "No major problems found in this trip."


def _runs(mask: np.ndarray, trip_ids: np.ndarray, ts: np.ndarray, max_gap: int = 2) -> list[tuple[int, int]]:
    """(start, end) index pairs of consecutive True values within one trip."""
    runs, start, prev = [], None, None
    for i in np.flatnonzero(mask):
        if start is None:
            start = prev = i
            continue
        same = trip_ids[i] == trip_ids[prev] and (ts[i] - ts[prev]) / np.timedelta64(1, "s") <= max_gap
        if same:
            prev = i
        else:
            runs.append((start, prev))
            start = prev = i
    if start is not None:
        runs.append((start, prev))
    return runs


def _peer_finding(findings, summary, predictor, vehicle_class, label):
    ref_all = predictor.bundle.get("reference")
    if not ref_all:
        return
    ref = ref_all.get(vehicle_class) or ref_all["all"]
    if summary["per_km"] and ref.get("per_km"):
        ratio, metric, unit = summary["per_km"] / ref["per_km"], "per_km", "g/km"
        mine, theirs = summary["per_km"], ref["per_km"]
    else:
        ratio, metric, unit = summary["mean_rate"] / ref["mean_rate"], "mean_rate", "g/s"
        mine, theirs = summary["mean_rate"], ref["mean_rate"]
    pct = round(100 * (ratio - 1))
    if ratio >= ABOVE_PEERS_HIGH:
        sev, title = "high", f"{label} output is {pct}% above typical for this vehicle type"
    elif ratio >= ABOVE_PEERS_MED:
        sev, title = "medium", f"{label} output is {pct}% above typical for this vehicle type"
    elif ratio <= 0.9:
        sev, title = "info", f"{label} output is {abs(pct)}% below typical for this vehicle type"
    else:
        sev, title = "info", f"{label} output is in line with typical for this vehicle type"
    findings.append({
        "id": "above_peers", "severity": sev, "title": title,
        "detail": f"This trip: {mine:.1f} {unit}; training-data average for {vehicle_class}: {theirs:.1f} {unit}.",
        "evidence": {"trip": _r(mine, 2), "typical": _r(theirs, 2), "ratio": _r(ratio, 2), "metric": metric},
        **({"tip": TIPS["above_peers"]} if sev in ("high", "medium") else {}),
    })


def _idle_finding(findings, feats, label):
    idle = feats["is_idle"].values == 1
    share = float(idle.mean())
    if share < IDLE_LOW:
        return
    g = float(feats.loc[idle, "pred"].sum())
    total = float(feats["pred"].sum()) or 1.0
    sev = "high" if share >= IDLE_HIGH else "medium" if share >= IDLE_MED else "low"
    findings.append({
        "id": "idling", "severity": sev,
        "title": f"Idling for {round(100 * share)}% of the trip",
        "detail": f"{int(idle.sum())} s spent idling, producing about {g:.0f} g of {label} ({round(100 * g / total)}% of the total) while going nowhere.",
        "evidence": {"idle_seconds": int(idle.sum()), "idle_share": _r(share), "idle_g": _r(g, 1), "share_of_total": _r(g / total)},
        "tip": TIPS["idling"],
    })


def _driving_finding(findings, feats, label):
    ha = feats["hard_accel"].values == 1
    hb = feats["hard_brake"].values == 1
    share = float(ha.mean())
    runs = _runs(ha, feats["trip_id"].values, feats["timestamp"].values.astype("datetime64[ns]"))
    n_brake = len(_runs(hb, feats["trip_id"].values, feats["timestamp"].values.astype("datetime64[ns]")))
    if share < HARD_ACCEL_LOW and len(runs) < 3:
        return
    others = feats.loc[~ha, "pred"].mean()
    during = feats.loc[ha, "pred"].mean() if ha.any() else float("nan")
    sev = "high" if share >= HARD_ACCEL_HIGH else "medium" if share >= HARD_ACCEL_MED else "low"
    ratio = during / others if others else float("nan")
    findings.append({
        "id": "aggressive_driving", "severity": sev,
        "title": f"{len(runs)} hard-acceleration events and {n_brake} hard-braking events",
        "detail": (f"During hard acceleration {label} output averages {during:.2f} g/s, about {ratio:.1f}x the rest of the trip ({others:.2f} g/s)."
                   if ha.any() else "Hard braking events were detected."),
        "evidence": {"hard_accel_events": len(runs), "hard_accel_seconds": int(ha.sum()), "hard_accel_share": _r(share),
                     "hard_brake_events": n_brake, "rate_during": _r(during), "rate_otherwise": _r(others)},
        "tip": TIPS["aggressive_driving"],
    })


def _cold_finding(findings, feats, label):
    cold = feats["cold_start"].values == 1
    if cold.sum() < 20 or (~cold).sum() < 20:
        return
    a, b = feats.loc[cold, "pred"].mean(), feats.loc[~cold, "pred"].mean()
    ratio = a / b if b else float("nan")
    if not ratio >= COLD_RATIO_LOW:
        return
    findings.append({
        "id": "cold_start", "severity": "medium" if ratio >= COLD_RATIO_MED else "low",
        "title": "Higher output during the first 3 minutes (cold start)",
        "detail": f"{label} output averaged {a:.2f} g/s in the first 3 minutes versus {b:.2f} g/s afterwards.",
        "evidence": {"cold_mean": _r(a), "warm_mean": _r(b), "ratio": _r(ratio, 2), "cold_seconds": int(cold.sum())},
        "tip": TIPS["cold_start"],
    })


def _speed_finding(findings, feats, label):
    hs = feats["high_speed"].values == 1
    share = float(hs.mean())
    if share < HIGH_SPEED_SHARE:
        return
    findings.append({
        "id": "high_speed", "severity": "low",
        "title": f"{round(100 * share)}% of the trip above {C.HIGH_SPEED} km/h",
        "detail": f"{label} output averaged {feats.loc[hs, 'pred'].mean():.2f} g/s at those speeds versus {feats.loc[~hs, 'pred'].mean():.2f} g/s below them.",
        "evidence": {"high_speed_share": _r(share), "rate_high": _r(feats.loc[hs, 'pred'].mean()),
                     "rate_other": _r(feats.loc[~hs, 'pred'].mean())},
        "tip": TIPS["high_speed"],
    })


def _group_finding(findings, groups, label):
    pos = [g for g in groups if g["mean_effect"] > 0][:2]
    if not pos:
        return
    names = " and ".join(g["group"].lower() for g in pos)
    f = {
        "id": "top_drivers", "severity": "info",
        "title": f"Biggest upward push on {label}: {names}",
        "detail": "; ".join(f"{g['group']} adds {g['mean_effect']:.3f} g/s on average versus a typical prediction" for g in pos),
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
    if r2 >= FIT_GOOD:
        sev, title = "info", "Model agrees well with the measured values"
    elif r2 >= FIT_OK:
        sev, title = "medium", "Model only partly agrees with the measured values"
    else:
        sev, title = "high", "Model disagrees with the measured values"
    findings.append({
        "id": "model_vs_measured", "severity": sev, "title": title,
        "detail": f"On this trip the prediction explains {round(100 * max(r2, 0))}% of the variation in the measured {label} rate (R2 {r2:.2f}, average error {mae:.2f} g/s)."
                  + ("" if sev == "info" else " Treat the explanations below with extra caution; a sensor problem or an unusual vehicle are possible reasons."),
        "evidence": out,
    })

    # sustained stretches where the measurement sits well above what driving explains
    resid = pd.Series(np.where(ok, y - feats["pred"].values, np.nan)).rolling(10, min_periods=5).mean().values
    thr = EXCESS_REL * float(np.nanmean(y))
    mask = np.nan_to_num(resid, nan=-1) > thr
    runs = [r for r in _runs(mask, feats["trip_id"].values, feats["timestamp"].values.astype("datetime64[ns]"))
            if r[1] - r[0] + 1 >= EXCESS_WINDOW_S]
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
            "id": "excess_emission", "severity": "high" if share >= 0.15 else "medium",
            "title": f"{label} output above what driving style explains in {len(wins)} stretch(es)",
            "detail": f"About {excess:.0f} g of extra {label} ({round(100 * share)}% of the measured total) that the model cannot explain from speed, revs, load and acceleration.",
            "evidence": {"windows": wins[:3], "excess_g": _r(excess, 1), "share_of_measured": _r(share)},
            "tip": TIPS["excess_emission"],
        })
    return out


def _data_findings(findings, raw: pd.DataFrame, feats: pd.DataFrame):
    ts = pd.to_datetime(raw.get("DateTime"), errors="coerce").dropna().sort_values()
    if len(ts) > 2:
        step = float(ts.diff().dt.total_seconds().dropna().median())
        if abs(step - 1.0) > 0.2:
            findings.append({
                "id": "data_sampling", "severity": "high",
                "title": f"Data is not sampled once per second (typical step {step:g} s)",
                "detail": "The models were trained on 1 Hz data and the lag and rolling features assume 1-second steps, so predictions can be off.",
                "evidence": {"median_step_s": _r(step, 2)},
            })
    sigs = [c for c in C.INPUT_SIGNALS if c in raw.columns and c != "DateTime"]
    num = raw[sigs].apply(pd.to_numeric, errors="coerce")
    miss = {c: float(num[c].isna().mean()) for c in sigs}
    bad = {c: _r(v, 3) for c, v in miss.items() if v > MAX_MISSING}
    if bad:
        findings.append({
            "id": "data_missing", "severity": "medium",
            "title": f"{len(bad)} sensor column(s) are more than {round(100 * MAX_MISSING)}% empty",
            "detail": "Missing readings are filled for up to 3 s only; rows with longer gaps are skipped. Columns: " + ", ".join(sorted(bad)),
            "evidence": {"missing_share": bad},
        })
    oor = {}
    for c, (lo, hi) in C.PHYSICAL_LIMITS.items():
        if c in num.columns:
            n = int(((num[c] < lo) | (num[c] > hi)).sum())
            if n:
                oor[c] = n
    if oor and sum(oor.values()) / max(len(raw), 1) > 0.01:
        findings.append({
            "id": "data_out_of_range", "severity": "medium",
            "title": "Some readings are outside physically possible ranges",
            "detail": "Those values were ignored. Columns: " + ", ".join(f"{c} ({n})" for c, n in oor.items()),
            "evidence": {"counts": oor},
        })
    used = len(feats) / max(len(raw), 1)
    if used < 1 - MAX_ROWS_LOST:
        findings.append({
            "id": "data_rows_lost", "severity": "medium",
            "title": f"Only {round(100 * used)}% of the uploaded rows could be used",
            "detail": "The rest were dropped: gaps, missing values, the first seconds of each trip (needed for history) or trips shorter than 30 s.",
            "evidence": {"rows_uploaded": int(len(raw)), "rows_used": int(len(feats))},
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


def to_jsonable(o):
    if isinstance(o, dict):
        return {str(k): to_jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [to_jsonable(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if not np.isfinite(o) else float(o)
    if isinstance(o, (np.bool_,)):
        return bool(o)
    return o
