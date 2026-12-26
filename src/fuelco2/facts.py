"""Trip facts (Stage II, module M2): every number about a trip, computed once and without any language.

``summarise`` takes the per-second frame produced by the analysis (features plus a ``pred`` column in g/s at 1 Hz)
and returns a ``TripFacts`` object. Findings (M4) and answers (M5) may only quote what is in here.
Numbers are unrounded floats; rounding happens where a sentence is written.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import numpy as np
import pandas as pd

from . import config as C

FUEL_DENSITY_G_PER_L = 745.0  # petrol; the vehicle's fuel type will override this in the app
MAX_RUN_GAP_S = 2             # a run of flagged seconds survives gaps of up to 2 s


@dataclass
class TripFacts:
    target: str                      # "co2" or "fuel"
    unit: str                        # always g/s for rates
    definitions: dict                # thresholds used, so they can be questioned
    trips: list[dict]
    totals: dict
    idle: dict
    events: dict
    speed: dict
    cold_start: dict
    peaks: list[dict]
    peer: dict | None
    quality: dict
    mileage: dict | None = None

    def to_dict(self) -> dict:
        return to_jsonable(asdict(self))


def runs(mask: np.ndarray, trip_ids: np.ndarray, ts: np.ndarray, max_gap: int = MAX_RUN_GAP_S) -> list[tuple[int, int]]:
    """(start, end) index pairs of consecutive True values within one trip."""
    out, start, prev = [], None, None
    for i in np.flatnonzero(mask):
        if start is None:
            start = prev = i
            continue
        same = trip_ids[i] == trip_ids[prev] and (ts[i] - ts[prev]) / np.timedelta64(1, "s") <= max_gap
        if same:
            prev = i
        else:
            out.append((start, prev))
            start = prev = i
    if start is not None:
        out.append((start, prev))
    return out


def data_quality(raw: pd.DataFrame | None, used_rows: int) -> dict:
    """What was wrong with the uploaded file itself (sampling step, empty sensors, out-of-range readings, rows lost)."""
    if raw is None:
        return {"rows_uploaded": None, "rows_used": int(used_rows), "share_used": None, "median_step_s": None,
                "missing_share": {}, "out_of_range": {}}
    ts = pd.to_datetime(raw.get("DateTime"), errors="coerce").dropna().sort_values()
    step = float(ts.diff().dt.total_seconds().dropna().median()) if len(ts) > 2 else None
    sigs = [c for c in C.INPUT_SIGNALS if c in raw.columns and c != "DateTime"]
    num = raw[sigs].apply(pd.to_numeric, errors="coerce")
    missing = {c: float(num[c].isna().mean()) for c in sigs}
    oor = {}
    for c, (lo, hi) in C.PHYSICAL_LIMITS.items():
        if c in num.columns:
            n = int(((num[c] < lo) | (num[c] > hi)).sum())
            if n:
                oor[c] = n
    return {"rows_uploaded": int(len(raw)), "rows_used": int(used_rows), "share_used": used_rows / max(len(raw), 1),
            "median_step_s": step, "missing_share": missing, "out_of_range": oor}


def summarise(feats: pd.DataFrame, target: str, reference: dict | None = None, vehicle_class: str | None = None,
              raw: pd.DataFrame | None = None, top_peaks: int = 5) -> TripFacts:
    """Compute the facts from a per-second frame. Required columns: trip_id, timestamp, elapsed, pred, dist_inc,
    is_idle, hard_accel, hard_brake, cold_start, high_speed, and the vehicle speed column."""
    f = feats.reset_index(drop=True)
    n = len(f)
    pred = f["pred"].to_numpy(dtype=float)
    speed = f["Vehicle Speed [km.h-1]"].to_numpy(dtype=float)
    ids = f["trip_id"].to_numpy()
    ts = f["timestamp"].to_numpy().astype("datetime64[ns]")
    dist = float(f["dist_inc"].sum())
    total = float(pred.sum())  # 1 Hz, so a rate in g/s summed over seconds is grams

    trips = []
    for tid, g in f.groupby("trip_id", sort=False):
        trips.append({"trip_id": str(tid), "start": g["timestamp"].iloc[0].isoformat(), "end": g["timestamp"].iloc[-1].isoformat(),
                      "duration_s": int(len(g)), "distance_km": float(g["dist_inc"].sum()), "rows_used": int(len(g))})

    totals = {"estimated_g": total, "mean_rate_gs": float(pred.mean()) if n else None,
              "p90_rate_gs": float(np.percentile(pred, 90)) if n else None, "peak_rate_gs": float(pred.max()) if n else None,
              "distance_km": dist, "g_per_km": total / dist if dist >= 0.5 else None, "seconds": n, "measured_g": None}
    col = C.TARGETS.get(target)
    if col in f.columns and f[col].notna().any():
        totals["measured_g"] = float(f[col].clip(lower=0).sum())

    idle = f["is_idle"].to_numpy() == 1
    idle_facts = {"seconds": int(idle.sum()), "share": float(idle.mean()) if n else None,
                  "estimated_g_while_idle": float(pred[idle].sum()) if idle.any() else 0.0}

    ha, hb = f["hard_accel"].to_numpy() == 1, f["hard_brake"].to_numpy() == 1
    events = {"hard_accel": [_event(f, s, e, "Acceleration [m.s-2]", max) for s, e in runs(ha, ids, ts)] if "Acceleration [m.s-2]" in f else [],
              "hard_brake": [_event(f, s, e, "Acceleration [m.s-2]", min) for s, e in runs(hb, ids, ts)] if "Acceleration [m.s-2]" in f else [],
              "hard_accel_seconds": int(ha.sum()), "hard_accel_share": float(ha.mean()) if n else None,
              "hard_brake_seconds": int(hb.sum()),
              "mean_rate_during_hard_accel_gs": float(pred[ha].mean()) if ha.any() else None,
              "mean_rate_otherwise_gs": float(pred[~ha].mean()) if (~ha).any() else None}

    hs = f["high_speed"].to_numpy() == 1
    stopped = speed < C.IDLE_SPEED
    stops = sum(len(runs(stopped & (ids == t), ids, ts)) for t in pd.unique(ids))
    speed_facts = {"high_speed_share": float(hs.mean()) if n else None, "mean_speed_kmh": float(speed.mean()) if n else None,
                   "stops": int(stops), "stops_per_km": stops / dist if dist >= 0.5 else None,
                   "mean_rate_high_speed_gs": float(pred[hs].mean()) if hs.any() else None,
                   "mean_rate_other_speed_gs": float(pred[~hs].mean()) if (~hs).any() else None}

    cold = f["cold_start"].to_numpy() == 1
    cold_facts = {"seconds_in_window": int(cold.sum()), "mean_rate_cold_gs": None, "mean_rate_warm_gs": None, "ratio": None,
                  "extra_g_vs_warm": None}
    m = C.FINDINGS["cold_min_seconds"]
    if cold.sum() >= m and (~cold).sum() >= m:
        a, b = float(pred[cold].mean()), float(pred[~cold].mean())
        cold_facts.update(mean_rate_cold_gs=a, mean_rate_warm_gs=b, ratio=a / b if b else None, extra_g_vs_warm=(a - b) * int(cold.sum()))

    peaks = _peaks(f, pred, ids, ts, top_peaks)

    peer = None
    if reference:
        ref = reference.get(vehicle_class) or reference.get("all")
        if ref:
            peer = {"class": vehicle_class if reference.get(vehicle_class) else "all", "training_mean_rate_gs": ref.get("mean_rate"),
                    "training_p90_rate_gs": ref.get("p90_rate"), "training_g_per_km": ref.get("per_km"),
                    "vs_peer_ratio_rate": totals["mean_rate_gs"] / ref["mean_rate"] if ref.get("mean_rate") and n else None,
                    "vs_peer_ratio_per_km": totals["g_per_km"] / ref["per_km"] if ref.get("per_km") and totals["g_per_km"] else None}

    mileage = None
    if target == "fuel" and dist >= 0.5:
        litres = total / FUEL_DENSITY_G_PER_L
        mileage = {"litres": litres, "l_per_100km": 100 * litres / dist, "km_per_l": dist / litres, "density_g_per_l": FUEL_DENSITY_G_PER_L,
                   "assumption": "petrol"}

    return TripFacts(
        target=target, unit="g/s",
        definitions={"distance": "integral of the OBD vehicle speed at 1 Hz (no odometer in the data)",
                     "idle": f"speed under {C.IDLE_SPEED} km/h and engine speed under {C.IDLE_RPM} rpm",
                     "hard_accel_ms2": C.HARD_ACCEL, "hard_brake_ms2": C.HARD_BRAKE, "high_speed_kmh": C.HIGH_SPEED,
                     "cold_start_seconds": C.COLD_START_SECONDS, "trip_gap_s": C.TRIP_GAP_SECONDS, "min_trip_s": C.MIN_TRIP_SECONDS,
                     "peak": "run of seconds at or above the 95th percentile of the trip's own estimates"},
        trips=trips, totals=totals, idle=idle_facts, events=events, speed=speed_facts, cold_start=cold_facts,
        peaks=peaks, peer=peer, quality=data_quality(raw, n), mileage=mileage)


def _event(f: pd.DataFrame, s: int, e: int, col: str, agg) -> dict:
    seg = f.iloc[s:e + 1]
    return {"trip_id": str(seg["trip_id"].iloc[0]), "start_elapsed_s": float(seg["elapsed"].iloc[0]),
            "duration_s": int(e - s + 1), "peak_value": float(agg(seg[col]))}


def _peaks(f: pd.DataFrame, pred: np.ndarray, ids, ts, k: int) -> list[dict]:
    if len(pred) == 0:
        return []
    thr = max(float(np.percentile(pred, 95)), 1e-9)
    med = float(np.median(pred))
    out = []
    for s, e in runs(pred >= thr, ids, ts):
        seg = slice(s, e + 1)
        out.append({"trip_id": str(f["trip_id"].iloc[s]), "start_elapsed_s": float(f["elapsed"].iloc[s]),
                    "time": pd.Timestamp(f["timestamp"].iloc[s]).strftime("%H:%M:%S"), "duration_s": int(e - s + 1),
                    "peak_gs": float(pred[seg].max()), "mean_gs": float(pred[seg].mean()),
                    "extra_g_vs_median": float(np.clip(pred[seg] - med, 0, None).sum()), "row_start": int(s), "row_end": int(e)})
    out.sort(key=lambda p: -p["extra_g_vs_median"])
    return out[:k]


def to_jsonable(o):
    if isinstance(o, dict):
        return {str(k): to_jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [to_jsonable(v) for v in o]
    if isinstance(o, np.integer):
        return int(o)
    if isinstance(o, np.floating):
        return None if not np.isfinite(o) else float(o)
    if isinstance(o, np.bool_):
        return bool(o)
    return o
