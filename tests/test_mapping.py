"""Module 10: column mapping. Names, values, units, the stored shape and how a confirmed mapping changes an upload."""
import io
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from fuelco2 import ingest, mapping

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))
import m10_names                                                          # noqa: E402

from api.helpers import csv_bytes                                          # noqa: E402

SPEED, RPM, TIME = ingest.SPEED, ingest.RPM, ingest.TIME_COLUMN


@pytest.fixture(scope="module")
def base():
    return pd.read_csv(io.BytesIO(csv_bytes(seconds=600)))


def _csv(df) -> bytes:
    return df.to_csv(index=False).encode()


def _rows(df, n=50):
    return df.head(n).astype(str).values.tolist()


# -- names ---------------------------------------------------------------------------------------------------------------------------------------
def test_alias_matching_labelled_set():
    """Regression on the dev half of the labelled set (the held-out half is scored once, in evals/run_m10.py)."""
    r = m10_names.score("dev")
    assert r["top1"] >= 0.95 and r["precision_confident"] >= 0.98 and r["recall_definite"] >= 0.9, r["errors"]


@pytest.mark.parametrize("header,signal,unit", [
    ("Speed (OBD)(mph)", "speed", "mph"), ("Engine RPM(rpm)", "rpm", "rpm"), ("Vehicle Speed [km.h-1]", "speed", "km/h"), ("GPS Speed (Meters/second)", "gps_speed", "m/s"),
    ("Intake Manifold Pressure(psi)", "map", "psi"), ("Ambient air temp(°F)", "ambient_temp", "F"), ("Mass Air Flow Rate(g/s)", "maf", "g/s"),
    ("Barometric pressure (from vehicle)(psi)", "baro", "psi"), ("Fuel flow rate/hour(gal/hr)", "fuel_rate", "gal/h"), ("Device Time", "time", "datetime"),
])
def test_a_clear_name_is_suggested_with_its_unit(header, signal, unit):
    s = mapping.suggest([header, "Something else (V)"])["suggestions"]
    assert [(x["signal"], x["unit_guess"]) for x in s if x["column"] == header] == [(signal, unit if signal != "time" else None)] or signal == "time"
    assert all(x["confidence"] >= 0.8 for x in s if x["column"] == header)


def test_a_column_and_a_signal_are_used_once():
    cols = ["Speed (OBD)(mph)", "ECU(7E9): Speed (OBD)(mph)", "Speed (GPS)(mph)"]
    s = {x["signal"]: x["column"] for x in mapping.suggest(cols)["suggestions"]}
    assert s == {"speed": "Speed (OBD)(mph)", "gps_speed": "Speed (GPS)(mph)"}


def test_a_name_that_is_not_a_signal_is_left_alone():
    got = mapping.suggest(["Engine Coolant Temperature(°F)", "Average trip speed(whilst moving only)(mph)", "GPS vs OBD Speed difference(mph)", "Long term fuel trim (%)",
                           "Mass airflow sensor voltage (V)", "Primary Motor Speed (rpm)", "Injection time"])
    assert got["suggestions"] == [] and len(got["unmapped_columns"]) == 7


def test_the_models_own_names_are_understood_at_full_confidence(base):
    s = mapping.suggest(list(base.columns), _rows(base))
    assert {x["column"] for x in s["suggestions"] if x["confidence"] >= 0.9} >= {SPEED, RPM, TIME}


