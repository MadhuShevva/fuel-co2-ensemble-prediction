"""M10 evaluation: column mapping on real column names and real trips.

Usage: PYTHONPATH=src:backend:evals python evals/run_m10.py --data-dir Dataset/Data
Gates (docs/stage2/m10-column-mapping.md), fixed before the first run:
  * names: on the held-out half of the labelled set (other apps than the half used for tuning; evals/data/m10_labelled_names.json): top-1 correct for at least
    90 % of names; precision of suggestions above 0.8 confidence at least 97 %; recall of the "definite positives" (names that do mean a signal) at least 75 %.
    The test half was run ONCE (evals/results/m10_first_test_run.json keeps that first result with the commit; later runs show whether the code has changed since).
  * value fallback: every column of a real trip renamed c1, c2, ... in a shuffled order, only the first 50 rows shown to the suggester (as the browser sends them):
    speed and engine speed both recovered (right column, never above 0.7 confidence) in at least 80 % of the 34 files.
  * unit conversions: every unit of every signal against an independent reference value (definitions of the unit), and a real trip written in every unit and read back
    through `ingest.read_upload` with a saved mapping: the result is within 0.1 % of the original.
  * swapped columns: speed and engine speed swapped on purpose in real trips (names kept, values exchanged): refused by `ingest.read_upload` as "look swapped" in
    at least 80 % of the 34 files. Other swapped pairs are measured and reported, not gated (similar ranges cannot be told apart by range).
  * preset (Torque Android app): three real trips rewritten with the real Torque Pro header names collected in the labelled set (imperial units, Device Time format,
    "-" placeholders): zero manual steps = every column that has a Torque name is suggested correctly at 0.8 or more with its unit, and the analysis result (CO2 total) is
    within 2 % of the original file. Torque has no entry for acceleration, Phi, road slope or engine temperature; those four stay under the models' own names (reported).
    The gate asks for the three most common free apps: only one is tested, so the gate is reported as NOT MET (1 of 3).
  * usability (five people, under 2 minutes): manual; a sheet is written and the report says it is open.
"""
from __future__ import annotations

import argparse
import io
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "backend"), str(ROOT / "evals")]

import m10_names                                                          # noqa: E402
from fuelco2 import diagnose, ingest                                      # noqa: E402
from fuelco2 import mapping as M                                          # noqa: E402
from fuelco2.serving import ServingModels                                 # noqa: E402

RESULTS = ROOT / "evals" / "results"
FIRST_TEST = RESULTS / "m10_first_test_run.json"
GATES = {"value_fallback": 0.80, "unit_roundtrip": 0.001, "swapped_flagged": 0.80, "preset_total": 0.02, "names": m10_names.GATES}
META = ("vehicle_class", "vehicle_id", "experiment_id")
PEEK = 50

# --- independent reference: what one unit is, from its definition (not from the table under test) ---------------------------------------------
# (signal, unit) -> value in the models' unit for 1.0 of that unit (temperatures: for the value 100 of that unit)
REFERENCE = {
    ("speed", "mph"): 1.609344, ("speed", "m/s"): 3.6, ("speed", "knots"): 1.852, ("gps_speed", "mph"): 1.609344, ("gps_speed", "m/s"): 3.6, ("gps_speed", "knots"): 1.852,
    ("altitude", "ft"): 0.3048, ("acceleration", "g"): 9.80665, ("acceleration", "km/h/s"): 1 / 3.6,
    ("maf", "kg/h"): 1000 / 3600, ("maf", "lb/min"): 453.59237 / 60, ("maf", "g/min"): 1 / 60,
    ("map", "bar"): 100.0, ("map", "psi"): 6.894757293168, ("map", "hPa"): 0.1, ("map", "mbar"): 0.1, ("map", "Pa"): 0.001, ("map", "inHg"): 3.386389, ("map", "mmHg"): 0.133322387415,
    ("baro", "bar"): 100.0, ("baro", "psi"): 6.894757293168, ("baro", "hPa"): 0.1, ("baro", "mbar"): 0.1, ("baro", "Pa"): 0.001, ("baro", "inHg"): 3.386389, ("baro", "mmHg"): 0.133322387415,
    ("time", "ms"): 0.001,
}
TEMP_REFERENCE = {"F": lambda v: (v - 32) * 5 / 9, "K": lambda v: v - 273.15}     # to degrees Celsius
FUEL_REFERENCE_G_PER_S = {"L/h": 1000 / 3600, "L/min": 1000 / 60, "gal/h": 3785.411784 / 3600, "gal/min": 3785.411784 / 60, "mL/s": 1.0}
DENSITY = 0.745


