"""M8 evaluation: the upload front door against a corpus of damaged copies of real held-out trips, repair fidelity, fuzzing and speed.

Usage: PYTHONPATH=src:backend:evals python evals/run_m8.py --data-dir Dataset/Data
Gates (docs/stage2/m08-upload-and-validation.md), fixed before the first run:
  * corpus: on three real held-out vehicles, every damaged copy (45 kinds, 135 files) is refused with the intended code or repaired with the intended
    log entry and warnings, and nothing crashes. Refusal messages are sentences a driver can read (no codes, no trace-backs, under 600 characters).
  * repair fidelity: for the repairs that must not change the trip (decimal comma, tabs, BOM, Windows-1252, 5 Hz and 2 Hz averaged to 1 Hz, mph,
    unsorted rows, repeated header, duplicate rows, short gaps, common short headers), the CO2 total the model reports for the repaired file is within
    2 % of the total for the clean file. Slow logs (0.5 Hz, 0.2 Hz) and files with more than a tenth missing are measured and reported, not gated.
  * fuzzing: 1,000 random corruptions of a real trip: no exception except IngestError, each under 10 s.
  * throughput: a lean 200,000-row file is validated in under 5 s (median of 3). The 25 MB file limit is reached earlier for the full 24-column layout:
    that row count is reported, not hidden.
  * security: spreadsheet formulas are never echoed unescaped, text columns never travel into the result, a 25 MB file and a one-giant-line file are refused,
    and a file name is never used as a path (checked in tests/api).
Not measured here: message quality with five readers (manual; the sheet is written to evals/results/m8_message_sheet.md and the report says it is open).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "backend"), str(ROOT / "evals")]

from fuelco2 import corpus, diagnose, ingest                  # noqa: E402
from fuelco2.serving import ServingModels                      # noqa: E402
from run_m6 import heldout_files                               # noqa: E402

FIDELITY_GATE = 0.02
FUZZ_N, FUZZ_MAX_S = 1000, 10.0
THROUGHPUT_ROWS, THROUGHPUT_GATE_S = 200_000, 5.0
META = ("vehicle_class", "vehicle_id", "experiment_id")


def pick_bases(data_dir: str, sm: ServingModels, n: int = 3, seconds: int = 1500) -> list[dict]:
    out, seen = [], set()
    for f, cls in heldout_files(data_dir, sm):
        if "HEV" in cls:
            continue                                            # a hybrid's fuel is not what this module is about; M4 has its own note on it
        df = pd.read_csv(f)
        vid = f.stem.split("_(")[0]
        if len(df) < seconds or vid in seen:
            continue
        seen.add(vid)
        out.append({"name": f.stem, "class": cls, "frame": df.drop(columns=[c for c in META if c in df.columns]).iloc[:seconds].reset_index(drop=True)})
        if len(out) == n:
            break
    return out


def co2_total(sm: ServingModels, raw: pd.DataFrame, cls: str) -> float:
    return float(diagnose.analyze(sm.predictor("co2", "estimate"), raw, cls, "uploaded_vehicle", with_lime=False).facts["trip_facts"]["totals"]["estimated_g"])


def run_corpus(sm, bases) -> dict:
    rows, fidelity, crashes = [], [], []
    for b in bases:
        cases = corpus.generate(b["frame"])
        clean_raw = ingest.read_upload(corpus._csv(b["frame"].assign(DateTime=pd.to_datetime(b["frame"]["DateTime"])))).raw
        clean_g = co2_total(sm, clean_raw, b["class"])
        for c in cases:
            t0 = time.perf_counter()
            try:
                r = corpus.evaluate(c)
            except Exception as e:                                 # evaluate() lets only IngestError through ingest; anything else is a crash
                crashes.append({"base": b["name"], "case": c.name, "error": type(e).__name__})
                continue
            row = {"base": b["name"], "case": c.name, "group": c.group, "expected": c.outcome, "code": c.code, "got": r["got"], "got_code": r["got_code"],
                   "ok": r["ok"], "failures": r["failures"], "seconds": round(time.perf_counter() - t0, 3)}
            if r["result"] is not None:
                row["rows_out"] = int(len(r["result"].raw))
                row["warnings"] = sorted({p["code"] for p in r["result"].problems})
                if c.outcome == "repaired" and r["ok"]:
                    g = co2_total(sm, r["result"].raw, b["class"])
                    rel = abs(g - clean_g) / clean_g
                    fidelity.append({"base": b["name"], "case": c.name, "clean_g": round(clean_g, 1), "repaired_g": round(g, 1), "rel_error": round(rel, 5), "gated": bool(c.fidelity)})
            rows.append(row)
    return {"rows": rows, "fidelity": fidelity, "crashes": crashes}


def run_fuzz(base_frame: pd.DataFrame) -> dict:
    small = corpus._csv(base_frame.assign(DateTime=pd.to_datetime(base_frame["DateTime"])))
    rng = np.random.RandomState(20261226)
    outcomes, unhandled, slowest, secs = {}, [], 0.0, []
    for i in range(FUZZ_N):
        data = corpus.corrupt(small, rng)
        t0 = time.perf_counter()
        try:
            r = ingest.read_upload(data)
            key = "repaired" if r.problems or r.cleaning_log else "clean"
        except ingest.IngestError as e:
            key = e.code if e.code in ingest.CODES else "UNKNOWN_CODE"
        except Exception as e:
            key = "UNHANDLED"
            unhandled.append({"i": i, "error": type(e).__name__})
        dt = time.perf_counter() - t0
        secs.append(dt)
        slowest = max(slowest, dt)
        outcomes[key] = outcomes.get(key, 0) + 1
    return {"n": FUZZ_N, "outcomes": outcomes, "unhandled": unhandled, "max_s": round(slowest, 3), "median_s": round(float(np.median(secs)), 4),
            "gate_pass": not unhandled and slowest < FUZZ_MAX_S and "UNKNOWN_CODE" not in outcomes}


def run_throughput(base_frame: pd.DataFrame) -> dict:
    cols = ["DateTime", ingest.SPEED, ingest.RPM, "Mass Air Flow Rate [g.s-1]", "Intake Manifold Absolute Pressure [kpa]", "Intake Air Temperature [c]"]
    n = THROUGHPUT_ROWS
    big = pd.concat([base_frame[cols]] * (n // len(base_frame) + 1)).iloc[:n].reset_index(drop=True)
    big["DateTime"] = (pd.Timestamp("2022-01-01") + pd.to_timedelta(np.arange(n), unit="s")).strftime("%Y-%m-%d %H:%M:%S")
    data = big.to_csv(index=False).encode()
    times = []
    for _ in range(3):
        t0 = time.perf_counter()
        r = ingest.read_upload(data)
        times.append(time.perf_counter() - t0)
    full_row = len(base_frame.to_csv(index=False).encode()) / len(base_frame)
    return {"rows": n, "megabytes": round(len(data) / 1e6, 1), "seconds": [round(t, 3) for t in times], "median_s": round(float(np.median(times)), 3), "rows_read": int(len(r.raw)),
            "full_layout_bytes_per_row": round(full_row), "full_layout_rows_in_25_MB": int(ingest.MAX_BYTES // full_row),
            "gate_pass": float(np.median(times)) < THROUGHPUT_GATE_S and len(r.raw) == n}


def message_sheet(base_frame: pd.DataFrame, path: Path) -> int:
    msgs = []
    for c in corpus.generate(base_frame):
        if c.outcome != "refused":
            continue
        try:
            ingest.read_upload(c.data)
        except ingest.IngestError as e:
            msgs.append((c.name, e.code, e.message))
    lines = ["# M8 message check (manual, open)", "",
             "Give five readers who are not engineers the situation and the message and ask: *I know what to do next* (1 = no idea, 5 = completely clear). "
             "Gate: mean at least 4. Record each score and who read it; do not change a message and re-score the same readers.", "",
             "| # | Situation (the file) | Code | Message shown to the user | R1 | R2 | R3 | R4 | R5 |", "|---|---|---|---|---|---|---|---|---|"]
    for i, (n, code, m) in enumerate(msgs, 1):
        lines.append(f"| {i} | {n.replace('_', ' ')} | `{code}` | {m} |  |  |  |  |  |")
    lines += ["", "Mean over all readers and messages: ____  (open until filled in)", ""]
    path.write_text("\n".join(lines), encoding="utf-8")
    return len(msgs)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--serving", default="Models/serving")
    ap.add_argument("--out", default="evals/results/m8.json")
    a = ap.parse_args(argv)
    sm = ServingModels(a.serving)
    bases = pick_bases(a.data_dir, sm)
    assert len(bases) == 3, "need three non-hybrid held-out files of at least 1500 s"
    res: dict = {"bases": [{"name": b["name"], "class": b["class"], "rows": len(b["frame"])} for b in bases], "gates": {}}

    c = run_corpus(sm, bases)
    rows = c["rows"]
    res["corpus"] = {"n_files": len(rows), "n_kinds": len({r["case"] for r in rows}), "failed": [r for r in rows if not r["ok"]], "crashes": c["crashes"],
                     "refused": sum(r["got"] == "refused" for r in rows), "repaired": sum(r["got"] == "repaired" for r in rows),
                     "by_group": {g: {"files": sum(r["group"] == g for r in rows), "ok": sum(r["group"] == g and r["ok"] for r in rows)} for g in sorted({r["group"] for r in rows})},
                     "slowest_s": max(r["seconds"] for r in rows), "rows": rows}
    res["gates"]["corpus"] = not res["corpus"]["failed"] and not c["crashes"] and len(rows) >= 120
    gated = [f for f in c["fidelity"] if f["gated"]]
    res["fidelity"] = {"gate": FIDELITY_GATE, "gated": gated, "measured_only": [f for f in c["fidelity"] if not f["gated"]],
                       "worst_gated": max((f["rel_error"] for f in gated), default=None)}
    res["gates"]["repair_fidelity"] = bool(gated) and res["fidelity"]["worst_gated"] <= FIDELITY_GATE and len(gated) >= 30
    res["fuzz"] = run_fuzz(bases[0]["frame"])
    res["gates"]["fuzzing"] = res["fuzz"]["gate_pass"]
    res["throughput"] = run_throughput(bases[0]["frame"])
    res["gates"]["throughput"] = res["throughput"]["gate_pass"]
    sec = {r["case"]: r for r in rows if r["base"] == bases[0]["name"]}
    res["security"] = {"formula_in_a_column_name": sec["formula_in_a_column_name"]["ok"], "larger_than_25_MB": sec["larger_than_25_MB"]["ok"],
                       "one_giant_line": sec["one_giant_line"]["ok"], "zip_archive": sec["zip_archive"]["ok"], "null_bytes": sec["null_bytes"]["ok"],
                       "file_name_is_never_a_path": "checked by tests/api/test_upload.py::test_a_file_name_is_never_used_as_a_path"}
    res["gates"]["security"] = all(v is True for v in res["security"].values() if isinstance(v, bool))
    n = message_sheet(bases[0]["frame"], ROOT / "evals" / "results" / "m8_message_sheet.md")
    res["message_quality"] = {"status": "open: manual reading with five non-engineers", "messages_on_the_sheet": n, "sheet": "evals/results/m8_message_sheet.md"}
    Path(a.out).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    print(json.dumps({"gates": res["gates"], "corpus_failed": len(res["corpus"]["failed"]), "worst_fidelity": res["fidelity"]["worst_gated"], "fuzz": res["fuzz"]["outcomes"],
                      "throughput_median_s": res["throughput"]["median_s"]}, indent=1))
    sys.exit(0 if all(res["gates"].values()) else 1)


if __name__ == "__main__":
    main()
