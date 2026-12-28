"""Mileage and cost: fuel used, km per litre, litres per 100 km, miles per gallon, and what a trip cost.

The analysis reports grams (of fuel, or of CO2). Mileage needs litres, so the fuel type decides the conversion:
a fuel report divides by the density of the fuel; a CO2 report divides by the CO2 one litre of that fuel releases.
Both are standard approximate figures, so a CO2-based mileage is always an estimate and says so.
"""
from __future__ import annotations

from typing import Any

# grams of fuel per litre, and grams of CO2 released by burning one litre (standard approximate figures)
FUELS = {
    "petrol": {"density_g_per_l": 745.0, "co2_g_per_l": 2310.0},
    "diesel": {"density_g_per_l": 832.0, "co2_g_per_l": 2680.0},
}
FUELS["hybrid"] = FUELS["other"] = FUELS["petrol"]          # a hybrid burns petrol; for "other" petrol is the assumption we state
KM_PER_L_TO_MPG_US = 2.35215                                # 1 km per litre = 2.35215 miles per US gallon
KM_PER_L_TO_MPG_UK = 2.82481                                # ... and 2.82481 miles per imperial gallon
MIN_DISTANCE_KM = 0.5                                       # below this the ratio is too noisy to quote


def _r(x: float, n: int = 1) -> float:
    return round(float(x), n)


def fuel_info(fuel_type: str | None) -> dict:
    return FUELS.get((fuel_type or "petrol").lower(), FUELS["petrol"])


def litres_used(target_is_fuel: bool, total_g: float, fuel_type: str | None) -> float:
    info = fuel_info(fuel_type)
    return total_g / (info["density_g_per_l"] if target_is_fuel else info["co2_g_per_l"])


def co2_kg(target_is_fuel: bool, total_g: float, fuel_type: str | None) -> float:
    return (total_g if not target_is_fuel else litres_used(True, total_g, fuel_type) * fuel_info(fuel_type)["co2_g_per_l"]) / 1000.0


def compute(total_g: float, distance_km: float, target_is_fuel: bool, fuel_type: str | None = "petrol") -> dict | None:
    """Everything mileage-related for one amount of fuel (or CO2) and one distance, or None when the distance is too short."""
    if not distance_km or distance_km < MIN_DISTANCE_KM or total_g <= 0:
        return None
    ft = (fuel_type or "petrol").lower()
    litres = litres_used(target_is_fuel, total_g, ft)
    kml = distance_km / litres
    out: dict[str, Any] = {
        "litres": _r(litres, 2), "km_per_l": _r(kml, 1), "l_per_100km": _r(100 * litres / distance_km, 1),
        "mpg_us": _r(kml * KM_PER_L_TO_MPG_US, 1), "mpg_uk": _r(kml * KM_PER_L_TO_MPG_UK, 1),
        "co2_kg": _r(co2_kg(target_is_fuel, total_g, ft), 2), "fuel_type": ft if ft in FUELS else "petrol",
    }
    if target_is_fuel:
        out["mileage_note"] = f"Worked out from the fuel the engine used, assuming {out['fuel_type']}."
    else:
        out["mileage_note"] = (f"This is an estimate: it is worked out from the CO2 released, assuming {out['fuel_type']} "
                               f"(about {fuel_info(ft)['co2_g_per_l']:g} grams of CO2 per litre).")
    if ft == "other":
        out["mileage_note"] += " Your car's fuel type is set to other, so petrol was assumed."
    return out


def with_mileage(facts: dict, fuel_type: str | None) -> dict:
    """A copy of the report's facts that uses the vehicle's real fuel type (reports are stored assuming petrol), and adds what the chat
    needs in litres and counts: the fuel wasted idling, and how many hard accelerations and brakings there were."""
    s = facts.get("summary") or {}
    is_fuel = str(s.get("target", "")).lower().startswith("fuel")
    m = compute(float(s.get("total_g") or 0), float(s.get("distance_km") or 0), is_fuel, fuel_type)
    summary = {k: v for k, v in s.items() if k not in ("litres", "km_per_l", "l_per_100km", "mileage_note", "mpg_us", "mpg_uk", "co2_kg", "fuel_type")}
    if m:
        summary.update(m)
    out = {**facts, "summary": summary}
    tf = facts.get("trip_facts")
    if tf:
        tf = {**tf}
        idle = dict(tf.get("idle") or {})
        if idle.get("estimated_g_while_idle") and m:
            idle["litres"] = _r(litres_used(is_fuel, float(idle["estimated_g_while_idle"]), fuel_type), 2)
        tf["idle"] = idle
        ev = dict(tf.get("events") or {})
        for k in ("hard_accel", "hard_brake"):
            if isinstance(ev.get(k), list):
                ev[k + "_count"] = len(ev[k])
        tf["events"] = ev
        out["trip_facts"] = tf
    return out


def cost(litres: float, distance_km: float, price_per_l: float, currency: str = "") -> dict:
    """What a trip (or a month) cost at the price the person gave. The price comes from them, never from us."""
    return {"price_per_l": _r(price_per_l, 2), "currency": currency, "amount": _r(litres * price_per_l, 2),
            "per_km": _r(litres * price_per_l / distance_km, 2) if distance_km else None, "litres": _r(litres, 2)}