def commit() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return "unknown"


def trip_files(data_dir: str) -> list[tuple[Path, str]]:
    return [(f, f.parent.name) for f in sorted(Path(data_dir).rglob("*.csv"))]


def read_trip(f: Path, rows: int | None = None) -> pd.DataFrame:
    df = pd.read_csv(f, nrows=rows)
    return df.drop(columns=[c for c in META if c in df.columns])


# -- 1. names -------------------------------------------------------------------------------------------------------------------------------------
def explain_misses(errors: list[dict]) -> dict:
    """Why each missed definite positive was missed. A header row can hold two columns for one signal (Longitude and GPS Longitude(°)); the suggester assigns a signal
    to one column only, so the second is counted missed by this protocol although a person would simply leave it. Reported next to the gate, not used to change it."""
    doc = m10_names.load()
    out = {"second_column_for_a_signal_already_assigned": [], "not_recognised": [], "wrong_signal_for_a_non_signal": []}
    for e in errors:
        if "none" in e["label"]:
            out["wrong_signal_for_a_non_signal"].append(e["name"])
            continue
        items = [i["name"] for i in doc["items"] if i["source"] == e["source"]]
        got = {x["column"]: x["signal"] for x in M.suggest(items)["suggestions"]}
        twin = [c for c, sig in got.items() if sig in e["label"] and c != e["name"]]
        (out["second_column_for_a_signal_already_assigned"] if twin else out["not_recognised"]).append(e["name"] + (f"  (the signal went to: {twin[0]})" if twin else ""))
    return out


def run_names() -> dict:
    dev = m10_names.score("dev")
    test = m10_names.score("test")
    cur = {k: test[k] for k in ("names", "top1", "confident_predictions", "precision_confident", "definite_positives", "recall_definite")}
    if not FIRST_TEST.exists():
        FIRST_TEST.write_text(json.dumps({"commit": commit(), "result": cur, "errors": test["errors"]}, indent=1), encoding="utf-8")
    first = json.loads(FIRST_TEST.read_text())
    g = GATES["names"]
    gate = cur["top1"] >= g["top1_test"] and cur["precision_confident"] >= g["precision_confident_test"] and cur["recall_definite"] >= g["recall_definite_test"]
    first_gate = (first["result"]["top1"] >= g["top1_test"] and first["result"]["precision_confident"] >= g["precision_confident_test"]
                  and first["result"]["recall_definite"] >= g["recall_definite_test"])
    return {"gate": g, "dev": {k: dev[k] for k in cur}, "test": cur, "test_errors": test["errors"], "test_miss_reasons": explain_misses(test["errors"]), "first_test_run": first, "first_test_gate_pass": first_gate,
            "code_changed_since_first_test_run": first["result"] != cur, "gate_pass": gate}


# -- 2. value fallback ----------------------------------------------------------------------------------------------------------------------------
SPREAD_ROWS = 800                                  # about what the browser reads of the head of a file (256 kB of an 24-column log)


