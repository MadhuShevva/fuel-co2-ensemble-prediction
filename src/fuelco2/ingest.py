"""Front door for a user's driving log: bytes in, a raw telemetry table or a plain-language refusal out.

This is the part of module 8 that the API (module 6) needs from day one: file-level limits, delimiter, encoding and decimal-comma
handling, required columns and the sampling-rate check. Repairs beyond that (resampling, range and gap reports, the 40-file
corpus) belong to module 8 and plug in after `read_upload`. Every refusal carries a stable `code` (the API contract) and a
message written for a driver, not an engineer.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import config as C

MAX_BYTES = 25 * 1024 * 1024
MAX_ROWS = 200_000
MIN_ROWS = 60
SAMPLING_OK = (0.9, 1.1)                    # median seconds between readings accepted as 1 Hz

TIME_COLUMN = "DateTime"
REQUIRED = [TIME_COLUMN] + C.INFERENCE_REQUIRED
_BINARY_MAGIC = (b"PK\x03\x04", b"\x89PNG", b"\xff\xd8\xff", b"%PDF", b"\x1f\x8b", b"GIF8", b"\x7fELF", b"MZ")
_DELIMS = [",", ";", "\t"]

CODES = ("unauthorised", "not_found", "too_large", "not_csv", "missing_columns", "bad_sampling_rate", "too_few_rows",
         "unsupported_vehicle_class", "rate_limited", "internal", "invalid_request")

FRIENDLY = {c: c.replace("Vehicle Speed [km.h-1]", "vehicle speed").replace("Engine Speed [rpm]", "engine speed") for c in REQUIRED}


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


def _problem(code: str, message: str, severity: str = "warning", **extra) -> dict:
    return {"code": code, "severity": severity, "message": message, **extra}


def _decode(data: bytes, log: list[dict]) -> str:
    try:
        text = data.decode("utf-8-sig")
        if data.startswith(b"\xef\xbb\xbf"):
            log.append({"what": "removed a byte-order mark from the start of the file", "rows": 0, "how": "decoded as UTF-8 with BOM"})
        return text
    except UnicodeDecodeError:
        log.append({"what": "the file is not UTF-8; read as Windows-1252", "rows": 0, "how": "re-decoded the bytes"})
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


def read_upload(data: bytes) -> Ingested:
    """Parse and check one uploaded file. Raises IngestError for anything that cannot become a report."""
    log: list[dict] = []
    problems: list[dict] = []
    check_container(data)
    text = _decode(data, log)
    delim = _delimiter(text[:20000])
    n_lines = text.count("\n") + (0 if text.endswith("\n") else 1) - 1      # data rows, header excluded
    if n_lines > MAX_ROWS:
        raise IngestError("too_large", f"The file has {n_lines:,} rows; the limit is {MAX_ROWS:,} (about {MAX_ROWS // 3600} hours at one reading per second). "
                                       "Upload a shorter log or split it by trip.", {"rows": n_lines, "limit_rows": MAX_ROWS})
    if delim != ",":
        log.append({"what": f"the columns are separated by {'semicolons' if delim == ';' else 'tabs'}", "rows": 0, "how": "read with that separator"})
    decimal = "."
    if delim != "," and re.search(r"\d,\d", text[:20000]):
        decimal = ","
        log.append({"what": "numbers use a decimal comma", "rows": 0, "how": "converted to decimal points"})
    try:
        df = pd.read_csv(io.StringIO(text), sep=delim, decimal=decimal, engine="python" if delim == "\t" else "c", on_bad_lines="skip")
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeError, ValueError) as exc:
        raise IngestError("not_csv", "The file could not be read as a table. Check that the first row holds the column names and that "
                                     "every row has the same number of columns.", {"reason": type(exc).__name__}) from None
    df.columns = [str(c).strip() for c in df.columns]
    if df.duplicated().sum():
        pass                                                 # duplicates are dropped by cleaning, and counted by module 8's report
    if not any(pd.to_numeric(df[c], errors="coerce").notna().mean() > 0.5 for c in df.columns):
        raise IngestError("not_csv", "The file has no columns of numbers. Upload a CSV log with one reading per row and numeric columns such as speed and engine speed.")
    if len(df) < MIN_ROWS:
        raise IngestError("too_few_rows", f"The file has {len(df)} usable readings; at least {MIN_ROWS} (one minute at one reading per second) are needed.",
                          {"rows": int(len(df)), "minimum": MIN_ROWS})
    missing = [c for c in REQUIRED if c not in df.columns]
    if missing:
        raise IngestError("missing_columns", "Your file has no " + " or ".join(f"'{FRIENDLY[c]}' column ({c})" if c != TIME_COLUMN else f"'{TIME_COLUMN}' column" for c in missing)
                          + ". Add the missing columns with these exact names and upload again.", {"missing": missing, "found": list(df.columns)[:40]})
    t = pd.to_datetime(df[TIME_COLUMN], errors="coerce")
    if t.notna().mean() < 0.9:
        raise IngestError("missing_columns", f"The '{TIME_COLUMN}' column could not be read as dates and times (for example 2022-01-31 08:15:02).",
                          {"missing": [TIME_COLUMN]})
    dt = t.dropna().sort_values().diff().dt.total_seconds().dropna()
    dt = dt[dt > 0]
    median = float(dt.median()) if len(dt) else float("nan")
    if not (SAMPLING_OK[0] <= median <= SAMPLING_OK[1]):
        raise IngestError("bad_sampling_rate", f"Your file records a reading every {median:.2g} seconds. This analysis needs one reading per second "
                                               f"(between {SAMPLING_OK[0]} and {SAMPLING_OK[1]} seconds apart).", {"median_interval_s": None if np.isnan(median) else round(median, 3)})
    preview = {"rows": int(len(df)), "duration_s": int(round((t.max() - t.min()).total_seconds())) if t.notna().any() else None,
               "columns_understood": {c: c in df.columns for c in C.INPUT_SIGNALS + [C.FUEL_HISTORY_SIGNAL]}}
    return Ingested(raw=df, cleaning_log=log, problems=problems, preview=preview)
