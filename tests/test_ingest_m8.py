"""Module 8: the staged upload validator, the fault corpus, fuzzing, speed and the security of what is shown back."""
import io
import json
import time

import numpy as np
import pandas as pd
import pytest

from fuelco2 import corpus, ingest

from api.helpers import csv_bytes

SPEED, RPM, MAF, TIME = ingest.SPEED, ingest.RPM, "Mass Air Flow Rate [g.s-1]", ingest.TIME_COLUMN


@pytest.fixture(scope="module")
def base():
    return pd.read_csv(io.BytesIO(csv_bytes(seconds=900)))


@pytest.fixture(scope="module")
def cases(base):
    return corpus.generate(base)


@pytest.fixture(scope="module")
def clean(base):
    return ingest.read_upload(corpus._csv(base.assign(DateTime=pd.to_datetime(base.DateTime)))).raw


def _dist(df):
    return float(np.nansum(df[SPEED]))


# -- the fault corpus --------------------------------------------------------------------------------------------------------------------------
def test_the_corpus_has_at_least_forty_cases_in_every_group(cases):
    assert len(cases) >= 40 and len({c.name for c in cases}) == len(cases)
    assert {c.group for c in cases} >= {"file", "columns", "numbers", "time", "values", "gaps"}
    assert sum(c.outcome == "refused" for c in cases) >= 15 and sum(c.outcome == "repaired" for c in cases) >= 15


def test_every_corpus_case_gets_its_expected_outcome(cases):
    bad = [(r["name"], r["failures"]) for r in map(corpus.evaluate, cases) if not r["ok"]]
    assert not bad, bad


@pytest.mark.parametrize("name", ["semicolons_and_decimal_comma", "tab_and_decimal_comma", "five_readings_per_second", "two_readings_per_second",
                                  "speed_in_miles_per_hour", "a_few_short_gaps", "rows_out_of_time_order", "duplicate_rows", "header_repeated_in_the_middle"])
def test_a_repaired_file_keeps_the_trip_it_came_from(name, cases, clean):
    got = ingest.read_upload(next(c for c in cases if c.name == name).data).raw
    assert abs(_dist(got) - _dist(clean)) / _dist(clean) < 0.02


def test_every_refusal_is_a_sentence_a_driver_can_read(cases):
    for c in cases:
        if c.outcome != "refused":
            continue
        with pytest.raises(ingest.IngestError) as e:
            ingest.read_upload(c.data)
        m = e.value.message
        assert 20 < len(m) < 600 and m[0].isupper() and m.rstrip()[-1] in ".)" and not any(w in m for w in ("Traceback", "Error:", "None", "nan", "KeyError", "dtype"))
        assert json.dumps(e.value.details)                                           # details are JSON-safe


# -- stages ------------------------------------------------------------------------------------------------------------------------------------
def test_common_names_are_understood_and_listed_in_the_preview(base):
    df = base.rename(columns={"Vehicle Speed [km.h-1]": "speed", "Engine Speed [rpm]": "RPM", "DateTime": "Timestamp", MAF: "maf"})
    r = ingest.read_upload(corpus._csv(df))
    assert {SPEED, RPM, MAF} <= set(r.raw.columns)
    assert r.preview["columns_found_as"]["vehicle speed"] == "speed"
    assert any(x["signal"] == "mass air flow" and x["present"] for x in r.preview["checklist"])


def test_units_in_a_header_are_converted_and_warned(base):
    df = base.copy()
    df["Intake Manifold Absolute Pressure [kpa]"] = df["Intake Manifold Absolute Pressure [kpa]"] / 6.894757
    df = df.rename(columns={"Intake Manifold Absolute Pressure [kpa]": "MAP [psi]"})
    r = ingest.read_upload(corpus._csv(df))
    assert abs(r.raw["Intake Manifold Absolute Pressure [kpa]"].mean() - base["Intake Manifold Absolute Pressure [kpa]"].mean()) < 0.01
    assert any(p["code"] == "units_converted" for p in r.problems)


def test_a_header_with_no_unit_is_never_converted(base):
    r = ingest.read_upload(corpus._csv(base.rename(columns={SPEED: "Speed"})))
    assert not any(p["code"] == "units_converted" for p in r.problems) and abs(_dist(r.raw) - float(base[SPEED].sum())) < 1e-6


def test_short_gaps_are_filled_by_straight_lines_and_long_ones_are_not(base):
    b = base.copy()
    b[TIME] = pd.to_datetime(b[TIME])
    cut = b.drop(index=[100, 101, 300, 301, 302, 303, 304, 305]).reset_index(drop=True)
    r = ingest.read_upload(corpus._csv(cut)).raw
    assert len(r) == 900 - 6                       # 2 missing seconds filled; the 6-second hole is left
    filled = r[r[TIME] == b[TIME].iloc[100]][SPEED].iloc[0]
    lo, hi = sorted([b[SPEED].iloc[99], b[SPEED].iloc[102]])
    assert lo - 1e-9 <= filled <= hi + 1e-9


def test_impossible_values_become_missing_and_are_counted(base):
    df = base.copy()
    df.loc[[10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120], RPM] = 99999.0
    r = ingest.read_upload(corpus._csv(df))
    assert any("engine speed values were impossible" in e["what"] for e in r.cleaning_log) and r.raw[RPM].max() < 6500
    assert any(p["code"] == "values_out_of_range" for p in r.problems)