def run_value_fallback(files, spread: bool = False) -> dict:
    """spread=False is the gated protocol (the first 50 rows). spread=True is a post-hoc variant chosen after the first run failed: 50 rows spaced evenly over the
    first 800 rows. It is measured, not gated, and says so in the report."""
    rng = np.random.RandomState(20261226)
    rows = []
    for f, cls in files:
        df = read_trip(f, SPREAD_ROWS if spread else PEEK)
        if spread and len(df) > PEEK:
            df = df.iloc[np.linspace(0, len(df) - 1, PEEK).round().astype(int)].reset_index(drop=True)
        cols = list(df.columns)
        order = rng.permutation(len(cols))
        scr = {cols[j]: f"c{i + 1}" for i, j in enumerate(order)}
        shown = df.rename(columns=scr)[[scr[cols[j]] for j in order]]
        sug = {s["signal"]: s for s in M.suggest(list(shown.columns), shown.astype(str).values.tolist())["suggestions"]}
        sp, rp = sug.get("speed"), sug.get("rpm")
        sp_ok, rp_ok = bool(sp and sp["column"] == scr[ingest.SPEED]), bool(rp and rp["column"] == scr[ingest.RPM])
        sp_twin = bool(sp and sp["column"] in (scr[ingest.SPEED], scr["GPS Speed [km.h-1]"]))          # the GPS speed column holds nearly the same numbers
        rows.append({"file": f.stem, "class": cls, "speed_or_gps_twin": sp_twin, "speed_ok": sp_ok, "rpm_ok": rp_ok, "both": sp_ok and rp_ok,
                     "speed_conf": sp["confidence"] if sp else None, "rpm_conf": rp["confidence"] if rp else None,
                     "speed_got": None if not sp else ("(the right column)" if sp_ok else "another column"), "rpm_got": None if not rp else ("(the right column)" if rp_ok else "another column"),
                     "max_conf": max([s["confidence"] for s in sug.values()], default=0.0)})
    n = len(rows)
    by_class = {c: {"files": sum(r["class"] == c for r in rows), "both": sum(r["class"] == c and r["both"] for r in rows)} for c in sorted({r["class"] for r in rows})}
    return {"files": n, "speed_or_gps_twin": sum(r["speed_or_gps_twin"] for r in rows) / n, "speed": sum(r["speed_ok"] for r in rows) / n, "rpm": sum(r["rpm_ok"] for r in rows) / n, "both": sum(r["both"] for r in rows) / n,
            "never_above_0_7": all((r["speed_conf"] or 0) <= M.VALUE_ONLY_MAX + 1e-9 and (r["rpm_conf"] or 0) <= M.VALUE_ONLY_MAX + 1e-9 for r in rows),
            "by_class": by_class, "failed": [r for r in rows if not r["both"]], "gate": GATES["value_fallback"], "gate_pass": sum(r["both"] for r in rows) / n >= GATES["value_fallback"]}


# -- 3. unit conversions --------------------------------------------------------------------------------------------------------------------------
def to_unit(signal: str, unit: str, canonical: np.ndarray, density: float) -> np.ndarray:
    """The values a log in `unit` would hold for the canonical ones (inverse of the reference, written separately from the table under test)."""
    if signal in ("intake_air_temp", "ambient_temp", "temperature"):
        return {"C": canonical, "F": canonical * 9 / 5 + 32, "K": canonical + 273.15}[unit]
    if signal == "fuel_rate" and unit != "g/s":
        return canonical / (FUEL_REFERENCE_G_PER_S[unit] * density) if unit in FUEL_REFERENCE_G_PER_S else canonical
    k = REFERENCE.get((signal, unit))
    return canonical / k if k else canonical


