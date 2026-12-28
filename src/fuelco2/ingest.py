"""Front door for a user's driving log: bytes in, a cleaned 1 Hz telemetry table plus a plain account of what was done, or a plain-language refusal.

Module 8 of Stage II. The stages run in the order of docs/stage2/m08-upload-and-validation.md and stop at the first failure:
file, shape, columns, types, time, ranges, gaps. Everything that is repaired is written to `cleaning_log` (what, how many rows, how) and
anything the user should weigh goes to `problems` as a warning; anything that would make a report misleading is refused with a stable `code`
(the API contract) and a message written for a driver, not an engineer.

Rules this module keeps:
* A repair never hides a problem: each one is logged, and repairs that change the data's meaning (resampling, unit conversion, filled seconds) also raise a warning.
* Nothing the user typed is echoed unescaped: column names in messages are cleaned of control characters, truncated, and defused if they start like a spreadsheet formula.
* Text columns are dropped from the result (the models never use them), so text from the file cannot travel into later stages.
* No time information is never guessed: a file with neither a clock time nor elapsed seconds is refused, because its sampling rate cannot be known.
"""
from __future__ import annotations

import io
import math
import re
import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import config as C
from . import mapping as M

MAX_BYTES = 25 * 1024 * 1024
MAX_ROWS = 200_000
MIN_ROWS = 60
MAX_LINE_CHARS = 50_000                     # a longer line is not a row of readings
SAMPLING_OK = (0.9, 1.1)                    # median seconds between readings accepted as 1 Hz
RESAMPLE_RANGE = (0.1, 5.0)                 # outside this the rate cannot be repaired
FILL_MAX_MISSING_S = C.INTERPOLATION_LIMIT  # missing seconds filled by interpolation
WARN_SHARE, ERROR_SHARE = 0.01, 0.20        # out-of-range shares
MISSING_WARN_SHARE = 0.10

TIME_COLUMN = "DateTime"
SPEED, RPM = "Vehicle Speed [km.h-1]", "Engine Speed [rpm]"
REQUIRED = [TIME_COLUMN] + C.INFERENCE_REQUIRED
_BINARY_MAGIC = (b"PK\x03\x04", b"\x89PNG", b"\xff\xd8\xff", b"%PDF", b"\x1f\x8b", b"GIF8", b"\x7fELF", b"MZ", b"BZh", b"7z\xbc\xaf", b"Rar!")
_DELIMS = [",", ";", "\t"]

CODES = ("unauthorised", "not_found", "too_large", "not_csv", "missing_columns", "bad_sampling_rate", "too_few_rows",
         "unsupported_vehicle_class", "rate_limited", "internal", "invalid_request",
         "bad_numbers", "too_many_out_of_range", "no_movement", "constant_signal")

PLAIN = {SPEED: "vehicle speed", RPM: "engine speed", TIME_COLUMN: "date and time", "Latitude [deg]": "latitude", "Longitude [deg]": "longitude",
         "Altitude [m]": "altitude", "GPS Speed [km.h-1]": "GPS speed", "Acceleration [m.s-2]": "acceleration", "Intake Air Temperature [c]": "intake air temperature",
         "Mass Air Flow Rate [g.s-1]": "mass air flow", "Intake Manifold Absolute Pressure [kpa]": "intake manifold pressure", "Barometric Pressure [kpa]": "barometric pressure",
         "Phi": "air-fuel equivalence ratio (Phi)", "Ambient Air Temperature [c]": "ambient air temperature", "Temperature [c]": "temperature", "Slope [%]": "road slope",
         C.FUEL_HISTORY_SIGNAL: "fuel rate"}
FRIENDLY = PLAIN                                                            # the earlier name

