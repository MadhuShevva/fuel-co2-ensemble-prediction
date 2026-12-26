"""The upload fault corpus: one clean driving log turned into dozens of damaged copies, each with the outcome the front door must give.

Module 8 of Stage II. The unit tests use it on a small synthetic trip and `evals/run_m8.py` on real held-out trips, so the same table of
expected outcomes is checked at both sizes. A case either must be refused with a given `code` (and a message a driver can read) or must be
repaired, with a log entry that says what was done and, where the repair changes what the numbers mean, a warning.

Nothing here reads a file from the user: the generators work on a DataFrame the caller built, and the outputs are plain bytes.
"""
from __future__ import annotations

import io
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import ingest

SPEED, RPM, TIME = ingest.SPEED, ingest.RPM, ingest.TIME_COLUMN
MAF = "Mass Air Flow Rate [g.s-1]"


@dataclass
class Case:
    name: str
    data: bytes
    outcome: str                                  # "refused" or "repaired"
    code: str = ""                                # refused: the error code expected
    log_has: str = ""                             # repaired: a phrase that must appear in the cleaning log
    warns: tuple = ()                             # repaired: warning codes that must be raised
    no_warns: tuple = ()                          # repaired: warning codes that must not be raised
    fidelity: bool = False                        # repaired: totals must stay within the fidelity gate of the clean file
    group: str = ""                               # "file", "columns", "numbers", "time", "values", "gaps"
    note: str = ""


def _csv(df: pd.DataFrame, sep: str = ",", decimal: str = ".", encoding: str = "utf-8", time_fmt: str = "%Y-%m-%d %H:%M:%S") -> bytes:
    d = df.copy()
    if TIME in d.columns and pd.api.types.is_datetime64_any_dtype(d[TIME]):
        d[TIME] = d[TIME].dt.strftime(time_fmt)
    return d.to_csv(index=False, sep=sep, decimal=decimal).encode(encoding)


def _upsample(df: pd.DataFrame, k: int) -> pd.DataFrame:
    """k readings per second by straight lines between the seconds (a log made at a higher rate, not a copy of the same value)."""
    n = len(df)
    fine = np.arange(0, n - 1 + 1e-9, 1.0 / k)
    out = {TIME: df[TIME].iloc[0] + pd.to_timedelta(np.round(fine * 1000).astype(np.int64), unit="ms")}
    for c in df.columns:
        if c != TIME and pd.api.types.is_numeric_dtype(df[c]):
            out[c] = np.interp(fine, np.arange(n), df[c].to_numpy(dtype=float))
    return pd.DataFrame(out)


def _drop_runs(df: pd.DataFrame, starts, length) -> pd.DataFrame:
    keep = np.ones(len(df), dtype=bool)
    for s in starts:
        keep[s:s + length] = False
    return df[keep].reset_index(drop=True)


