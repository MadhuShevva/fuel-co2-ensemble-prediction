"""Module 10: column mapping. Which column of an uploaded log is which signal, in which unit.

Two halves:

* `suggest(columns, sample_rows)` proposes a mapping. It never applies anything: the person confirms it. Names are read first (tokens of the header,
  the unit in brackets), then the first rows are checked for values that cannot belong to the named signal. A column with no usable name can still be
  proposed from its values alone, but never above `VALUE_ONLY_MAX`, so it is always shown for confirmation.
* `validate(mapping)` / `unit_factor(...)` / `apply(...)` turn a confirmed mapping into a renamed table and unit conversions for `ingest.read_upload`.

What is stored is a name for each signal and a unit, nothing else: no values, no file contents (`validate` refuses any other key).
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import config as C

TIME = "DateTime"
SPEED, RPM = "Vehicle Speed [km.h-1]", "Engine Speed [rpm]"

# short key -> the column name the models were trained on
SIGNALS: dict[str, str] = {
    "time": TIME, "speed": SPEED, "rpm": RPM, "gps_speed": "GPS Speed [km.h-1]", "latitude": "Latitude [deg]", "longitude": "Longitude [deg]",
    "altitude": "Altitude [m]", "acceleration": "Acceleration [m.s-2]", "intake_air_temp": "Intake Air Temperature [c]",
    "maf": "Mass Air Flow Rate [g.s-1]", "map": "Intake Manifold Absolute Pressure [kpa]", "baro": "Barometric Pressure [kpa]", "phi": "Phi",
    "ambient_temp": "Ambient Air Temperature [c]", "temperature": "Temperature [c]", "slope": "Slope [%]", "fuel_rate": C.FUEL_HISTORY_SIGNAL,
}
CANON_TO_KEY = {v: k for k, v in SIGNALS.items()}
PLAIN = {"time": "date and time", "speed": "vehicle speed", "rpm": "engine speed", "gps_speed": "GPS speed", "latitude": "latitude", "longitude": "longitude",
         "altitude": "altitude", "acceleration": "acceleration", "intake_air_temp": "intake air temperature", "maf": "mass air flow",
         "map": "intake manifold pressure", "baro": "barometric pressure", "phi": "air-fuel equivalence ratio (Phi)",
         "ambient_temp": "ambient air temperature", "temperature": "temperature", "slope": "road slope", "fuel_rate": "fuel rate"}
REQUIRED_KEYS = ("time", "speed", "rpm")

# -- units -------------------------------------------------------------------------------------------------------------------------------------
# For every signal: unit label -> (scale, offset) with  canonical = value * scale + offset.  The first label is the unit the models use.
_TEMP = {"C": (1.0, 0.0), "F": (5 / 9, -160 / 9), "K": (1.0, -273.15)}
_PRESSURE = {"kPa": (1.0, 0.0), "bar": (100.0, 0.0), "psi": (6.894757, 0.0), "hPa": (0.1, 0.0), "mbar": (0.1, 0.0), "Pa": (0.001, 0.0),
             "inHg": (3.386389, 0.0), "mmHg": (0.1333224, 0.0)}
_SPEED = {"km/h": (1.0, 0.0), "mph": (1.609344, 0.0), "m/s": (3.6, 0.0), "knots": (1.852, 0.0)}
UNITS: dict[str, dict[str, tuple[float, float]]] = {
    "time": {"datetime": (1.0, 0.0), "s": (1.0, 0.0), "ms": (0.001, 0.0)},
    "speed": _SPEED, "gps_speed": _SPEED, "rpm": {"rpm": (1.0, 0.0)},
    "latitude": {"deg": (1.0, 0.0)}, "longitude": {"deg": (1.0, 0.0)}, "altitude": {"m": (1.0, 0.0), "ft": (0.3048, 0.0)},
    "acceleration": {"m/s2": (1.0, 0.0), "g": (9.80665, 0.0), "km/h/s": (1 / 3.6, 0.0)},
    "intake_air_temp": _TEMP, "ambient_temp": _TEMP, "temperature": _TEMP, "map": _PRESSURE, "baro": _PRESSURE,
    "maf": {"g/s": (1.0, 0.0), "kg/h": (1000 / 3600, 0.0), "lb/min": (453.59237 / 60, 0.0), "g/min": (1 / 60, 0.0)},
    "phi": {"ratio": (1.0, 0.0)}, "slope": {"%": (1.0, 0.0)},
    # fuel: mass units are direct; volume units need the fuel's density, so they are millilitres per second here and multiplied in `unit_factor`
    "fuel_rate": {"g/s": (1.0, 0.0), "mL/s": (1.0, 0.0), "L/h": (1000 / 3600, 0.0), "L/min": (1000 / 60, 0.0),
                  "gal/h": (3785.411784 / 3600, 0.0), "gal/min": (3785.411784 / 60, 0.0)},
}
VOLUME_FUEL_UNITS = {"mL/s", "L/h", "L/min", "gal/h", "gal/min"}
FUEL_DENSITY_G_PER_ML = {"petrol": 0.745, "diesel": 0.832, "hybrid": 0.745, "other": 0.745}     # typical pump fuel at 15 C

_UNIT_WORDS = {
    "km/h": ["km/h", "kph", "kmh", "km.h-1", "km/hr", "kmph", "kilometers/hour", "kilometres/hour", "km h-1", "km/h."],
    "mph": ["mph", "miles/hour", "mi/h", "miles/hr"], "m/s": ["m/s", "m.s-1", "ms-1", "mps", "meters/second", "metres/second", "m s-1", "meters/sec"],
    "knots": ["kn", "kt", "knots"], "kPa": ["kpa"], "bar": ["bar"], "psi": ["psi"], "hPa": ["hpa"], "mbar": ["mbar", "mb"], "Pa": ["pa"],
    "inHg": ["inhg", "in.hg", "in/hg"], "mmHg": ["mmhg"], "C": ["c", "°c", "degc", "celsius", "℃", "deg c", "degreesc"], "F": ["f", "°f", "degf", "fahrenheit", "deg f"],
    "K": ["k", "kelvin"], "g/s": ["g/s", "g.s-1", "gps", "grams/second", "g/sec"], "kg/h": ["kg/h", "kg.h-1", "kg/hr"], "lb/min": ["lb/min", "lbs/min"],
    "g/min": ["g/min"], "m": ["m", "meters", "metres"], "ft": ["ft", "feet"], "m/s2": ["m/s2", "m.s-2", "m/s²", "ms-2", "m/s^2", "m s-2"], "g": ["g"],
    "km/h/s": ["km/h/s", "kph/s", "km.h-1.s-1"], "deg": ["deg", "°", "degrees", "degree"], "%": ["%", "percent"], "rpm": ["rpm", "r/min", "1/min"],
    "s": ["s", "sec", "seconds", "secs"], "ms": ["ms", "msec", "milliseconds"], "L/h": ["l/h", "l.h-1", "lph", "l/hr", "litres/hour", "liters/hour", "lt/h"],
    "L/min": ["l/min", "l/m", "lpm", "l.min-1"], "mL/s": ["ml/s", "ml.s-1"], "gal/h": ["gal/h", "gal/hr", "gph", "gal.h-1"], "gal/min": ["gal/min", "gpm"],
    "ratio": ["ratio", ":1", "lambda", "λ"],
}
_UNIT_BY_WORD = {w: u for u, ws in _UNIT_WORDS.items() for w in ws}


def canon_unit(raw: str) -> str | None:
    """The unit label for text like 'km.h-1', 'Meters/second' or '°F', or None when it is not a unit this module knows."""
    w = unicodedata.normalize("NFKC", str(raw)).strip().lower().replace(" ", "").rstrip(".")
    return _UNIT_BY_WORD.get(w) or _UNIT_BY_WORD.get(str(raw).strip().lower())


def default_unit(signal: str) -> str:
    return next(iter(UNITS[signal]))


def unit_factor(signal: str, unit: str, fuel_density: float | None = None) -> tuple[float, float, str] | None:
    """(scale, offset, plain description) so that canonical = value * scale + offset; None when the unit is the one the models use."""
    if signal not in UNITS or unit not in UNITS[signal]:
        raise ValueError(f"'{unit}' is not a unit this tool can read for {PLAIN.get(signal, signal)}.")
    scale, off = UNITS[signal][unit]
    if signal == "fuel_rate" and unit in VOLUME_FUEL_UNITS:
        if not fuel_density or fuel_density <= 0:
            raise ValueError("A fuel rate in litres or gallons needs the fuel type of the vehicle (petrol or diesel) to be converted to grams.")
        scale *= fuel_density
    if signal == "time":
        return None if unit == "datetime" else (scale, 0.0, f"{unit} since the start to seconds")
    if scale == 1.0 and off == 0.0:
        return None
    return scale, off, f"{unit} to {default_unit(signal)}"


# -- header parsing ----------------------------------------------------------------------------------------------------------------------------
_GROUP = re.compile(r"\s*[\[(]([^\[\]()]*)[\])]\s*$")


def split_header(header: str) -> tuple[str, str | None]:
    """('Speed (GPS)', 'mph') for 'Speed (GPS)(mph)': the trailing bracket group is the unit only when it is a known unit."""
    h = unicodedata.normalize("NFKC", str(header)).strip()
    m = _GROUP.search(h)
    if m and canon_unit(m.group(1)):
        return h[: m.start()].strip(), canon_unit(m.group(1))
    return h, None


def _tokens(text: str) -> list[str]:
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)                                  # camelCase
    s = re.sub(r"[^A-Za-z0-9]+", " ", s.replace("_", " ")).lower()
    return s.split()


# -- name rules ---------------------------------------------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Rule:
    signal: str
    needs: tuple[frozenset, ...]          # every group must contribute one token (any token of the group)
    vocab: frozenset                      # tokens that are part of the signal's name; others count as extras (confidence goes down a little)
    bad: frozenset = frozenset()          # a token that rules the rule out
    conf: float = 0.95
    why: str = ""


def _r(signal, needs, vocab, bad=(), conf=0.95, why=""):
    return Rule(signal, tuple(frozenset(n) for n in needs), frozenset(vocab) | frozenset(t for n in needs for t in n), frozenset(bad), conf, why)


_COMMON_BAD = {"avg", "average", "mean", "max", "min", "maximum", "minimum", "trip", "diff", "difference", "vs", "target", "desired", "commanded", "limit", "setpoint",
               "percentage", "cost", "total", "stddev", "std", "peak", "since", "count", "distance", "odometer"}
_FILL = {"vehicle", "obd", "ecu", "sensor", "from", "the", "of", "value", "a", "absolute", "calculated", "rate", "reading", "data"}

RULES: list[Rule] = [
    _r("time", [{"datetime", "timestamp", "datetimeutc", "stamp"}], {"date", "time", "device"}, conf=0.95, why="the name says it is a date and time"),
    _r("time", [{"date"}, {"time"}], {"device", "local", "utc"}, conf=0.95, why="the name says it is a date and time"),
    _r("time", [{"device", "local", "system", "phone", "log"}, {"time", "date"}], {"stamp"}, bad=_COMMON_BAD | {"speed", "accuracy"}, conf=0.93, why="the name says it is the device clock"),
    _r("time", [{"gps"}, {"time"}], {"utc"}, bad=_COMMON_BAD | {"speed", "accuracy"}, conf=0.7, why="GPS clock; the device clock is better if the file has one"),
    _r("gps_speed", [{"gps", "gnss"}, {"speed", "spd", "velocity"}], {"meters", "second", "kmh", "mph", "kph"}, bad=_COMMON_BAD, conf=0.95, why="the name says GPS speed"),
    _r("speed", [{"speed", "vss", "velocity", "kph", "mph", "kmh"}], {"vehicle", "obd", "ecu", "vss", "high", "resolution", "kph", "mph", "kmh", "car", "road"},
       bad=_COMMON_BAD | {"gps", "gnss", "engine", "motor", "wheel", "fan", "compressor", "turbo", "primary", "secondary", "shaft", "wind", "idle", "cruise", "rpm",
                          "angular", "spindle", "pump"}, conf=0.93, why="the name says vehicle speed"),
    _r("rpm", [{"rpm", "revs", "revolutions"}], {"engine", "speed", "crank", "ecu", "obd"}, bad=_COMMON_BAD | {"fan", "motor", "idle", "primary", "turbo", "pump", "wheel"},
       conf=0.96, why="the name says engine speed in rpm"),
    _r("rpm", [{"engine"}, {"speed"}], {"rpm", "obd", "ecu"}, bad=_COMMON_BAD | {"gps", "motor", "primary", "fan", "idle", "load", "run", "torque"}, conf=0.95, why="the name says engine speed"),
    _r("latitude", [{"latitude", "lat", "lati"}], {"gps", "deg", "degrees", "decimal"}, bad=_COMMON_BAD | {"accuracy"}, why="the name says latitude"),
    _r("longitude", [{"longitude", "lon", "lng", "long", "longtitude", "longi"}], {"gps", "deg", "degrees", "decimal"}, bad=_COMMON_BAD | {"accuracy", "term", "trim", "fuel"}, why="the name says longitude"),
    _r("altitude", [{"altitude", "elevation", "alt"}], {"gps", "above", "sea", "level", "m", "ft"}, bad=_COMMON_BAD | {"accuracy", "barometric"}, why="the name says altitude"),
    _r("acceleration", [{"acceleration", "accel", "acc"}], {"vehicle", "longitudinal", "m", "s2"}, bad=_COMMON_BAD | {"sensor", "pedal", "x", "y", "z", "axis", "lateral", "pedal"},
       conf=0.9, why="the name says vehicle acceleration"),
    _r("intake_air_temp", [{"iat"}], set(), conf=0.95, why="IAT is the intake air temperature"),
    _r("intake_air_temp", [{"intake"}, {"air"}, {"temp", "temperature"}], {"deg"}, bad=_COMMON_BAD | {"boost", "manifold", "pressure"}, why="the name says intake air temperature"),
    _r("ambient_temp", [{"ambient", "outside", "outdoor", "external"}, {"temp", "temperature"}], {"air"}, bad=_COMMON_BAD | {"pressure", "light"}, why="the name says ambient air temperature"),
    _r("maf", [{"maf"}], {"air", "flow", "rate", "g", "s", "mass"}, bad=_COMMON_BAD | {"voltage", "volts"}, why="MAF is the mass air flow"),
    _r("maf", [{"mass"}, {"air", "airflow"}, {"flow", "airflow", "rate"}], {"air", "airflow", "rate"}, bad=_COMMON_BAD | {"voltage", "volts", "circuit", "fuel"}, why="the name says mass air flow"),
    _r("maf", [{"air"}, {"flow"}, {"rate"}], {"maf", "mass"}, bad=_COMMON_BAD | {"voltage", "volts", "fuel"}, conf=0.85, why="the name says air flow rate"),
    _r("map", [{"map"}], {"manifold", "absolute", "pressure"}, bad=_COMMON_BAD | {"fuel", "rail", "evap", "vapor", "vapour", "boost", "delta"}, why="MAP is the intake manifold pressure"),
    _r("map", [{"intake"}, {"manifold"}, {"pressure", "absolute", "map", "vacuum"}], {"absolute", "pressure"}, bad=_COMMON_BAD | {"fuel", "rail", "evap", "vapor", "boost", "delta", "relative", "temperature"},
       why="the name says intake manifold pressure"),
    _r("map", [{"manifold"}, {"absolute"}, {"pressure"}], {"intake"}, bad=_COMMON_BAD | {"fuel", "rail", "evap", "boost", "delta", "relative"}, conf=0.9, why="the name says manifold absolute pressure"),
    _r("baro", [{"barometric", "barometer", "baro"}], {"pressure", "absolute", "from", "vehicle", "on", "android", "device"}, bad=_COMMON_BAD, conf=0.93,
       why="the name says barometric pressure"),
    _r("phi", [{"phi"}], set(), conf=0.9, why="Phi is the air-fuel equivalence ratio"),
    _r("temperature", [{"temperature"}], {"deg"}, bad=_COMMON_BAD | {"coolant", "oil", "air", "intake", "ambient", "exhaust", "catalyst", "battery", "boost", "ecu", "cabin", "transmission"},
       conf=0.7, why="a plain 'temperature' column; confirm what it measures"),
    _r("slope", [{"slope", "grade", "gradient"}], {"road", "percent"}, bad=_COMMON_BAD | {"fuel"}, why="the name says road slope"),
    _r("fuel_rate", [{"fuel"}, {"rate", "rate1", "flow", "consumption"}], {"hour", "minute", "per", "direct", "from", "ecu", "instant", "engine"},
       bad=_COMMON_BAD | {"trim", "rail", "pressure", "level", "economy", "used", "tank", "remaining", "kilometers", "miles", "litres", "mpg", "kpl", "l", "ratio", "air", "cost"},
       conf=0.9, why="the name says fuel rate"),
]
_TIME_ELAPSED = [
    _r("time", [{"time", "t", "elapsed", "seconds", "sec"}], {"s", "ms", "since", "start", "engine", "run", "runtime", "journey", "elapsed", "ms", "secs"},
       bad={"gps", "device", "idle", "remaining", "stationary", "moving", "whilst", "mil", "cel", "lit", "warm", "ups", "codes", "cleared", "average", "avg", "latency", "response"},
       conf=0.8, why="the name looks like elapsed time"),
]
_ELAPSED_WORDS = {"engine", "run", "runtime", "since", "start", "journey", "trip"}


def _name_candidates(header: str) -> list[tuple[str, float, str]]:
    base, unit = split_header(header)
    toks = _tokens(base)
    if not toks:
        return []
    out: dict[str, tuple[float, str]] = {}
    for r in RULES + _TIME_ELAPSED:
        if r.bad & set(toks) or any(not (g & set(toks)) for g in r.needs):
            continue
        extras = [t for t in toks if t not in r.vocab and t not in _FILL and not re.fullmatch(r"\d+|[0-9a-f]{3}", t)]
        if r in _TIME_ELAPSED and extras:
            continue                                                                  # "Injection time" is not a clock: elapsed time is only 'time', 'run time since start' and the like
        conf = r.conf - 0.04 * len(extras) - 0.002 * len(toks)                        # the shorter, plainer name wins a tie
        if r.signal == "time" and r.vocab and _ELAPSED_WORDS & set(toks):
            conf = min(conf, 0.65)
        if r.signal == "speed" and set(toks) <= {"kph", "mph", "kmh"}:
            conf = min(conf, 0.85)
        if unit is not None and unit == default_unit(r.signal):
            conf += 0.01                                                              # the unit the models use wins a tie (Fuel Rate [l.h-1] vs Fuel Rate1 [g.s-1])
        if conf > 0.2 and (r.signal not in out or conf > out[r.signal][0]):
            out[r.signal] = (conf, r.why)
    return [(s, c, w) for s, (c, w) in out.items()]


# -- values ------------------------------------------------------------------------------------------------------------------------------------
@dataclass
class Stats:
    n: int
    numeric: float
    lo: float
    hi: float
    median: float
    p95: float
    zero_share: float
    step_median: float
    monotonic: bool
    datetime_like: bool


_DT = re.compile(r"\d{1,4}[-/. ][A-Za-z0-9]{1,3}[-/. ]\d{1,4}|\d{1,2}:\d{2}")
NUM_CLEAN = re.compile(r"^\s*[-+]?(\d+([.,]\d*)?|[.,]\d+)([eE][-+]?\d+)?\s*$")


def _to_float(s: str) -> float:
    s = str(s).strip().replace(",", ".") if NUM_CLEAN.match(str(s)) else ""
    try:
        return float(s)
    except ValueError:
        return float("nan")


def column_stats(values: list[str]) -> Stats | None:
    vals = [str(v).strip() for v in values if str(v).strip() != ""]
    if len(vals) < 5:
        return None
    dt_like = sum(1 for v in vals if _DT.search(v) and not NUM_CLEAN.match(v)) / len(vals) > 0.8
    x = np.array([_to_float(v) for v in vals])
    ok = np.isfinite(x)
    numeric = float(ok.mean())
    if not ok.any():
        return Stats(len(vals), 0.0, math.nan, math.nan, math.nan, math.nan, 0.0, math.nan, False, dt_like)
    xf = x[ok]
    d = np.diff(xf)
    return Stats(len(vals), numeric, float(xf.min()), float(xf.max()), float(np.median(xf)), float(np.percentile(xf, 95)), float((xf == 0).mean()),
                 float(np.median(np.abs(d))) if len(d) else 0.0, bool(len(d) and (d >= 0).all() and (d > 0).any()), dt_like)


def _value_fit(signal: str, st: Stats) -> float:
    """How well the first rows fit a signal: 1 fits, 0 cannot be this signal. Wide ranges on purpose: only clear contradictions count."""
    if signal == "time":
        if st.datetime_like:
            return 1.0
        return 1.0 if st.numeric > 0.9 and st.monotonic and st.step_median > 0 else 0.0
    if st.numeric < 0.8:
        return 0.0
    lo, hi, med, p95 = st.lo, st.hi, st.median, st.p95
    if signal in ("speed", "gps_speed"):
        return 1.0 if lo >= -1 and hi <= 400 and p95 <= 260 and st.step_median <= 15 else 0.0
    if signal == "rpm":
        return 1.0 if lo >= 0 and 700 <= hi <= 9500 and (med >= 400 or st.zero_share > 0.05) else 0.0
    if signal == "latitude":
        return 1.0 if -90 <= lo and hi <= 90 else 0.0
    if signal == "longitude":
        return 1.0 if -180 <= lo and hi <= 180 else 0.0
    if signal in ("intake_air_temp", "ambient_temp", "temperature"):
        return 1.0 if -80 <= lo and hi <= 400 else 0.0           # wide: Celsius, Fahrenheit and Kelvin all pass; the unit is confirmed by the person
    if signal in ("map", "baro"):
        return 1.0 if lo >= 0 and hi <= 3500 else 0.0
    if signal == "maf":
        return 1.0 if lo >= 0 and hi <= 3000 else 0.0
    return 1.0


def _value_only(stats: dict[str, Stats | None]) -> dict[str, tuple[str, float, str]]:
    """Signals recognised from values alone (a log whose names say nothing): time, vehicle speed and engine speed. Returns signal -> (column, confidence, reason)."""
    out: dict[str, tuple[str, float, str]] = {}
    for col, st in stats.items():
        if st is None:
            continue
        if st.datetime_like and "time" not in out:
            out["time"] = (col, VALUE_ONLY_MAX, "the values are dates and times in order")
    best: dict[str, tuple[str, float]] = {}
    for col, st in stats.items():
        if st is None or st.numeric < 0.9:
            continue
        if _value_fit("rpm", st) and st.hi >= 1200 and (st.median >= 500 or st.zero_share > 0.2) and st.step_median >= 0:
            best.setdefault("rpm", (col, st.hi))
            if st.hi > best["rpm"][1]:
                best["rpm"] = (col, st.hi)
    pick: tuple[tuple[int, float], str, float, str] | None = None
    for col, st in stats.items():
        if st is None or st.numeric < 0.9 or col == best.get("rpm", ("",))[0]:
            continue
        if _value_fit("speed", st) and 5 <= st.hi < 260 and st.step_median <= 8 and st.hi - st.lo >= 5:
            stops = st.zero_share > 0.02 or st.lo <= 2
            score = (int(stops), st.hi)                                                  # a column that reaches zero is far more likely a speed than a smooth temperature
            if pick is None or score > pick[0]:
                pick = (score, col, VALUE_ONLY_MAX if stops else 0.55,
                        "the values rise and fall like a vehicle's speed (0 to about 250)" + ("" if stops else "; the first rows never stop, so this is less certain"))
    if pick:
        out["speed"] = (pick[1], pick[2], pick[3])
    if "rpm" in best:
        out["rpm"] = (best["rpm"][0], VALUE_ONLY_MAX, "the values look like engine speed (idle near 700 to 1000 rpm, up to several thousand)")
    return out


VALUE_ONLY_MAX = 0.7
ASK_BELOW = 0.8
PRESETS = {
    "Torque (Android app)": ["Device Time", "GPS Time", "Engine RPM(rpm)"],
    "carOBD dataset": ["ENGINE_RPM", "VEHICLE_SPEED", "ENGINE_RUN_TIME"],
}


def detect_app(columns: list[str]) -> str | None:
    have = set(columns)
    for app, sig in PRESETS.items():
        if all(s in have for s in sig):
            return app
    return None


# -- the suggester -----------------------------------------------------------------------------------------------------------------------------
def catalog(needed: list[str] | None = None) -> dict:
    """What the mapping screen offers: every signal with its plain name, whether it is required to read the file, whether the served models need it
    (`model_needs`: the list comes from the serving profile, `config.INPUT_SIGNALS` when not given) and the units that can be chosen (one source of truth for the UI)."""
    needed_keys = {CANON_TO_KEY[c] for c in (C.INPUT_SIGNALS if needed is None else needed) if c in CANON_TO_KEY}
    return {s: {"label": PLAIN[s], "required": s in REQUIRED_KEYS, "model_needs": s in needed_keys or s in REQUIRED_KEYS, "units": list(UNITS[s])} for s in SIGNALS}


def suggest(columns: list[str], sample_rows: list[list[str]] | None = None, needed: list[str] | None = None) -> dict:
    """Propose a mapping. `sample_rows` are the first rows of the file (at most 50); without them only names are read."""
    columns = [str(c).strip() for c in columns][:400]
    rows = [list(map(str, r)) for r in (sample_rows or [])[:50]]
    cols_vals = {c: [r[i] for r in rows if i < len(r)] for i, c in enumerate(columns)}
    stats = {c: column_stats(v) for c, v in cols_vals.items()}
    cands: list[tuple[float, str, str, str]] = []                                   # (confidence, signal, column, reason)
    for c in columns:
        st = stats.get(c)
        for sig, conf, why in _name_candidates(c):
            reason = why
            base, unit = split_header(c)
            if unit is not None and unit not in UNITS[sig]:
                conf -= 0.4
                reason += f"; but the unit '{unit}' does not fit it"
            if st is not None and not _value_fit(sig, st):
                conf = min(conf, 0.45)
                reason += "; but the first values do not look like " + PLAIN[sig] + ("; they look like " + _looks_like(st) if _looks_like(st) else "")
            cands.append((conf, sig, c, reason))
    named = {c for _, _, c, _ in cands}
    unnamed = {c: s for c, s in stats.items() if c not in named}
    for sig, (c, conf, why) in _value_only(unnamed).items():
        cands.append((conf, sig, c, why))
    # greedy unique assignment: the most certain pair first, a column and a signal used once
    chosen: dict[str, tuple[float, str, str]] = {}
    used: set[str] = set()
    for conf, sig, c, why in sorted(cands, key=lambda t: (-t[0], t[2])):
        if sig in chosen or c in used:
            continue
        chosen[sig] = (conf, c, why)
        used.add(c)
    suggestions = []
    for sig, (conf, c, why) in sorted(chosen.items(), key=lambda kv: list(SIGNALS).index(kv[0])):
        suggestions.append({"signal": sig, "column": c, "confidence": round(max(0.0, min(1.0, conf)), 2), "reason": why, "unit_guess": _unit_guess(sig, c, stats.get(c))})
    return {"suggestions": suggestions, "unmapped_columns": [c for c in columns if c not in used][:200],
            "missing_signals": [s for s in SIGNALS if s not in chosen and (s in REQUIRED_KEYS or s != "fuel_rate")], "detected_app": detect_app(columns),
            "catalog": catalog(needed)}


def _looks_like(st: Stats) -> str:
    if st.numeric < 0.8:
        return ""
    if 700 <= st.hi <= 9500 and (st.median >= 400 or st.zero_share > 0.05):
        return "engine speed (rpm)"
    if st.hi <= 260 and st.lo >= -1:
        return "a speed or a percentage"
    return ""


def _unit_guess(sig: str, header: str, st: Stats | None) -> str | None:
    base, unit = split_header(header)
    if unit and unit in UNITS[sig]:
        return unit
    if sig == "time":
        return "datetime" if (st and st.datetime_like) else ("s" if st else None)
    if len(UNITS[sig]) == 1:
        return default_unit(sig)
    if re.search(r"\bmph\b|miles", base, re.I) and "mph" in UNITS[sig]:
        return "mph"
    return None                                                                      # a unit nobody wrote down is asked for, never guessed


# -- validating and applying a confirmed mapping -----------------------------------------------------------------------------------------------
MAX_NAME = 120


def validate(mapping: dict) -> dict:
    """The mapping as it will be stored: {signal: {"column": str, "unit": str}}. Raises ValueError with a message for the person on anything else.
    Only column names and units are accepted, so no data value can be stored here."""
    if not isinstance(mapping, dict) or not mapping:
        raise ValueError("Choose at least one column to map.")
    if len(mapping) > len(SIGNALS):
        raise ValueError("Too many signals in the mapping.")
    clean, seen = {}, {}
    for sig, ent in mapping.items():
        if sig not in SIGNALS:
            raise ValueError(f"'{str(sig)[:30]}' is not a signal this tool knows.")
        if not isinstance(ent, dict) or set(ent) != {"column", "unit"}:
            raise ValueError(f"The entry for {PLAIN[sig]} must hold exactly a column name and a unit.")
        col, unit = ent["column"], ent["unit"]
        if not isinstance(col, str) or not (1 <= len(col.strip()) <= MAX_NAME) or any(unicodedata.category(ch).startswith("C") for ch in col):
            raise ValueError(f"The column name for {PLAIN[sig]} must be 1 to {MAX_NAME} printable characters.")
        if unit not in UNITS[sig]:
            raise ValueError(f"'{str(unit)[:20]}' is not a unit this tool can read for {PLAIN[sig]}. Choose one of: " + ", ".join(UNITS[sig]) + ".")
        col = col.strip()
        if col in seen:
            raise ValueError(f"The column '{col[:40]}' is used for both {PLAIN[seen[col]]} and {PLAIN[sig]}. Each column can be one signal only.")
        seen[col] = sig
        clean[sig] = {"column": col, "unit": unit}
    return clean


@dataclass
class Applied:
    df: pd.DataFrame
    original: dict          # canonical column -> header found in the file
    factors: dict           # canonical column -> (scale, offset, description) or None when the person said the unit already is the models' unit
    log: list
    time_inferred: bool


def apply(df: pd.DataFrame, mapping: dict, decimal_comma: bool, fuel_density: float | None, safe) -> Applied:
    """Rename the mapped columns to the models' names and prepare their unit conversions. `safe` cleans a header for display."""
    from .ingest import IngestError, _numeric                                       # late import: ingest imports this module's constants only through here
    mapping = validate(mapping)
    lookup = {c.strip().lower(): c for c in df.columns}
    original, factors, log, rename, time_inferred = {}, {}, [], {}, False
    for sig, ent in mapping.items():
        col = ent["column"]
        found = col if col in df.columns else lookup.get(col.lower())
        if found is None:
            raise IngestError("missing_columns", f"Your saved column choice expects a column called '{safe(col, 40)}' for {PLAIN[sig]}, but this file has none. "
                                                 "Choose the columns again for this file.", {"missing": [SIGNALS[sig]], "mapped_column": safe(col)})
        canon = SIGNALS[sig]
        original[canon] = found
        rename[found] = canon
        try:
            f = unit_factor(sig, ent["unit"], fuel_density)
        except ValueError as exc:
            raise IngestError("invalid_request", str(exc), {"signal": sig}) from None
        if sig != "time":
            factors[canon] = f
    clash = set(rename.values())
    out = df.drop(columns=[c for c in df.columns if c in clash and c not in rename])                   # a stray column that already has a mapped signal's name would clash
    dropped = len(df.columns) - len(out.columns)
    if dropped:
        log.append({"what": f"{dropped} column(s) already named like a signal you mapped were ignored", "rows": 0, "how": "your choice of columns was used"})
    out = out.rename(columns=rename)
    shown = ", ".join(f"'{safe(h, 30)}' as '{PLAIN[CANON_TO_KEY[c]]}'" for c, h in list(original.items())[:6])
    log.append({"what": "used your column choice: " + shown + (" and more" if len(original) > 6 else ""), "rows": 0, "how": "renamed; units as you chose"})
    if "time" in mapping and mapping["time"]["unit"] != "datetime":
        scale = UNITS["time"][mapping["time"]["unit"]][0]
        secs = _numeric(out[TIME].astype(str), decimal_comma)
        if secs.notna().mean() < 0.9:
            raise IngestError("missing_columns", f"The '{safe(original[TIME], 30)}' column was chosen as elapsed time in {mapping['time']['unit']}, but it does not hold numbers.",
                              {"missing": [TIME]})
        out = out.copy()
        out[TIME] = pd.Timestamp("2000-01-01") + pd.to_timedelta(secs * scale, unit="s")
        log.append({"what": f"the time column is elapsed {mapping['time']['unit']}", "rows": len(out), "how": "used as the time of each reading"})
        time_inferred = True
    return Applied(out, original, factors, log, time_inferred)