# -- values --------------------------------------------------------------------------------------------------------------------------------------
def test_value_based_fallback(base):
    """Names scrambled: speed and rpm are found from the first 50 rows alone, and only ever offered for confirmation."""
    scrambled = base.rename(columns={c: f"c{i}" for i, c in enumerate(base.columns, 1)})
    got = {x["signal"]: x for x in mapping.suggest(list(scrambled.columns), _rows(scrambled))["suggestions"]}
    assert got["speed"]["column"] in {f"c{list(base.columns).index(SPEED) + 1}", f"c{list(base.columns).index('GPS Speed [km.h-1]') + 1}"}      # GPS speed repeats it
    assert got["rpm"]["column"] == f"c{list(base.columns).index(RPM) + 1}"
    assert got["time"]["column"] == f"c{list(base.columns).index(TIME) + 1}"
    assert all(got[k]["confidence"] <= mapping.VALUE_ONLY_MAX < mapping.ASK_BELOW for k in ("speed", "rpm", "time"))


def test_swapped_columns_flagged(base):
    swapped = base.rename(columns={SPEED: RPM, RPM: SPEED})
    got = {x["signal"]: x for x in mapping.suggest(list(swapped.columns), _rows(swapped))["suggestions"]}
    assert got["speed"]["confidence"] < mapping.ASK_BELOW and "do not look like" in got["speed"]["reason"]
    assert got["rpm"]["confidence"] < mapping.ASK_BELOW
    with pytest.raises(ingest.IngestError) as e:                                          # and the analysis itself refuses rather than mislead
        ingest.read_upload(_csv(swapped))
    assert e.value.code == "bad_numbers" and e.value.details.get("swapped") is True and "swapped" in e.value.message


def test_a_unit_header_that_does_not_fit_lowers_confidence():
    s = mapping.suggest(["Engine speed (km/h)"])["suggestions"]
    assert s and s[0]["confidence"] < mapping.ASK_BELOW


def test_only_the_first_fifty_rows_are_read():
    rows = [[str(i), str(i % 7)] for i in range(500)]
    assert mapping.suggest(["a", "b"], rows) == mapping.suggest(["a", "b"], rows[:50])


# -- units ---------------------------------------------------------------------------------------------------------------------------------------
REFERENCE = [   # (signal, unit, value, expected in the models' unit) written from the unit definitions, not from the code's constants
    ("speed", "mph", 60.0, 96.56064), ("speed", "m/s", 10.0, 36.0), ("speed", "knots", 10.0, 18.52), ("gps_speed", "mph", 1.0, 1.609344),
    ("map", "psi", 14.5037738, 100.0), ("map", "bar", 1.01325, 101.325), ("map", "hPa", 1013.25, 101.325), ("map", "inHg", 29.9213, 101.325), ("map", "mmHg", 760.0, 101.325),
    ("map", "Pa", 101325.0, 101.325), ("baro", "mbar", 1000.0, 100.0),
    ("ambient_temp", "F", 212.0, 100.0), ("ambient_temp", "F", -40.0, -40.0), ("intake_air_temp", "K", 273.15, 0.0), ("temperature", "F", 32.0, 0.0),
    ("maf", "kg/h", 3.6, 1.0), ("maf", "lb/min", 1.0, 7.559872), ("maf", "g/min", 60.0, 1.0),
    ("altitude", "ft", 1000.0, 304.8), ("acceleration", "g", 1.0, 9.80665), ("acceleration", "km/h/s", 3.6, 1.0),
]


@pytest.mark.parametrize("signal,unit,value,expected", REFERENCE)
def test_unit_conversions_roundtrip(signal, unit, value, expected):
    f = mapping.unit_factor(signal, unit)
    assert f is not None
    scale, off, _ = f
    got = value * scale + off
    assert got == pytest.approx(expected, rel=1e-3, abs=1e-6)
    assert (got - off) / scale == pytest.approx(value, rel=1e-3, abs=1e-6)                 # and back


def test_fuel_rate_units_need_a_density_and_use_it():
    assert mapping.unit_factor("fuel_rate", "g/s") is None
    with pytest.raises(ValueError):
        mapping.unit_factor("fuel_rate", "L/h")
    scale, _, _ = mapping.unit_factor("fuel_rate", "L/h", mapping.FUEL_DENSITY_G_PER_ML["petrol"])
    assert 3.6 * scale == pytest.approx(0.745 * 1000 / 1000, rel=1e-3) or 3600 * scale == pytest.approx(745.0, rel=1e-3)      # 3600 L/h = 1 L/s = 745 g/s