# Names people and loggers commonly use. Matching ignores case, spaces, brackets and punctuation, so "Vehicle speed (km.h-1)" already matches.
# Only unambiguous names are listed; anything else is the column matcher's job (module 10).
_ALIASES = {
    TIME_COLUMN: ["timestamp", "datetime", "date time", "time stamp", "date_time"],
    SPEED: ["vehicle speed", "speed", "speed kmh", "vss", "obd speed", "vehicle speed kmh", "vehicle speed mph", "speed mph", "vehicle speed ms"],
    RPM: ["rpm", "engine rpm", "engine speed", "engine speed rpm"],
    "Latitude [deg]": ["latitude", "lat"], "Longitude [deg]": ["longitude", "lon", "lng", "long"],
    "Altitude [m]": ["altitude", "elevation"], "GPS Speed [km.h-1]": ["gps speed", "gps speed kmh"],
    "Acceleration [m.s-2]": ["acceleration", "accel"], "Intake Air Temperature [c]": ["intake air temperature", "iat", "intake air temp"],
    "Mass Air Flow Rate [g.s-1]": ["maf", "mass air flow", "mass air flow rate", "air flow rate"],
    "Intake Manifold Absolute Pressure [kpa]": ["map", "intake manifold pressure", "manifold absolute pressure", "intake manifold absolute pressure"],
    "Barometric Pressure [kpa]": ["barometric pressure", "baro", "barometer"],
    "Ambient Air Temperature [c]": ["ambient air temperature", "ambient temperature", "ambient temp"],
    "Slope [%]": ["slope", "road slope", "grade"],
}
_ELAPSED = ["time s", "elapsed", "elapsed time", "elapsed time s", "seconds", "time elapsed", "t s", "time", "t"]


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(name).lower())


_BY_KEY: dict[str, str] = {}
for _canon in set(C.INPUT_SIGNALS) | {SPEED, RPM, TIME_COLUMN, C.FUEL_HISTORY_SIGNAL}:
    _BY_KEY[_key(_canon)] = _canon
for _canon, _names in _ALIASES.items():
    for _n in _names:
        _BY_KEY.setdefault(_key(_n), _canon)
_ELAPSED_KEYS = {_key(n) for n in _ELAPSED}


class IngestError(Exception):
    """A file that cannot be analysed. `code` is part of the API contract; `message` is shown to the user."""

    def __init__(self, code: str, message: str, details: dict | None = None):
        super().__init__(message)
        self.code, self.message, self.details = code, message, details or {}


@dataclass
class Ingested:
    raw: pd.DataFrame
    cleaning_log: list[dict] = field(default_factory=list)
    problems: list[dict] = field(default_factory=list)       # warnings only; errors raise IngestError
    preview: dict = field(default_factory=dict)


def safe_text(s, n: int = 60) -> str:
    """Make a user-supplied string safe to show back: no control characters, bounded, and not a spreadsheet formula."""
    s = re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", str(s)).strip()
    s = s[:n] + ("..." if len(s) > n else "")
    return "'" + s if s[:1] in ("=", "+", "-", "@") else s


def _problem(code: str, message: str, fix: str = "", severity: str = "warning", rows: list[int] | None = None, **extra) -> dict:
    d = {"code": code, "severity": severity, "message": message, "fix": fix}
    if rows:
        d["rows"] = [int(r) for r in rows[:10]]
    return {**d, **extra}


def _log(log: list[dict], what: str, rows: int = 0, how: str = "") -> None:
    log.append({"what": what, "rows": int(rows), "how": how})


def _decode(data: bytes, log: list[dict]) -> str:
    try:
        text = data.decode("utf-8-sig")
        if data.startswith(b"\xef\xbb\xbf"):
            _log(log, "removed a byte-order mark from the start of the file", 0, "decoded as UTF-8 with BOM")
        return text
    except UnicodeDecodeError:
        _log(log, "the file is not UTF-8; read as Windows-1252", 0, "re-decoded the bytes")
        return data.decode("cp1252", errors="replace")


def _delimiter(head: str) -> str:
    lines = [ln for ln in head.splitlines() if ln.strip()][:20]
    if not lines:
        raise IngestError("not_csv", "The file is empty. Upload a CSV file with one reading per row and column names on the first row.")
    best, best_score = None, 0
    for d in _DELIMS:
        counts = [ln.count(d) for ln in lines]
        if counts[0] >= 2 and len(set(counts)) <= 2:          # a header with 3+ fields and a consistent width
            if counts[0] > best_score:
                best, best_score = d, counts[0]
    if best is None:
        raise IngestError("not_csv", "This does not look like a table of readings. Upload a CSV file (comma, semicolon or tab separated) "
                                     "with column names on the first row.")
    return best


def check_container(data: bytes) -> None:
    if len(data) == 0:
        raise IngestError("not_csv", "The file is empty. Upload a CSV file with one reading per row and column names on the first row.")
    if len(data) > MAX_BYTES:
        raise IngestError("too_large", f"The file is {len(data) / 1e6:.1f} MB; the limit is {MAX_BYTES // (1024 * 1024)} MB. "
                                       "Upload one trip or one day at a time.", {"bytes": len(data), "limit_bytes": MAX_BYTES})
    if data.startswith(_BINARY_MAGIC) or b"\x00" in data[:8192]:
        raise IngestError("not_csv", "This is not a text file. Export your log as CSV (comma, semicolon or tab separated) and upload that.")