def run_units(trip: pd.DataFrame) -> dict:
    # (a) against the definitions
    table_rows, worst_ref = [], 0.0
    for sig, units in M.UNITS.items():
        for u in units:
            if sig in ("intake_air_temp", "ambient_temp", "temperature"):
                if u == "C":
                    continue
                fac = M.unit_factor(sig, u)
                for v in (-20.0, 0.0, 100.0):
                    got = v * fac[0] + fac[1]
                    want = TEMP_REFERENCE[u](v)
                    err = abs(got - want) / max(abs(want), 1.0)
                    worst_ref = max(worst_ref, err)
                table_rows.append((sig, u))
                continue
            if sig == "fuel_rate" and u in FUEL_REFERENCE_G_PER_S:
                fac = M.unit_factor(sig, u, DENSITY)
                want = FUEL_REFERENCE_G_PER_S[u] * DENSITY
                err = abs(fac[0] - want) / want
                worst_ref = max(worst_ref, err)
                table_rows.append((sig, u))
                continue
            k = REFERENCE.get((sig, u))
            fac = M.unit_factor(sig, u)
            if k is None:
                if fac is not None and sig != "time":
                    raise AssertionError(f"no reference for {sig} {u}")
                continue
            err = abs(fac[0] - k) / k
            worst_ref = max(worst_ref, err)
            table_rows.append((sig, u))
    # (b) a real trip written in each unit and read back through ingest with a saved mapping
    base = ingest.read_upload(trip.to_csv(index=False).encode()).raw.reset_index(drop=True)
    worst_trip, cases = 0.0, []
    for sig, units in M.UNITS.items():
        canon_col = M.SIGNALS[sig]
        if sig in ("time", "latitude", "longitude", "phi", "slope", "rpm", "gps_speed_skip") or canon_col not in base.columns:
            continue
        for u in units:
            if u == M.default_unit(sig) or (sig == "fuel_rate" and u == "g/s"):
                continue
            col = base[canon_col].to_numpy(float)
            vals = to_unit(sig, u, col, DENSITY)
            df = pd.DataFrame({"DateTime": base[ingest.TIME_COLUMN].dt.strftime("%Y-%m-%d %H:%M:%S"), "Speed": base[ingest.SPEED], "Rpm": base[ingest.RPM]})
            mp = {"time": {"column": "DateTime", "unit": "datetime"}, "speed": {"column": "Speed", "unit": "km/h"}, "rpm": {"column": "Rpm", "unit": "rpm"}}
            if sig == "speed":
                df["Speed"] = vals
            else:
                df["x"] = vals
                mp[sig] = {"column": "x", "unit": u}
            mp["speed"]["unit"] = u if sig == "speed" else "km/h"
            out = ingest.read_upload(df.to_csv(index=False).encode(), mapping=M.validate(mp), fuel_density=DENSITY).raw.reset_index(drop=True)
            if canon_col not in out.columns:
                cases.append({"signal": sig, "unit": u, "error": "column missing after read"})
                continue
            merged = base[[ingest.TIME_COLUMN, canon_col]].merge(out[[ingest.TIME_COLUMN, canon_col]], on=ingest.TIME_COLUMN, suffixes=("_o", "_r"))
            a, b = merged[canon_col + "_o"].to_numpy(float), merged[canon_col + "_r"].to_numpy(float)
            keep = np.isfinite(a) & np.isfinite(b)
            scale = np.maximum(np.abs(a[keep]), 1.0 if sig != "altitude" else 10.0)
            err = float(np.max(np.abs(a[keep] - b[keep]) / scale)) if keep.any() else float("nan")
            worst_trip = max(worst_trip, err) if np.isfinite(err) else worst_trip
            cases.append({"signal": sig, "unit": u, "rows_compared": int(keep.sum()), "max_rel_error": err})
    gate = GATES["unit_roundtrip"]
    bad = [c for c in cases if "error" in c or not (c["max_rel_error"] <= gate)]
    return {"pairs_against_reference": len(table_rows), "worst_reference_error": worst_ref, "trip_cases": len(cases), "worst_trip_error": worst_trip, "failed": bad,
            "gate": gate, "gate_pass": worst_ref <= gate and worst_trip <= gate and not bad and len(cases) >= 30}


# -- 4. swapped columns ---------------------------------------------------------------------------------------------------------------------------
def swap(df: pd.DataFrame, a: str, b: str) -> pd.DataFrame:
    out = df.copy()
    out[a], out[b] = df[b].to_numpy(), df[a].to_numpy()
    return out


def flagged(df: pd.DataFrame) -> str:
    """'swapped' when the front door says the columns look swapped, 'refused' for another refusal, 'accepted' when the file goes through."""
    try:
        ingest.read_upload(df.to_csv(index=False).encode())
        return "accepted"
    except ingest.IngestError as e:
        return "swapped" if (e.details or {}).get("swapped") else "refused"


def run_swapped(files) -> dict:
    rows = []
    for f, cls in files:
        df = read_trip(f)
        rows.append({"file": f.stem, "class": cls, "speed_rpm": flagged(swap(df, ingest.SPEED, ingest.RPM)),
                     "maf_map": flagged(swap(df, "Mass Air Flow Rate [g.s-1]", "Intake Manifold Absolute Pressure [kpa]")),
                     "intake_ambient_temp": flagged(swap(df, "Intake Air Temperature [c]", "Ambient Air Temperature [c]")),
                     "control_clean": flagged(df)})
    n = len(rows)
    rate = lambda k, v="swapped": sum(r[k] == v for r in rows) / n                # noqa: E731
    wrongly_refused = [r["file"] for r in rows if r["control_clean"] == "swapped"]
    return {"files": n, "speed_rpm_flagged": rate("speed_rpm"), "speed_rpm_other_refusal": rate("speed_rpm", "refused"), "speed_rpm_accepted": rate("speed_rpm", "accepted"),
            "maf_map_flagged": rate("maf_map"), "maf_map_accepted": rate("maf_map", "accepted"),
            "intake_ambient_flagged": rate("intake_ambient_temp"), "intake_ambient_accepted": rate("intake_ambient_temp", "accepted"),
            "clean_files_wrongly_flagged": wrongly_refused, "missed": [r["file"] for r in rows if r["speed_rpm"] != "swapped"],
            "gate": GATES["swapped_flagged"], "gate_pass": rate("speed_rpm") >= GATES["swapped_flagged"] and not wrongly_refused}