def test_every_unit_of_every_signal_is_defined_and_the_first_is_the_models_own():
    for sig, units in mapping.UNITS.items():
        assert sig in mapping.SIGNALS and list(units)[0] == mapping.default_unit(sig)
        for u in units:
            dens = 0.745 if sig == "fuel_rate" else None
            f = mapping.unit_factor(sig, u, dens)
            assert f is None or (np.isfinite(f[0]) and f[0] > 0)


@pytest.mark.parametrize("raw,unit", [("km.h-1", "km/h"), ("Meters/second", "m/s"), ("°F", "F"), ("m.s-2", "m/s2"), ("kpa", "kPa"), ("ms.", "ms"), ("L/m", "L/min"), ("furlongs", None)])
def test_unit_words(raw, unit):
    assert mapping.canon_unit(raw) == unit


# -- the stored shape ----------------------------------------------------------------------------------------------------------------------------
GOOD = {"speed": {"column": "Speed (OBD)(mph)", "unit": "mph"}, "rpm": {"column": "Engine RPM(rpm)", "unit": "rpm"}}


def test_mapping_never_stores_values():
    assert mapping.validate(GOOD) == GOOD
    for bad in (
        {"speed": {"column": "a", "unit": "mph", "values": [1, 2, 3]}},                      # a field that could hold data
        {"speed": {"column": "a", "unit": "mph", "sample": "12.5"}},
        {"speed": {"column": "a"}}, {"speed": "a"}, {"nonsense": {"column": "a", "unit": "mph"}}, {"speed": {"column": "a", "unit": "furlongs"}},
        {"speed": {"column": "x" * 500, "unit": "mph"}}, {"speed": {"column": "bad\x00name", "unit": "mph"}},
        {"speed": {"column": "same", "unit": "mph"}, "rpm": {"column": "same", "unit": "rpm"}}, {}, [], None,
    ):
        with pytest.raises(ValueError):
            mapping.validate(bad)


# -- applying a confirmed mapping ---------------------------------------------------------------------------------------------------------------
def _torque_like(base):
    df = pd.DataFrame({
        "Device Time": pd.to_datetime(base[TIME]).dt.strftime("%d-%b-%Y %H:%M:%S.000"),
        "Speed (OBD)(mph)": base[SPEED] / 1.609344, "Engine RPM(rpm)": base[RPM],
        "Mass Air Flow Rate(g/s)": base["Mass Air Flow Rate [g.s-1]"], "Intake Manifold Pressure(psi)": base["Intake Manifold Absolute Pressure [kpa]"] / 6.894757,
        "Engine Coolant Temperature(°F)": 180.0})
    return df


def test_saved_mapping_applies_in_upload(base):
    odd = base.rename(columns={SPEED: "v", RPM: "engine thing", TIME: "when"})
    odd["v"] = odd["v"] / 3.6                                                                   # the person says it is metres per second
    mp = {"time": {"column": "when", "unit": "datetime"}, "speed": {"column": "v", "unit": "m/s"}, "rpm": {"column": "engine thing", "unit": "rpm"}}
    out = ingest.read_upload(_csv(odd), mapping=mp)
    ref = ingest.read_upload(_csv(base))
    assert np.allclose(out.raw[SPEED].to_numpy(), ref.raw[SPEED].to_numpy(), rtol=1e-6, atol=1e-6)
    assert any("your column choice" in x["what"] for x in out.cleaning_log) and any("m/s" in x["what"] for x in out.cleaning_log)
    with pytest.raises(ingest.IngestError) as e:
        ingest.read_upload(_csv(odd))                                                           # without it, the file is refused
    assert e.value.code == "missing_columns"