# -- units -----------------------------------------------------------------------------------------------------------------------------------
def _unit_token(header: str) -> str:
    m = re.search(r"[\[(]([^\])]*)[\])]", header)
    return (m.group(1) if m else header.split()[-1] if header.split() else "").lower().replace(" ", "")


def _unit_factor(canon: str, header: str) -> tuple[float, float, str] | None:
    """(scale, offset, description) to bring a column to the unit the models were trained in, or None when no conversion applies."""
    u = _unit_token(header)
    h = header.lower()
    if canon in (SPEED, "GPS Speed [km.h-1]"):
        if u == "mph" or re.search(r"\bmph\b", h):
            return 1.609344, 0.0, "miles per hour to km/h"
        if u in ("m/s", "m.s-1", "ms-1", "mps"):
            return 3.6, 0.0, "metres per second to km/h"
    if canon in ("Intake Manifold Absolute Pressure [kpa]", "Barometric Pressure [kpa]"):
        if u == "psi":
            return 6.894757, 0.0, "psi to kPa"
        if u == "bar":
            return 100.0, 0.0, "bar to kPa"
        if u in ("hpa", "mbar"):
            return 0.1, 0.0, f"{u} to kPa"
        if u == "pa":
            return 0.001, 0.0, "Pa to kPa"
    if canon in ("Intake Air Temperature [c]", "Ambient Air Temperature [c]", "Temperature [c]"):
        if u in ("f", "°f", "degf", "fahrenheit"):
            return 5 / 9, -32 * 5 / 9, "degrees Fahrenheit to Celsius"
    return None


# -- numbers ---------------------------------------------------------------------------------------------------------------------------------
_THOUSANDS = re.compile(r"^\s*-?\d{1,3}(,\d{3})+(\.\d+)?\s*$")


def _numeric(col: pd.Series, decimal_comma: bool) -> pd.Series:
    if decimal_comma:
        col = col.str.replace(",", ".", regex=False)
    return pd.to_numeric(col, errors="coerce")


def _read_table(text: str, delim: str, log: list[dict]) -> tuple[pd.DataFrame, bool]:
    decimal_comma = False
    if delim != "," and re.search(r"\d,\d", text[:20000]):
        decimal_comma = True
        _log(log, "numbers use a decimal comma", 0, "converted to decimal points")
    if delim != ",":
        _log(log, f"the columns are separated by {'semicolons' if delim == ';' else 'tabs'}", 0, "read with that separator")
    try:
        df = pd.read_csv(io.StringIO(text), sep=delim, dtype=str, keep_default_na=False, engine="c", on_bad_lines="skip")
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeError, ValueError) as exc:
        raise IngestError("not_csv", "The file could not be read as a table. Check that the first row holds the column names and that "
                                     "every row has the same number of columns.", {"reason": type(exc).__name__}) from None
    df.columns = [str(c).strip() for c in df.columns]
    return df, decimal_comma


# -- the stages ------------------------------------------------------------------------------------------------------------------------------
def _map_columns(df: pd.DataFrame, log: list[dict], settled: dict | None = None) -> tuple[pd.DataFrame, dict[str, str]]:
    """Stage 3: understand the column names. Returns the table with canonical names and a map canonical -> original header.
    `settled` holds signals a confirmed column mapping already fixed (module 10); they are left alone."""
    rename, original, seen = {}, dict(settled or {}), set(settled or {})
    for c in df.columns:
        if c in (settled or {}):
            continue
        canon = _BY_KEY.get(_key(c)) or _BY_KEY.get(_key(re.sub(r"[\[(].*?[\])]", "", c)))     # "MAP [psi]" is "MAP": the unit is read from the header later
        if canon is None or canon in seen:
            continue
        seen.add(canon)
        original[canon] = c
        if canon != c:
            rename[c] = canon
    if rename:
        shown = ", ".join(f"'{safe_text(a, 30)}' as '{PLAIN.get(b, b)}'" for a, b in list(rename.items())[:6])
        _log(log, "understood column names: " + shown + (" and more" if len(rename) > 6 else ""), 0, "matched ignoring case, spaces and punctuation, plus a short list of common names")
    return df.rename(columns=rename), original