# -- 5. Torque preset -----------------------------------------------------------------------------------------------------------------------------
# real Torque Pro header names from the labelled set (evals/data/m10_labelled_names.json, source torque_pro) -> (model column, unit label in the header, converter from model unit)
TORQUE = [
    ("Device Time", ingest.TIME_COLUMN, "time", None),
    ("Longitude", "Longitude [deg]", "longitude", None), ("Latitude", "Latitude [deg]", "latitude", None),
    ("GPS Altitude(ft)", "Altitude [m]", "altitude", lambda v: v / 0.3048),
    ("GPS Speed (Meters/second)", "GPS Speed [km.h-1]", "gps_speed", lambda v: v / 3.6),
    ("Speed (OBD)(mph)", ingest.SPEED, "speed", lambda v: v / 1.609344),
    ("Engine RPM(rpm)", ingest.RPM, "rpm", None),
    ("Intake Air Temperature(°F)", "Intake Air Temperature [c]", "intake_air_temp", lambda v: v * 9 / 5 + 32),
    ("Mass Air Flow Rate(g/s)", "Mass Air Flow Rate [g.s-1]", "maf", None),
    ("Intake Manifold Pressure(psi)", "Intake Manifold Absolute Pressure [kpa]", "map", lambda v: v / 6.894757293168),
    ("Barometric pressure (from vehicle)(psi)", "Barometric Pressure [kpa]", "baro", lambda v: v / 6.894757293168),
    ("Ambient air temp(°F)", "Ambient Air Temperature [c]", "ambient_temp", lambda v: v * 9 / 5 + 32),
]
NO_TORQUE_ENTRY = ["Acceleration [m.s-2]", "Phi", "Slope [%]", "Temperature [c]"]           # stay under the models' own names


def torque_file(df: pd.DataFrame) -> pd.DataFrame:
    t = pd.to_datetime(df[ingest.TIME_COLUMN])
    out = pd.DataFrame({"GPS Time": t.dt.strftime("%a %b %d %H:%M:%S GMT+00:00 %Y")})            # every Torque log starts with this column
    for name, col, key, conv in TORQUE:
        if key == "time":
            out[name] = t.dt.strftime("%d-%b-%Y %H:%M:%S.%f").str[:-3]
        else:
            v = df[col].astype(float)
            out[name] = (conv(v) if conv else v).round(4)
    for c in ("Longitude", "Latitude", "GPS Altitude(ft)", "GPS Speed (Meters/second)"):
        out[c] = out[c].astype(object)
        out.loc[:2, c] = "-"                                                               # the app writes a dash until the first GPS fix
    for c in NO_TORQUE_ENTRY:
        out[c] = df[c]
    out["Trip Distance(miles)"] = "-"
    return out


def run_torque(bases, sm) -> dict:
    rows = []
    for b in bases:
        df = b["frame"].copy()
        tf = torque_file(df)
        raw_bytes = tf.to_csv(index=False).encode("utf-8")
        peek = pd.read_csv(io.BytesIO(raw_bytes), dtype=str, keep_default_na=False)
        res = M.suggest(list(peek.columns), peek.head(PEEK).values.tolist())
        got = {s["signal"]: s for s in res["suggestions"]}
        want = {key: name for name, _, key, _ in TORQUE}
        unit_want = {"time": "datetime", "longitude": "deg", "latitude": "deg", "altitude": "ft", "gps_speed": "m/s", "speed": "mph", "rpm": "rpm", "intake_air_temp": "F",
                     "maf": "g/s", "map": "psi", "baro": "psi", "ambient_temp": "F"}
        correct = {k: bool(k in got and got[k]["column"] == n and got[k]["confidence"] >= 0.8 and got[k]["unit_guess"] == unit_want[k]) for k, n in want.items()}
        # the four with no Torque entry sit under the models' own names: they pass through unmapped
        mp = M.validate({k: {"column": s["column"], "unit": s["unit_guess"]} for k, s in got.items() if k in want and correct[k]})
        clean = ingest.read_upload(df.to_csv(index=False).encode()).raw
        cvt = ingest.read_upload(raw_bytes, mapping=mp, fuel_density=0.745)
        a = diagnose.analyze(sm.predictor("co2", "estimate"), clean, b["class"], "uploaded_vehicle", with_lime=False).facts["trip_facts"]["totals"]["estimated_g"]
        c = diagnose.analyze(sm.predictor("co2", "estimate"), cvt.raw, b["class"], "uploaded_vehicle", with_lime=False).facts["trip_facts"]["totals"]["estimated_g"]
        rows.append({"base": b["name"], "all_columns_zero_step": all(correct.values()), "app_recognised": res["detected_app"] == "Torque (Android app)", "wrong_or_unsure": [k for k, v in correct.items() if not v],
                     "detected_app": res["detected_app"], "original_g": round(float(a), 1), "torque_file_g": round(float(c), 1), "rel_error": abs(c - a) / a,
                     "min_confidence": round(min(got[k]["confidence"] for k in want if k in got), 3)})
    worst = max(r["rel_error"] for r in rows)
    ok = all(r["all_columns_zero_step"] and r["app_recognised"] for r in rows) and worst <= GATES["preset_total"]
    return {"app": "Torque (Android)", "files": rows, "worst_total_error": worst, "no_torque_entry": NO_TORQUE_ENTRY, "app_tested": 1, "apps_asked": 3,
            "gate_for_one_app": ok, "gate_pass": False,
            "note": "Gate asks for the three most common free apps; only Torque has real header names collected, so the gate is NOT MET (1 of 3). "
                    "A real Torque export has no entry for acceleration, Phi, road slope or engine temperature, which the served model reads, so such a file is still refused at analysis today."}