def generate(base: pd.DataFrame) -> list[Case]:
    """`base` is a clean 1 Hz log with a `DateTime` column (text or datetime) and at least speed, engine speed and mass air flow."""
    b = base.copy()
    b[TIME] = pd.to_datetime(b[TIME])
    n = len(b)
    assert n >= 600, "the corpus needs at least ten minutes of clean log to damage (the 10-second case must keep 60 rows)"
    cases: list[Case] = []

    def add(name, data, outcome, **kw):
        cases.append(Case(name, data, outcome, **kw))

    clean = _csv(b)
    head = clean.split(b"\n", 1)[0] + b"\n"

    # --- the file itself -----------------------------------------------------------------------------------------------------------------
    add("empty_file", b"", "refused", code="not_csv", group="file")
    add("header_only", head, "refused", code="too_few_rows", group="file")
    add("one_row", b"\n".join(clean.split(b"\n")[:2]) + b"\n", "refused", code="too_few_rows", group="file")
    add("thirty_rows", _csv(b.iloc[:30]), "refused", code="too_few_rows", group="file")
    add("png_image", b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 40, "refused", code="not_csv", group="file")
    add("zip_archive", b"PK\x03\x04" + bytes(range(256)) * 40, "refused", code="not_csv", group="file")
    add("prose_text", (b"This is not a table of readings.\nIt is a letter about a car.\n" * 80), "refused", code="not_csv", group="file")
    add("null_bytes", clean[:2000] + b"\x00\x00\x00" + clean[2000:], "refused", code="not_csv", group="file")
    add("one_giant_line", b",".join([b"a"] * 60_000) + b"\n", "refused", code="not_csv", group="file")
    add("larger_than_25_MB", b"x" * (ingest.MAX_BYTES + 1), "refused", code="too_large", group="file")
    add("more_than_200000_rows", head + b"2022-01-01 08:00:00,1,2\n" * (ingest.MAX_ROWS + 1), "refused", code="too_large", group="file")

    # --- columns -------------------------------------------------------------------------------------------------------------------------
    add("no_speed_column", _csv(b.drop(columns=[SPEED])), "refused", code="missing_columns", group="columns")
    add("no_engine_speed_column", _csv(b.drop(columns=[RPM])), "refused", code="missing_columns", group="columns")
    add("no_time_information", _csv(b.drop(columns=[TIME])), "refused", code="missing_columns", group="columns")
    bad_t = b.copy()
    bad_t[TIME] = ["not a date %d" % i for i in range(n)]
    add("unreadable_dates", _csv(bad_t), "refused", code="missing_columns", group="columns")
    alias = b.rename(columns={TIME: "timestamp", SPEED: "Speed", RPM: "RPM", MAF: "MAF", "Latitude [deg]": "lat", "Longitude [deg]": "lon"})
    add("common_short_headers", _csv(alias), "repaired", log_has="understood column names", fidelity=True, group="columns")
    el = b.drop(columns=[TIME]).copy()
    el.insert(0, "Time [s]", np.arange(n, dtype=float))
    add("elapsed_seconds_instead_of_clock", _csv(el), "repaired", log_has="elapsed seconds", warns=("time_inferred",), group="columns")
    inj = b.copy()
    inj["=HYPERLINK(\"http://example.invalid\",\"x\")"] = np.where(np.arange(n) % 20 == 0, "N/A", "1.5")
    add("formula_in_a_column_name", _csv(inj), "repaired", warns=("non_numeric_cells",), group="columns", note="the name must be escaped wherever it is shown back")

    # --- separators, encodings, numbers --------------------------------------------------------------------------------------------------
    add("semicolons_and_decimal_comma", _csv(b, sep=";", decimal=","), "repaired", log_has="decimal comma", fidelity=True, group="numbers")
    add("tab_separated", _csv(b, sep="\t"), "repaired", log_has="tabs", fidelity=True, group="numbers")
    add("tab_and_decimal_comma", _csv(b, sep="\t", decimal=","), "repaired", log_has="decimal comma", fidelity=True, group="numbers")
    add("byte_order_mark", b"\xef\xbb\xbf" + clean, "repaired", log_has="byte-order mark", fidelity=True, group="numbers")
    cp = b.copy()
    cp["Fahrzeug Größe"] = "Käfer"
    add("windows_1252_text", _csv(cp, encoding="cp1252"), "repaired", log_has="Windows-1252", fidelity=True, group="numbers")
    th = b.copy()
    th[RPM] = th[RPM].map(lambda v: f"{v:,.1f}")
    add("thousands_separators", _csv(th), "refused", code="bad_numbers", group="numbers")
    tx = b.copy()
    tx[SPEED] = "fast"
    add("speed_is_text", _csv(tx), "refused", code="bad_numbers", group="numbers")
    em = b.copy()
    em[SPEED] = ""
    add("speed_column_empty", _csv(em), "refused", code="bad_numbers", group="numbers")
    na = b.copy()
    na[MAF] = na[MAF].astype(object)
    na.loc[np.arange(0, n, 40), MAF] = "N/A"
    add("text_cells_in_an_optional_column", _csv(na), "repaired", warns=("non_numeric_cells",), group="numbers")

    # --- time ----------------------------------------------------------------------------------------------------------------------------
    s10 = b.iloc[::10].reset_index(drop=True)
    s10[TIME] = b[TIME].iloc[0] + pd.to_timedelta(np.arange(len(s10)) * 10, unit="s")
    add("one_reading_every_10_s", _csv(s10), "refused", code="bad_sampling_rate", group="time")
    add("twenty_readings_per_second", _csv(_upsample(b.iloc[:400], 20), time_fmt="%Y-%m-%d %H:%M:%S.%f"), "refused", code="bad_sampling_rate", group="time")
    add("five_readings_per_second", _csv(_upsample(b, 5), time_fmt="%Y-%m-%d %H:%M:%S.%f"), "repaired", log_has="averaged into one reading per second", warns=("resampled",), fidelity=True, group="time")
    add("two_readings_per_second", _csv(_upsample(b, 2), time_fmt="%Y-%m-%d %H:%M:%S.%f"), "repaired", log_has="averaged into one reading per second", warns=("resampled",), fidelity=True, group="time")
    add("one_reading_every_2_s", _csv(_slow(b, 2)), "repaired", warns=("resampled_slow",), group="time", note="measured, not gated")
    add("one_reading_every_5_s", _csv(_slow(b, 5)), "repaired", warns=("resampled_slow",), group="time", note="measured, not gated")
    rows = b.copy()
    rng = np.random.RandomState(7)
    idx = rng.choice(np.arange(10, n - 10), size=n // 20, replace=False)
    shuffled = rows.copy()
    shuffled.iloc[idx] = rows.iloc[rng.permutation(idx)].to_numpy()          # the same rows, in the wrong places
    add("rows_out_of_time_order", _csv(shuffled), "repaired", log_has="out of time order", fidelity=True, group="time")
    dh = clean.split(b"\n")
    dh.insert(n // 2, head.rstrip(b"\n"))
    add("header_repeated_in_the_middle", b"\n".join(dh), "repaired", log_has="repeated header", fidelity=True, group="time")
    dup = pd.concat([b, b.iloc[rng.choice(n, size=max(8, n // 30), replace=False)]]).sort_values(TIME, kind="stable").reset_index(drop=True)
    add("duplicate_rows", _csv(dup), "repaired", log_has="exact repeats", fidelity=True, group="time")

    # --- values --------------------------------------------------------------------------------------------------------------------------
    ng = b.copy()
    k = max(6, n // 40)
    ng.loc[rng.choice(n, size=k, replace=False), SPEED] = -5.0
    add("some_negative_speeds", _csv(ng), "repaired", log_has="impossible", warns=("values_out_of_range",), group="values")
    big = b.copy()
    big.loc[rng.choice(n, size=n // 3, replace=False), SPEED] = 999.0
    add("a_third_of_speeds_impossible", _csv(big), "refused", code="too_many_out_of_range", group="values")
    mph = b.copy()
    mph[SPEED] = mph[SPEED] / 1.609344
    mph = mph.rename(columns={SPEED: "Vehicle Speed [mph]"})
    add("speed_in_miles_per_hour", _csv(mph), "repaired", log_has="converted miles per hour", warns=("units_converted",), fidelity=True, group="values")
    zs = b.copy()
    zs[SPEED] = 0.0
    add("never_moves", _csv(zs), "refused", code="no_movement", group="values")
    cr = b.copy()
    cr[RPM] = 1500.0
    add("engine_speed_never_changes", _csv(cr), "refused", code="constant_signal", group="values")
    cm = b.copy()
    cm[MAF] = 5.0
    add("air_flow_stuck", _csv(cm), "repaired", warns=("constant_signal",), group="values")

    # --- gaps ----------------------------------------------------------------------------------------------------------------------------
    starts = np.linspace(20, n - 40, 10).astype(int)
    add("a_few_short_gaps", _csv(_drop_runs(b, starts, 2)), "repaired", log_has="missing second", fidelity=True, group="gaps")
    add("one_gap_of_two_minutes", _csv(_drop_runs(b, [n // 2], 120)), "repaired", warns=("long_gap",), group="gaps")
    many = np.arange(20, n - 20, 7)
    add("more_than_a_tenth_missing", _csv(_drop_runs(b, many, 1)), "repaired", warns=("data_missing",), group="gaps")
    return cases


def _slow(b: pd.DataFrame, step: int) -> pd.DataFrame:
    s = b.iloc[::step].reset_index(drop=True)
    s[TIME] = b[TIME].iloc[0] + pd.to_timedelta(np.arange(len(s)) * step, unit="s")
    return s


def corrupt(data: bytes, rng: np.random.RandomState) -> bytes:
    """One random damage for the fuzz test: flip bytes, cut, repeat a block, splice noise, swap the separator, or lie about the encoding."""
    kind = rng.randint(0, 7)
    n = len(data)
    if kind == 0:                                                    # flip a few bytes
        b = bytearray(data)
        for i in rng.randint(0, n, size=max(1, n // 500)):
            b[i] = rng.randint(0, 256)
        return bytes(b)
    if kind == 1:                                                    # cut anywhere
        return data[: rng.randint(0, n)]
    if kind == 2:                                                    # repeat a block
        a = rng.randint(0, n)
        return data[:a] + data[a:a + 4000] * 5 + data[a:]
    if kind == 3:                                                    # splice noise in the middle
        a = rng.randint(0, n)
        return data[:a] + rng.bytes(rng.randint(1, 3000)) + data[a:]
    if kind == 4:                                                    # change the separator
        return data.replace(b",", [b";", b"\t", b"|", b" "][rng.randint(0, 4)])
    if kind == 5:                                                    # delete a random column's worth of commas
        lines = data.split(b"\n")
        return b"\n".join(ln.replace(b",", b"", rng.randint(0, 3)) if rng.rand() < 0.3 else ln for ln in lines)
    return data.decode("utf-8", "ignore").encode("utf-16")           # the wrong encoding altogether


def evaluate(case: Case) -> dict:
    """Run one case through the front door and say whether it behaved as expected. Shared by the unit tests and `evals/run_m8.py`."""
    import json
    failures: list[str] = []
    got, code, result = "repaired", "", None
    try:
        result = ingest.read_upload(case.data)
    except ingest.IngestError as e:
        got, code = "refused", e.code
        if not e.message or e.message[:1] in ("=", "+", "-", "@") or len(e.message) > 600:
            failures.append("the refusal message is empty, unescaped or too long")
        if case.name == "formula_in_a_column_name" and "HYPERLINK" in json.dumps([e.message, e.details]) and "'=HYPERLINK" not in json.dumps([e.message, e.details]):
            failures.append("a formula was echoed unescaped")
    if got != case.outcome:
        failures.append(f"expected {case.outcome}, got {got}" + (f" ({code})" if code else ""))
    elif got == "refused" and code != case.code:
        failures.append(f"expected code {case.code}, got {code}")
    if result is not None and got == case.outcome:
        text = " | ".join(f"{e['what']} {e['how']}" for e in result.cleaning_log).lower()
        warned = {p["code"] for p in result.problems}
        if case.log_has and case.log_has.lower() not in text:
            failures.append(f"the log does not say '{case.log_has}'")
        for w in case.warns:
            if w not in warned:
                failures.append(f"missing warning {w}")
        for w in case.no_warns:
            if w in warned:
                failures.append(f"unexpected warning {w}")
        dumped = json.dumps([result.cleaning_log, result.problems, result.preview])
        if "HYPERLINK" in dumped and "'=HYPERLINK" not in dumped:
            failures.append("a formula was echoed unescaped")
    return {"name": case.name, "group": case.group, "expected": case.outcome, "code": case.code, "got": got, "got_code": code, "ok": not failures, "failures": failures, "result": result}