def _need_time(df: pd.DataFrame, log: list[dict], problems: list[dict]) -> pd.DataFrame:
    """If there is no DateTime column, use a column named like a clock ('time') or elapsed seconds. Never guess a rate from nothing."""
    if TIME_COLUMN in df.columns:
        return df
    for c in df.columns:
        if _key(c) not in _ELAPSED_KEYS and _key(c) not in ("date", "clock"):
            continue
        col = df[c]
        t = pd.to_datetime(col.head(500), errors="coerce") if not col.head(500).str.fullmatch(r"\s*[-+]?\d+(\.\d+)?\s*").mean() > 0.9 else None
        if t is not None and t.notna().mean() > 0.9:
            df = df.rename(columns={c: TIME_COLUMN})
            _log(log, f"used the '{safe_text(c, 30)}' column as the date and time", 0, "renamed")
            return df
        sec = pd.to_numeric(col, errors="coerce")
        if sec.notna().mean() > 0.9 and sec.dropna().is_monotonic_increasing:
            df = df.copy()
            df[TIME_COLUMN] = pd.Timestamp("2000-01-01") + pd.to_timedelta(sec, unit="s")
            df = df.drop(columns=[c])
            _log(log, f"the file has elapsed seconds ('{safe_text(c, 30)}') and no clock time", len(df), "used them as the time of each reading")
            problems.append(_problem("time_inferred", "Your file has elapsed time but no date and time, so the report cannot show clock times or tell two days apart.",
                                     "Add a 'DateTime' column (for example 2022-01-31 08:15:02) if you want clock times."))
            return df
    return df


def _convert_numbers(df: pd.DataFrame, decimal_comma: bool, original: dict, log: list[dict], problems: list[dict]) -> pd.DataFrame:
    """Stage 4: numbers. Text in required columns is refused; a few bad cells in other columns are counted and set to missing."""
    out = {TIME_COLUMN: df[TIME_COLUMN]}
    dropped_text = []
    bad_cells: dict[str, np.ndarray] = {}
    for c in df.columns:
        if c == TIME_COLUMN:
            continue
        raw = df[c]
        if pd.api.types.is_numeric_dtype(raw.dtype):
            out[c] = raw.to_numpy(dtype=float)
            continue
        nonempty = raw.str.strip().ne("")
        if not decimal_comma and nonempty.any() and raw[nonempty].head(2000).str.match(_THOUSANDS).mean() > 0.02:
            # "1,234.5" would be read as missing, silently: refuse in plain words
            raise IngestError("bad_numbers", f"The numbers in the '{safe_text(original.get(c, c), 40)}' column contain thousands separators (like 1,234.5). "
                                             "Export the file again without thousands separators, using a decimal point or a decimal comma.", {"column": safe_text(c)})
        num = _numeric(raw, decimal_comma)
        share = float(num[nonempty].notna().mean()) if nonempty.any() else 0.0
        if c in (SPEED, RPM) and share < 0.8:
            raise IngestError("bad_numbers", f"The '{safe_text(original.get(c, c), 40)}' column should hold numbers, but "
                                             + ("it is empty." if not nonempty.any() else f"only {share * 100:.0f} % of its cells are numbers."),
                              {"column": safe_text(c), "numeric_share": round(share, 3)})
        if c in (SPEED, RPM) or share >= 0.5:
            bad = np.flatnonzero((nonempty & num.isna()).to_numpy())
            if len(bad):
                bad_cells[c] = bad
            out[c] = num.to_numpy(dtype=float, na_value=np.nan)
        else:
            dropped_text.append(c)
    if bad_cells:
        total = sum(len(v) for v in bad_cells.values())
        cols = ", ".join(f"'{safe_text(original.get(c, c), 30)}'" for c in list(bad_cells)[:5])
        first = sorted({int(i) + 2 for v in bad_cells.values() for i in v[:5]})          # the header is row 1; approximate if malformed lines were skipped
        _log(log, f"{total} cells that are not numbers (in {cols}) were treated as missing", total, "set to missing; short gaps are then filled")
        problems.append(_problem("non_numeric_cells", f"{total} cells in {cols} are not numbers (for example text or 'N/A'). They were treated as missing.",
                                 "Check the rows listed (the header is row 1) and export the file again if they should hold numbers.", rows=first, count=total))
    if dropped_text:
        _log(log, f"ignored {len(dropped_text)} text column(s) the analysis does not use", 0, "left out of the analysis")
    return pd.DataFrame(out)