def usability_sheet(path: Path) -> None:
    path.write_text("\n".join([
        "# M10 usability check (manual, open)", "",
        "Five people who have not seen the screen. Give each the file `frontend/test-results/torque.csv` (made by `scripts/make_e2e_log.py`) and a vehicle, and say only: "
        "\"Upload this log and get the report.\" Start the clock when they choose the file; stop it when the report opens. Do not help; note where they stop or hesitate.", "",
        "Gate: every person finishes, median under 2 minutes.", "",
        "| # | Person (age group, how often they use a car app) | Seconds to the report | Finished unaided? | Where they hesitated |", "|---|---|---|---|---|",
        *[f"| {i} |  |  |  |  |" for i in range(1, 6)], "", "Median: ____ (open until filled in)", ""]), encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--serving", default="Models/serving")
    ap.add_argument("--out", default="evals/results/m10.json")
    a = ap.parse_args(argv)
    sm = ServingModels(a.serving)
    files = trip_files(a.data_dir)
    assert len(files) == 34, f"expected the 34 files of the public dataset, found {len(files)}"
    import run_m8
    bases = run_m8.pick_bases(a.data_dir, sm)
    assert len(bases) == 3
    res = {"commit": commit(), "names": run_names(), "value_fallback": run_value_fallback(files), "value_fallback_spread_post_hoc": run_value_fallback(files, spread=True), "units": run_units(bases[0]["frame"]), "swapped": run_swapped(files),
           "torque": run_torque(bases, sm), "bases": [{"name": b["name"], "class": b["class"], "rows": len(b["frame"])} for b in bases]}
    usability_sheet(RESULTS / "m10_usability_sheet.md")
    res["usability"] = {"status": "open: five people, median under 2 minutes", "sheet": "evals/results/m10_usability_sheet.md"}
    res["gates"] = {"names": res["names"]["gate_pass"], "value_fallback": res["value_fallback"]["gate_pass"], "unit_conversions": res["units"]["gate_pass"],
                    "swapped_columns": res["swapped"]["gate_pass"], "presets": res["torque"]["gate_pass"]}
    Path(a.out).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    brief = {"gates": res["gates"], "names_test": res["names"]["test"], "names_dev": res["names"]["dev"], "value": {k: res["value_fallback"][k] for k in ("speed", "speed_or_gps_twin", "rpm", "both", "never_above_0_7")},
             "value_spread_post_hoc": {k: res["value_fallback_spread_post_hoc"][k] for k in ("speed", "speed_or_gps_twin", "rpm", "both", "never_above_0_7")},
             "units": {k: res["units"][k] for k in ("pairs_against_reference", "worst_reference_error", "trip_cases", "worst_trip_error")},
             "swapped": {k: res["swapped"][k] for k in ("speed_rpm_flagged", "maf_map_flagged", "intake_ambient_flagged", "clean_files_wrongly_flagged")},
             "torque": [(r["base"][:30], r["all_columns_zero_step"], r["wrong_or_unsure"], round(r["rel_error"], 4)) for r in res["torque"]["files"]]}
    print(json.dumps(brief, indent=1, default=str))
    sys.exit(0 if all(res["gates"].values()) else 1)


if __name__ == "__main__":
    main()