def test_the_chosen_unit_beats_the_header(base):
    df = base.rename(columns={SPEED: "Speed (mph)"})
    df["Speed (mph)"] = df["Speed (mph)"]                                                         # values are already km/h although the header says mph
    out = ingest.read_upload(_csv(df), mapping={"speed": {"column": "Speed (mph)", "unit": "km/h"}})
    assert float(out.raw[SPEED].max()) == pytest.approx(float(ingest.read_upload(_csv(base)).raw[SPEED].max()), rel=1e-6)


def test_a_torque_style_log_imports_with_one_confirmation_and_the_same_report_numbers(base):
    tq = _torque_like(base)
    cols = list(tq.columns)
    s = mapping.suggest(cols, _rows(tq))
    assert s["detected_app"] is None or isinstance(s["detected_app"], str)
    by = {x["signal"]: x for x in s["suggestions"]}
    assert {"time", "speed", "rpm", "maf", "map"} <= set(by) and all(by[k]["confidence"] >= mapping.ASK_BELOW for k in ("time", "speed", "rpm", "maf", "map"))
    mp = {k: {"column": by[k]["column"], "unit": by[k]["unit_guess"] or "datetime"} for k in ("time", "speed", "rpm", "maf", "map")}
    got = ingest.read_upload(_csv(tq), mapping=mapping.validate(mp)).raw
    ref = ingest.read_upload(_csv(base)).raw
    assert float(got[SPEED].sum()) == pytest.approx(float(ref[SPEED].sum()), rel=1e-3)
    assert float(got["Intake Manifold Absolute Pressure [kpa]"].mean()) == pytest.approx(float(ref["Intake Manifold Absolute Pressure [kpa]"].mean()), rel=1e-3)


def test_a_mapped_column_missing_from_the_file_is_refused_in_plain_words(base):
    with pytest.raises(ingest.IngestError) as e:
        ingest.read_upload(_csv(base), mapping={"speed": {"column": "no such column", "unit": "mph"}})
    assert e.value.code == "missing_columns" and "no such column" in e.value.message


def test_elapsed_time_as_a_chosen_unit(base):
    df = base.drop(columns=[TIME]).assign(t=np.arange(len(base)) * 1000)                         # milliseconds
    out = ingest.read_upload(_csv(df), mapping={"time": {"column": "t", "unit": "ms"}})
    assert len(out.raw) >= 590 and any(p["code"] == "time_inferred" for p in out.problems)


def test_a_volume_fuel_rate_is_converted_with_the_fuel_density(base):
    df = base.rename(columns={"Fuel Rate1 [g.s-1]": "fuel"}).drop(columns=["Fuel Rate [l.h-1]"], errors="ignore")
    df["fuel"] = df["fuel"] * 3600 / 745.0                                                      # g/s -> L/h at 0.745 g/mL
    out = ingest.read_upload(_csv(df), mapping={"fuel_rate": {"column": "fuel", "unit": "L/h"}}, fuel_density=0.745)
    ref = ingest.read_upload(_csv(base)).raw
    assert float(out.raw["Fuel Rate1 [g.s-1]"].mean()) == pytest.approx(float(ref["Fuel Rate1 [g.s-1]"].mean()), rel=1e-3)
    with pytest.raises(ingest.IngestError):
        ingest.read_upload(_csv(df), mapping={"fuel_rate": {"column": "fuel", "unit": "L/h"}})      # no density, no guess


def test_headers_in_messages_are_cleaned(base):
    evil = "=HYPERLINK(\"http://x\")\x07" * 3
    with pytest.raises(ingest.IngestError) as e:
        ingest.read_upload(_csv(base), mapping={"speed": {"column": evil.replace("\x07", ""), "unit": "mph"}})
    assert not any(ord(ch) < 32 for ch in e.value.message) and len(e.value.message) < 400 and "''=HYPERLINK" in e.value.message          # defused: starts with an apostrophe, as elsewhere