def _parse_time(df: pd.DataFrame, log: list[dict]) -> pd.DataFrame:
    """Stage 5a: the clock. Unreadable dates are refused; a few bad rows are dropped; out-of-order rows are sorted."""
    if pd.api.types.is_datetime64_any_dtype(df[TIME_COLUMN]):
        t = df[TIME_COLUMN]
    else:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)           # "could not infer format": mixed formats are handled row by row on purpose
            t = pd.to_datetime(df[TIME_COLUMN], errors="coerce")
    if t.notna().mean() < 0.9:
        raise IngestError("missing_columns", f"The '{TIME_COLUMN}' column could not be read as dates and times (for example 2022-01-31 08:15:02).", {"missing": [TIME_COLUMN]})
    df = df.copy()
    df[TIME_COLUMN] = t
    n_bad = int(t.isna().sum())
    if n_bad:
        df = df[t.notna()]
        _log(log, f"{n_bad} rows without a readable date and time were removed", n_bad, "dropped")
    if not df[TIME_COLUMN].is_monotonic_increasing:
        moved = int((df[TIME_COLUMN].diff().dt.total_seconds() < 0).sum())
        df = df.sort_values(TIME_COLUMN, kind="stable")
        _log(log, f"{moved} rows were out of time order", moved, "sorted by time")
    return df.reset_index(drop=True)


def _drop_duplicates(df: pd.DataFrame, log: list[dict], problems: list[dict]) -> pd.DataFrame:
    n0 = len(df)
    df = df.drop_duplicates()
    same_row = n0 - len(df)
    if same_row:
        _log(log, f"{same_row} rows were exact repeats of another row", same_row, "removed")
        if same_row / max(n0, 1) > 0.01:
            problems.append(_problem("duplicate_rows", f"{same_row} rows ({same_row / n0 * 100:.0f} %) were exact repeats and were removed.",
                                     "Check how the log was exported; repeated rows can mean a logging fault.", count=same_row))
    return df.reset_index(drop=True)


def _unit_convert(df: pd.DataFrame, original: dict, log: list[dict], problems: list[dict], chosen: dict | None = None) -> pd.DataFrame:
    """`chosen` holds the unit conversions of a confirmed column mapping: for those signals the person's unit is used, whatever the header says."""
    for canon, header in original.items():
        if canon not in df.columns:
            continue
        f = chosen[canon] if chosen is not None and canon in chosen else _unit_factor(canon, header)
        if f:
            scale, off, what = f
            df[canon] = df[canon] * scale + off
            _log(log, f"the '{safe_text(header, 30)}' column is in {what.split(' to ')[0]}", int(df[canon].notna().sum()), f"converted {what}")
            problems.append(_problem("units_converted", f"'{safe_text(header, 30)}' was read as {what.split(' to ')[0]} and converted ({what}). Check the example values in the preview.",
                                     "If the unit is not what the header says, rename the column and upload again."))
    return df


def _sampling(df: pd.DataFrame, log: list[dict], problems: list[dict]) -> tuple[pd.DataFrame, float]:
    """Stage 5b: bring the readings to one per whole second. Returns the table and the median interval of the original file."""
    dt = df[TIME_COLUMN].diff().dt.total_seconds().dropna()
    dt = dt[dt > 0]
    median = float(dt.median()) if len(dt) else float("nan")
    ok = SAMPLING_OK[0] <= median <= SAMPLING_OK[1]
    if np.isnan(median):
        raise IngestError("bad_sampling_rate", "The times in your file do not advance, so the readings cannot be put in order.", {"median_interval_s": None})
    if not ok and not (RESAMPLE_RANGE[0] <= median <= RESAMPLE_RANGE[1]):
        raise IngestError("bad_sampling_rate", f"Your file records a reading every {median:.2g} seconds. This analysis needs one reading per second "
                                               f"(it can repair files between {RESAMPLE_RANGE[0]:g} and {RESAMPLE_RANGE[1]:g} seconds apart).",
                          {"median_interval_s": round(median, 3)})
    sec = df[TIME_COLUMN].dt.floor("s")
    num = [c for c in df.columns if c != TIME_COLUMN]
    if median < SAMPLING_OK[0]:
        n0 = len(df)
        g = df[num].groupby(sec.to_numpy()).mean()
        df = g.reset_index()
        df.columns = [TIME_COLUMN] + num
        _log(log, f"readings came about every {median:.2g} s", n0, f"averaged into one reading per second ({n0} to {len(df)} rows)")
        problems.append(_problem("resampled", f"Your file has about {1 / median:.0f} readings per second. They were averaged into one per second, which is what the analysis expects.",
                                 "Short spikes lasting less than a second are smoothed out.", count=n0))
    else:
        keep = ~sec.duplicated(keep="first").to_numpy()
        if not keep.all():
            _log(log, f"{int((~keep).sum())} readings fell in a second that already had one", int((~keep).sum()), "kept the first of each second")
        df = df[keep].copy()
        df[TIME_COLUMN] = sec[keep].to_numpy()
        df = df.reset_index(drop=True)
        if not ok:
            problems.append(_problem("resampled_slow", f"Your file has a reading every {median:.2g} seconds, not every second. The seconds in between were filled by drawing straight lines between readings.",
                                     "Brief events (hard braking, short idling) can be missed. Treat the numbers as approximate, or log at one reading per second.", count=len(df)))
    return df, median