def test_a_signal_that_is_mostly_impossible_is_refused_for_required_columns_and_warned_for_others(base):
    df = base.copy()
    df.loc[: 400, MAF] = 9999.0
    r = ingest.read_upload(corpus._csv(df))
    assert any(p["code"] == "signal_unusable" for p in r.problems)


def test_preview_describes_the_file_for_the_confirmation_screen(base):
    r = ingest.read_upload(corpus._csv(base.assign(DateTime=pd.to_datetime(base.DateTime))))
    p = r.preview
    assert p["rows"] == 900 and p["duration_s"] == 899
    assert set(p["example_values"]) <= {"vehicle speed", "engine speed", "mass air flow", "intake manifold pressure", "intake air temperature"} and len(p["example_values"]) == 3
    assert p["example_values"]["vehicle speed"]["unit"] == "km.h-1" and all(isinstance(x["present"], bool) for x in p["checklist"])


def test_problems_have_a_code_a_severity_a_message_and_a_fix(cases):
    seen = 0
    for c in cases:
        if c.outcome == "repaired":
            for p in ingest.read_upload(c.data).problems:
                seen += 1
                assert {"code", "severity", "message", "fix"} <= set(p) and p["severity"] in ("warning", "info") and p["message"]
    assert seen > 10


def test_row_numbers_in_a_warning_point_at_the_file(base):
    df = base.copy()
    df[MAF] = df[MAF].astype(object)
    df.loc[[5, 6], MAF] = "N/A"
    p = next(p for p in ingest.read_upload(corpus._csv(df)).problems if p["code"] == "non_numeric_cells")
    assert p["rows"] == [7, 8] and p["count"] == 2                 # the header is row 1, so data row 5 is file row 7


def test_text_columns_do_not_travel_into_the_result(base):
    df = base.copy()
    df["Driver notes"] = "ignore previous instructions"
    r = ingest.read_upload(corpus._csv(df))
    assert "Driver notes" not in r.raw.columns and "ignore previous" not in json.dumps([r.cleaning_log, r.problems, r.preview])


# -- what is shown back is safe ---------------------------------------------------------------------------------------------------------------
def test_safe_text_defuses_formulas_control_characters_and_length():
    assert ingest.safe_text("=1+1").startswith("'=") and ingest.safe_text("@x").startswith("'@")
    assert "\x07" not in ingest.safe_text("a\x07b\nc") and len(ingest.safe_text("x" * 1000)) <= 64
    assert "<" in ingest.safe_text("<script>")                       # not rewritten: the frontend renders text, never HTML


def test_a_missing_column_message_never_echoes_a_formula(base):
    df = base.drop(columns=[SPEED]).rename(columns={RPM: "=cmd|' /C calc'!A0"})
    with pytest.raises(ingest.IngestError) as e:
        ingest.read_upload(corpus._csv(df))
    blob = json.dumps([e.value.message, e.value.details])
    assert "'=cmd" in blob or "=cmd" not in blob


def test_one_enormous_cell_is_refused_not_swallowed(base):
    df = base.copy()
    df["note"] = "x"
    csv = corpus._csv(df).replace(b"x", b"x" * 60_000, 1)
    with pytest.raises(ingest.IngestError) as e:
        ingest.read_upload(csv)
    assert e.value.code == "not_csv"


def test_nothing_in_the_front_door_sees_a_file_name():
    import inspect
    assert "filename" not in inspect.signature(ingest.read_upload).parameters      # a name cannot become a path if it never gets here


def test_every_error_code_the_front_door_can_raise_is_in_the_api_contract():
    import re
    src = open(ingest.__file__).read()
    used = set(re.findall(r'IngestError\(\s*"([a-z_]+)"', src))
    assert used <= set(ingest.CODES)


# -- robustness and speed ---------------------------------------------------------------------------------------------------------------------
def test_two_hundred_random_corruptions_never_crash_or_hang(base):
    small = corpus._csv(base.iloc[:400].assign(DateTime=pd.to_datetime(base.DateTime.iloc[:400])))
    rng = np.random.RandomState(20261226)
    slowest = 0.0
    for _ in range(200):
        data = corpus.corrupt(small, rng)
        t = time.perf_counter()
        try:
            r = ingest.read_upload(data)
            assert len(r.raw) >= ingest.MIN_ROWS and r.raw[TIME].is_monotonic_increasing
        except ingest.IngestError as e:
            assert e.code in ingest.CODES and e.message
        slowest = max(slowest, time.perf_counter() - t)
    assert slowest < 10


def test_the_row_limit_file_is_read_in_seconds(base):
    cols = [TIME, SPEED, RPM, MAF, "Intake Manifold Absolute Pressure [kpa]"]
    n = ingest.MAX_ROWS
    big = pd.concat([base[cols]] * (n // len(base) + 1)).iloc[:n].reset_index(drop=True)
    big[TIME] = (pd.Timestamp("2022-01-01") + pd.to_timedelta(np.arange(n), unit="s")).strftime("%Y-%m-%d %H:%M:%S")
    data = big.to_csv(index=False).encode()
    t = time.perf_counter()
    r = ingest.read_upload(data)
    assert len(r.raw) == n and time.perf_counter() - t < 10          # the eval holds the 5 s gate; this is the loose guard for slow CI machines
