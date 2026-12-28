"""What a driver's earlier drives say: one summary per uploaded log, per car and per month, so the chat can answer
"what is my average mileage", "is it getting better", "which car is more efficient", "this month against last month".

Everything here is computed from stored report facts (never from raw data) and written without dates or names:
months are "months ago", cars are "car 1", "car 2" and drives are "drive 1", "drive 2" (oldest first). The server puts the
real car names back into the answer the person reads; they never go to a hosted model.
"""
from __future__ import annotations

from datetime import datetime, timezone

from . import mileage

MAX_DRIVES = 60
TREND_MIN_PCT = 5.0          # a change smaller than this between the older and newer half is called steady


def _r(x, n=1):
    return None if x is None else round(float(x), n)


def _when(created) -> datetime | None:
    """A stored timestamp as a datetime: SQLite keeps text, Postgres returns a datetime."""
    if isinstance(created, datetime):
        return created
    try:
        return datetime.fromisoformat(str(created).replace("Z", "+00:00"))
    except ValueError:
        return None


def _months_ago(created, now: datetime) -> int:
    d = _when(created)
    if d is None:
        return 0
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return max(0, (now.year - d.year) * 12 + (now.month - d.month))


def _one_per_upload(reports: list[dict]) -> list[dict]:
    """A log gives a fuel report and a CO2 report of the same drive: count it once, preferring the measured-fuel one."""
    best: dict[str, dict] = {}
    for r in reports:
        k = r["upload_id"]
        if k not in best or (r["target"] == "fuel" and best[k]["target"] != "fuel"):
            best[k] = r
    return list(best.values())


def _drive(r: dict, vehicle: dict) -> dict | None:
    s = (r.get("facts") or {}).get("summary") or {}
    m = mileage.compute(float(s.get("total_g") or 0), float(s.get("distance_km") or 0), r["target"] == "fuel", vehicle.get("fuel_type"))
    if not m:
        return None
    idle = ((r["facts"].get("trip_facts") or {}).get("idle") or {}).get("share")
    return {"distance_km": _r(s["distance_km"], 2), "litres": m["litres"], "km_per_l": m["km_per_l"], "l_per_100km": m["l_per_100km"],
            "mpg_us": m["mpg_us"], "co2_kg": m["co2_kg"], "idle_share": _r(idle, 3), "estimated": r["target"] != "fuel"}


def _trend(drives: list[dict]) -> tuple[str | None, float | None]:
    ok = [d for d in drives if d["km_per_l"]]
    if len(ok) < 4:
        return None, None
    half = len(ok) // 2
    older, newer = ok[:half], ok[-half:]

    def avg(ds):
        return sum(d["distance_km"] for d in ds) / sum(d["litres"] for d in ds)
    a, b = avg(older), avg(newer)
    pct = 100 * (b - a) / a
    return ("improving" if pct >= TREND_MIN_PCT else "getting worse" if pct <= -TREND_MIN_PCT else "steady"), _r(pct, 1)


def _agg(ds: list[dict]) -> dict:
    dist, lit = sum(d["distance_km"] for d in ds), sum(d["litres"] for d in ds)
    return {"drives": len(ds), "distance_km": _r(dist, 1), "litres": _r(lit, 1),
            "km_per_l": _r(dist / lit, 1) if lit else None, "l_per_100km": _r(100 * lit / dist, 1) if dist else None,
            "co2_kg": _r(sum(d["co2_kg"] for d in ds), 1)}


def build(vehicles: list[dict], reports_by_vehicle: dict[str, list[dict]], current_report_id: str | None = None,
          now: datetime | None = None) -> dict | None:
    """vehicles: the person's cars; reports_by_vehicle: vehicle id -> that car's reports (with facts). None when there is nothing to say."""
    now = now or datetime.now(timezone.utc)
    rows: list[dict] = []
    for v in vehicles:
        for r in _one_per_upload(reports_by_vehicle.get(v["id"], [])):
            d = _drive(r, v)
            if d:
                rows.append({"v": v, "r": r, "d": d, "m": _months_ago(r["created_at"], now)})
    if not rows:
        return None
    rows.sort(key=lambda x: (_when(x["r"]["created_at"]) or now).timestamp())
    rows = rows[-MAX_DRIVES:]
    cars_alias: dict[str, str] = {}
    for x in rows:
        cars_alias.setdefault(x["v"]["id"], f"car {len(cars_alias) + 1}")
    current_upload = next((x["r"]["upload_id"] for x in rows if x["r"]["id"] == current_report_id), None)
    drives = []
    for i, x in enumerate(rows, 1):
        drives.append({"alias": f"drive {i}", "car": cars_alias[x["v"]["id"]], "months_ago": x["m"], **x["d"],
                       "this_one": x["r"]["upload_id"] == current_upload})
    cars, names = [], {}
    for vid, alias in cars_alias.items():
        mine = [d for d in drives if d["car"] == alias]
        v = next(x["v"] for x in rows if x["v"]["id"] == vid)
        names[alias] = v["name"]
        trend, pct = _trend(mine)
        ranked = sorted(mine, key=lambda d: d["km_per_l"])
        months: dict[int, list[dict]] = {}
        for d in mine:
            months.setdefault(d["months_ago"], []).append(d)
        cars.append({"alias": alias, "fuel_type": v.get("fuel_type", "petrol"), "vehicle_class": v.get("vehicle_class"), "model_year": v.get("model_year"),
                     "this_car": any(d["this_one"] for d in mine), **_agg(mine),
                     "best_drive": {"alias": ranked[-1]["alias"], "km_per_l": ranked[-1]["km_per_l"], "months_ago": ranked[-1]["months_ago"]},
                     "worst_drive": {"alias": ranked[0]["alias"], "km_per_l": ranked[0]["km_per_l"], "months_ago": ranked[0]["months_ago"]},
                     "trend": trend, "trend_change_percent": pct,
                     "by_month": [{"months_ago": m, **_agg(ds)} for m, ds in sorted(months.items())]})
    out = {"cars": cars, "drives": drives, "total": _agg(drives)}
    cur = next((d for d in drives if d["this_one"]), None)
    if cur:
        car = next(c for c in cars if c["alias"] == cur["car"])
        others = [d for d in drives if d["car"] == cur["car"] and not d["this_one"]]
        if others:
            avg_others = _agg(others)["km_per_l"]
            out["this_drive_vs_usual"] = {"km_per_l_this": cur["km_per_l"], "km_per_l_usual": avg_others,
                                          "percent_difference": _r(100 * (cur["km_per_l"] - avg_others) / avg_others, 1),
                                          "rank": 1 + sum(1 for d in drives if d["car"] == cur["car"] and d["km_per_l"] > cur["km_per_l"]),
                                          "out_of": car["drives"]}
    out["_names"] = names           # server side only: removed before anything is sent anywhere (see chat.ChatSession)
    return out