def _ranges(df: pd.DataFrame, log: list[dict], problems: list[dict]) -> pd.DataFrame:
    """Stage 6: values no real vehicle produces become missing; how many is counted and told."""
    n = len(df)
    flagged = {}
    for c in df.columns:
        if c == TIME_COLUMN:
            continue
        v = df[c].to_numpy(dtype=float).copy()
        bad = np.isinf(v)
        with np.errstate(invalid="ignore"):
            if c in C.NEGATIVE_AS_MISSING:
                bad |= v < 0
            if c in C.PHYSICAL_LIMITS:
                lo, hi = C.PHYSICAL_LIMITS[c]
                bad |= (v < lo) | (v > hi)
        k = int(bad.sum())
        if k:
            flagged[c] = k
            v[bad] = np.nan
            df[c] = v
    for c, k in flagged.items():
        share = k / n
        name = PLAIN.get(c, c)
        if c in C.INFERENCE_REQUIRED and share > ERROR_SHARE:
            raise IngestError("too_many_out_of_range", f"About {share * 100:.0f} % of the {name} values in your file are outside what a vehicle can do. "
                                                       "Check the units and that the right column was exported.", {"column": c, "share": round(share, 3)})
        _log(log, f"{k} {name} values were impossible and treated as missing", k, "set to missing; short gaps are then filled")
        if share > ERROR_SHARE:
            problems.append(_problem("signal_unusable", f"{share * 100:.0f} % of the {name} values are impossible, so this signal was not used where it was bad.", "Check the units and the column."))
        elif share > WARN_SHARE:
            problems.append(_problem("values_out_of_range", f"{k} {name} values ({share * 100:.1f} %) are outside what a vehicle can do and were treated as missing.",
                                     "A few are normal after a sensor glitch; many mean a wrong unit or column.", count=k))
    return df


def _fill_gaps(df: pd.DataFrame, max_dt: int, slow: bool, log: list[dict], problems: list[dict]) -> pd.DataFrame:
    """Stage 7: fill missing seconds by straight lines where the hole is small enough; say what is left."""
    t0 = df[TIME_COLUMN].iloc[0]
    sec = ((df[TIME_COLUMN] - t0).dt.total_seconds()).to_numpy().astype(np.int64)
    d = np.diff(sec)
    left = np.flatnonzero((d > 1) & (d <= max_dt))
    filled = 0
    if len(left):
        counts = d[left] - 1
        filled = int(counts.sum())
        idx_left = np.repeat(left, counts)
        offs = np.concatenate([np.arange(1, k + 1) for k in counts])
        frac = offs / d[idx_left]
        add = {TIME_COLUMN: t0 + pd.to_timedelta(sec[idx_left] + offs, unit="s")}
        for c in (c for c in df.columns if c != TIME_COLUMN):
            v = df[c].to_numpy(dtype=float)
            add[c] = v[idx_left] + (v[idx_left + 1] - v[idx_left]) * frac
        df = pd.concat([df, pd.DataFrame(add)], ignore_index=True).sort_values(TIME_COLUMN, kind="stable").reset_index(drop=True)
        _log(log, f"{len(left)} gap(s) of up to {int(counts.max())} missing second(s)" if not slow else f"{filled} seconds between slow readings", filled,
             "filled by straight lines between the readings on each side")
        sec = ((df[TIME_COLUMN] - t0).dt.total_seconds()).to_numpy().astype(np.int64)
        d = np.diff(sec)
    span = int(sec[-1] - sec[0]) + 1
    holes = d[d > 1]
    missing = int((holes - 1).sum())
    mid = np.flatnonzero((d > max_dt) & (d <= C.TRIP_GAP_SECONDS))
    n_split = int((d > C.TRIP_GAP_SECONDS).sum())
    if len(mid):
        problems.append(_problem("gap", f"{len(mid)} gap(s) of {max_dt} to {C.TRIP_GAP_SECONDS} seconds without readings were left as they are.",
                                 "Results around these gaps are less reliable.", count=int(len(mid)), rows=[int(i) + 2 for i in mid]))
    if n_split:
        problems.append(_problem("long_gap", f"{n_split} gap(s) longer than {C.TRIP_GAP_SECONDS} seconds split the file into separate trips.",
                                 "This is normal if you stopped logging between trips.", count=n_split))
    share = ((missing + (0 if slow else filled)) / span) if span else 0.0
    if share > MISSING_WARN_SHARE:
        problems.append(_problem("data_missing", f"About {share * 100:.0f} % of the seconds in your file had no reading (the logger skipped them). "
                                                 f"{0 if slow else filled} were filled in and {missing} were left empty.",
                                 "Results are less reliable when this much is missing.", share=round(share, 3)))
    return df


def _movement(df: pd.DataFrame, problems: list[dict]) -> None:
    sp, rp = df[SPEED], df[RPM]
    if int(sp.notna().sum()) < MIN_ROWS or int(rp.notna().sum()) < MIN_ROWS:
        raise IngestError("bad_numbers", "After removing impossible values, fewer than a minute of speed and engine speed readings are left.", {})
    if float(sp.max()) < 1.0:
        raise IngestError("no_movement", "The vehicle never moves in this file (the speed is zero all the way through). Check that the speed column is the right one, "
                                         "or upload a log from a drive.")
    for c in (SPEED, RPM):
        if float(df[c].std(skipna=True)) == 0.0:
            raise IngestError("constant_signal", f"The {PLAIN[c]} never changes in this file, so it is probably a stuck or wrong column.", {"column": c})
    # Only signals that must move when the engine does can be called stuck; temperatures and pressure at rest legitimately stay flat on a short drive.
    for c in ("Mass Air Flow Rate [g.s-1]", "Intake Manifold Absolute Pressure [kpa]"):
        if c in df.columns and df[c].notna().sum() >= MIN_ROWS and float(df[c].std(skipna=True)) == 0.0:
            problems.append(_problem("constant_signal", f"The {PLAIN[c]} never changes in this file, so the sensor may be stuck. The estimate for this file can be far off (in our test, by up to half).",
                                     "Check the sensor or the column before relying on this report."))


def _preview(df: pd.DataFrame, original: dict) -> dict:
    present = {c: c in df.columns for c in C.INPUT_SIGNALS + [C.FUEL_HISTORY_SIGNAL]}
    units = {c: (re.search(r"\[(.*?)\]", c).group(1) if "[" in c else "") for c in present}
    sig = {}
    for c in [SPEED, RPM, "Mass Air Flow Rate [g.s-1]", "Intake Manifold Absolute Pressure [kpa]", "Intake Air Temperature [c]"]:
        if c in df.columns and df[c].notna().any() and len(sig) < 3:
            sig[PLAIN[c]] = {"unit": units.get(c, ""), "min": round(float(df[c].min()), 1), "mean": round(float(df[c].mean()), 1), "max": round(float(df[c].max()), 1)}
    t = df[TIME_COLUMN]
    return {"rows": int(len(df)), "duration_s": int(round((t.max() - t.min()).total_seconds())), "columns_understood": present,
            "columns_found_as": {PLAIN.get(c, c): safe_text(h, 40) for c, h in original.items() if c in df.columns and h != c},
            "checklist": [{"signal": PLAIN.get(c, c), "present": ok} for c, ok in present.items() if c != TIME_COLUMN],
            "example_values": sig}


def _looks_swapped(df: pd.DataFrame) -> bool:
    """Engine speed in the vehicle-speed column and the other way round: the 'speed' reaches rpm-like values while the 'rpm' never leaves speed-like ones."""
    sp, rp = df[SPEED].dropna(), df[RPM].dropna()
    return len(sp) > 30 and len(rp) > 30 and float(sp.quantile(0.95)) > 400 and float(rp.quantile(0.95)) < 260 and float(rp.quantile(0.95)) < float(sp.quantile(0.95))


def read_upload(data: bytes, mapping: dict | None = None, fuel_density: float | None = None) -> Ingested:
    """Parse, check and clean one uploaded file. Raises IngestError for anything that cannot become a report.
    `mapping` is a confirmed column mapping ({signal: {"column", "unit"}}, module 10); `fuel_density` (g/mL) lets a volume fuel rate be converted."""
    log: list[dict] = []
    problems: list[dict] = []
    # 1 file
    check_container(data)
    text = _decode(data, log)
    delim = _delimiter(text[:20000])
    n_lines = text.count("\n") + (0 if text.endswith("\n") else 1) - 1      # data rows, header excluded
    if n_lines > MAX_ROWS:
        raise IngestError("too_large", f"The file has {n_lines:,} rows; the limit is {MAX_ROWS:,} (about {MAX_ROWS // 3600} hours at one reading per second). "
                                       "Upload a shorter log or split it by trip.", {"rows": n_lines, "limit_rows": MAX_ROWS})
    if max((len(ln) for ln in text[:2_000_000].split("\n")), default=0) > MAX_LINE_CHARS:
        raise IngestError("not_csv", "A single line of this file is extremely long, so it is not a table of readings. Upload a CSV with one reading per row.")
    df, decimal_comma = _read_table(text, delim, log)
    if len(df) == 0:
        raise IngestError("too_few_rows", f"The file has column names but no readings; at least {MIN_ROWS} (one minute at one reading per second) are needed.",
                          {"rows": 0, "minimum": MIN_ROWS})
    if not any(_numeric(df[c].head(2000), decimal_comma).notna().mean() > 0.5 for c in df.columns):
        raise IngestError("not_csv", "The file has no columns of numbers. Upload a CSV log with one reading per row and numeric columns such as speed and engine speed.")
    # a header repeated inside the data (two logs pasted together)
    first = df.columns[0]
    rep = (df[first].str.strip() == str(first)).to_numpy()
    if rep.any():
        df = df[~rep].reset_index(drop=True)
        _log(log, f"{int(rep.sum())} repeated header row(s) in the middle of the file", int(rep.sum()), "removed")
    # 2 shape
    if len(df) < MIN_ROWS:
        raise IngestError("too_few_rows", f"The file has {len(df)} usable readings; at least {MIN_ROWS} (one minute at one reading per second) are needed.",
                          {"rows": int(len(df)), "minimum": MIN_ROWS})
    # 3 columns
    chosen = None
    settled: dict = {}
    if mapping:
        applied = M.apply(df, mapping, decimal_comma, fuel_density, safe_text)
        df, settled, chosen = applied.df, applied.original, applied.factors
        log.extend(applied.log)
        if applied.time_inferred:
            problems.append(_problem("time_inferred", "Your file has elapsed time but no date and time, so the report cannot show clock times or tell two days apart.",
                                     "Add a 'DateTime' column (for example 2022-01-31 08:15:02) if you want clock times."))
    df, original = _map_columns(df, log, settled)
    df = _need_time(df, log, problems)
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise IngestError("missing_columns", "Your file has no " + " or ".join(f"'{PLAIN[c]}' column ({c})" if c != TIME_COLUMN else f"'{TIME_COLUMN}' column" for c in missing)
                          + ". Add the missing columns with these exact names and upload again.",
                          {"missing": missing, "found": [safe_text(c) for c in list(df.columns)[:40]]})
    # 4 types, 5 time
    df = _convert_numbers(df, decimal_comma, original, log, problems)
    df = _parse_time(df, log)
    df = _drop_duplicates(df, log, problems)
    df = _unit_convert(df, original, log, problems, chosen)
    if _looks_swapped(df):
        raise IngestError("bad_numbers", f"The '{safe_text(original.get(SPEED, SPEED), 30)}' column holds values like engine speed (thousands) and the "
                                         f"'{safe_text(original.get(RPM, RPM), 30)}' column holds values like vehicle speed. The two columns look swapped. "
                                         "Choose the columns again, or fix the names and upload again.", {"swapped": True})
    df, median = _sampling(df, log, problems)
    slow = median > SAMPLING_OK[1]
    # 6 ranges, 7 gaps
    df = _ranges(df, log, problems)
    df = _fill_gaps(df, max_dt=(max(2, math.ceil(2 * median)) if slow else FILL_MAX_MISSING_S + 1), slow=slow, log=log, problems=problems)
    if len(df) < MIN_ROWS:
        raise IngestError("too_few_rows", f"After cleaning, the file has {len(df)} usable readings; at least {MIN_ROWS} are needed.", {"rows": int(len(df)), "minimum": MIN_ROWS})
    with np.errstate(over="ignore", invalid="ignore"):                  # a corrupted cell can be 1e300; its square is not a crash
        _movement(df, problems)
    return Ingested(raw=df.reset_index(drop=True), cleaning_log=log, problems=problems, preview=_preview(df, original))
