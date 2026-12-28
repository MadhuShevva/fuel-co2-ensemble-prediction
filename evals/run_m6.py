"""M6 evaluation: the API end to end on the held-out vehicles' files, idempotence, latency of a 60-minute log, and a load test.

Usage: PYTHONPATH=src:backend:evals python evals/run_m6.py --data-dir Dataset/Data
Gates (docs/stage2/m06-backend-api.md), fixed before the first run:
  * end to end: every held-out file becomes a CO2 and a fuel report, and the totals, trip counts and findings equal the library's result exactly
  * idempotence: the same file uploaded twice returns the same upload and the same reports, without a second analysis
  * latency: a 60-minute log goes from upload to `done` in under 30 s at p95 (this machine: 2 cores, no GPU)
  * load: 20 concurrent users against the public sample (a real uvicorn process) get no 5xx; the server's peak memory stays under 1 GB
Contract, isolation and limit gates are unit tests (tests/api); they run in `make test`. The two-real-users Supabase isolation gate belongs to M7.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from fuelco2 import data, diagnose, ingest
from fuelco2.serving import ServingModels
from fuelco2_api.app import create_app
from fuelco2_api.auth import DevVerifier
from fuelco2_api.sample import build_sample
from fuelco2_api.settings import Settings

H = {"Authorization": "Bearer dev:eval-user"}
MEMORY_GATE_MB = 1024
LATENCY_GATE_S = 30.0


def heldout_files(data_dir: str, sm: ServingModels) -> list[tuple[Path, str]]:
    held = set(sm.predictor("co2", "estimate").bundle["test_groups"])
    out = []
    for f in sorted(Path(data_dir).rglob("*.csv")):
        if data.vehicle_id_from_stem(f.stem) in held:
            out.append((f, f.parent.name))
    return out


def wait_done(client: TestClient, upload_id: str, timeout: float = 300.0) -> dict:
    t0 = time.perf_counter()
    while True:
        u = client.get(f"/api/v1/uploads/{upload_id}", headers=H).json()
        if u["status"] in ("done", "failed"):
            return u
        if time.perf_counter() - t0 > timeout:
            raise TimeoutError(upload_id)
        time.sleep(0.05)


def lib_facts(sm: ServingModels, raw: pd.DataFrame, vehicle_class: str, target: str) -> dict:
    return diagnose.analyze(sm.predictor(target, "estimate"), raw, vehicle_class, "uploaded_vehicle", with_lime=False).facts


def end_to_end(client, sm, files) -> dict:
    rows = []
    for f, cls in files:
        v = client.post("/api/v1/vehicles", json={"name": f.stem[:60], "vehicle_class": cls, "model_year": 2018}, headers=H).json()
        data_bytes = f.read_bytes()
        t0 = time.perf_counter()
        r = client.post(f"/api/v1/vehicles/{v['id']}/uploads", files={"file": (f.name, io.BytesIO(data_bytes), "text/csv")}, headers=H)
        u = wait_done(client, r.json()["upload_id"])
        seconds = time.perf_counter() - t0
        row = {"file": f.stem, "class": cls, "status": u["status"], "problems": [p["code"] for p in u["problems"]], "seconds": round(seconds, 2), "targets": {}}
        raw = ingest.read_upload(data_bytes).raw             # the library is given what the API analyses: the file as the validator (M8) cleaned it
        for rid in u["report_ids"]:
            rep = client.get(f"/api/v1/reports/{rid}", headers=H).json()
            want = lib_facts(sm, raw, cls, rep["target"])
            got = rep["facts"]
            gt, wt = got["trip_facts"], want["trip_facts"]
            row["targets"][rep["target"]] = {
                "estimated_g_api": gt["totals"]["estimated_g"], "estimated_g_library": wt["totals"]["estimated_g"],
                "totals_equal": gt["totals"] == wt["totals"], "trips_equal": gt["trips"] == wt["trips"],
                "findings_equal": got["findings"] == want["findings"], "n_trips": len(rep["trips"])}
        rows.append(row)
    ok = all(r["status"] == "done" and set(r["targets"]) == {"co2", "fuel"} and all(t["totals_equal"] and t["trips_equal"] and t["findings_equal"] for t in r["targets"].values()) for r in rows)
    return {"files": rows, "n_trips": sum(r["targets"]["co2"]["n_trips"] for r in rows if "co2" in r["targets"]), "gate_pass": bool(ok)}


def idempotence(client, files) -> dict:
    f, cls = files[0]
    v = client.post("/api/v1/vehicles", json={"name": "idempotence", "vehicle_class": cls, "model_year": 2018}, headers=H).json()
    b = f.read_bytes()
    first = client.post(f"/api/v1/vehicles/{v['id']}/uploads", files={"file": ("a.csv", io.BytesIO(b), "text/csv")}, headers=H)
    u1 = wait_done(client, first.json()["upload_id"])
    t0 = time.perf_counter()
    second = client.post(f"/api/v1/vehicles/{v['id']}/uploads", files={"file": ("renamed.csv", io.BytesIO(b), "text/csv")}, headers=H)
    dt = time.perf_counter() - t0
    u2 = second.json()
    n = len(client.get(f"/api/v1/vehicles/{v['id']}/reports", headers=H).json())
    ok = second.status_code == 200 and u2.get("reused") is True and u2["upload_id"] == u1["upload_id"] and u2["report_ids"] == u1["report_ids"] and n == len(u1["report_ids"])
    return {"second_status": second.status_code, "same_upload": u2["upload_id"] == u1["upload_id"], "same_reports": u2["report_ids"] == u1["report_ids"],
            "reports_stored": n, "second_upload_seconds": round(dt, 3), "gate_pass": bool(ok)}


def latency(client, files, minutes: int = 60, reps: int = 3) -> dict:
    runs = []
    for f, cls in files:
        df = pd.read_csv(f)
        if len(df) < minutes * 60 + reps * 100:
            continue
        v = client.post("/api/v1/vehicles", json={"name": "latency", "vehicle_class": cls, "model_year": 2018}, headers=H).json()
        for k in range(reps):
            sl = df.iloc[k * 100: k * 100 + minutes * 60]                    # different slices so no upload is a repeat of another
            t0 = time.perf_counter()
            r = client.post(f"/api/v1/vehicles/{v['id']}/uploads", files={"file": ("log.csv", io.BytesIO(sl.to_csv(index=False).encode()), "text/csv")}, headers=H)
            u = wait_done(client, r.json()["upload_id"])
            runs.append({"file": f.stem, "rows": len(sl), "status": u["status"], "seconds": round(time.perf_counter() - t0, 2)})
    secs = [r["seconds"] for r in runs if r["status"] == "done"]
    p95 = float(np.percentile(secs, 95)) if secs else None
    return {"runs": runs, "n": len(runs), "median_s": float(np.median(secs)) if secs else None, "p95_s": p95, "max_s": max(secs) if secs else None,
            "gate_pass": bool(secs) and len(secs) == len(runs) and p95 < LATENCY_GATE_S}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def load_test(sm, files, serving_dir: str, users: int = 20, rounds: int = 15) -> dict:
    f, cls = files[0]
    raw = pd.read_csv(f).iloc[:1800].drop(columns=[c for c in ("vehicle_class", "vehicle_id", "experiment_id") if c in pd.read_csv(f, nrows=1).columns])
    tmp = Path(tempfile.mkdtemp())
    build_sample(sm, raw, cls, tmp / "sample", with_lime=True)
    port = free_port()
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(["src", "backend"]), "AUTH_MODE": "dev", "ENVIRONMENT": "development", "FUELCO2_DATA_DIR": str(tmp / "data"),
           "FUELCO2_SAMPLE_DIR": str(tmp / "sample"), "FUELCO2_SERVING_DIR": serving_dir, "SAMPLE_CHAT_RATE_PER_HOUR": "100000", "LLM_PROVIDER": "none"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "fuelco2_api.app:app_factory", "--factory", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
                            env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}/api/v1"
    try:
        for _ in range(200):
            try:
                if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.25)
        rep = httpx.get(f"{base}/sample", timeout=30).json()
        trip = rep["trips"][0]
        codes, lat, lock = Counter(), [], threading.Lock()

        def user(i):
            with httpx.Client(timeout=60) as c:
                for r in range(rounds):
                    calls = [("GET", f"{base}/sample", None), ("GET", f"{base}/sample/series?downsample=10", None),
                             ("GET", f"{base}/sample/moment?trip_id={trip}&t={30 + 20 * ((i + r) % 20)}&lime=false", None),
                             ("POST", f"{base}/sample/chat", {"question": "How reliable is this analysis?"})]
                    for m, url, body in calls:
                        t0 = time.perf_counter()
                        resp = c.request(m, url, json=body)
                        with lock:
                            codes[resp.status_code] += 1
                            lat.append(time.perf_counter() - t0)

        t0 = time.perf_counter()
        threads = [threading.Thread(target=user, args=(i,)) for i in range(users)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        wall = time.perf_counter() - t0
        peak_kb = int([ln for ln in Path(f"/proc/{proc.pid}/status").read_text().splitlines() if ln.startswith("VmHWM")][0].split()[1])
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
    n = sum(codes.values())
    fivexx = sum(v for k, v in codes.items() if k >= 500)
    return {"users": users, "requests": n, "status_codes": {str(k): v for k, v in sorted(codes.items())}, "five_xx": fivexx, "wall_s": round(wall, 1),
            "latency_s": {"median": round(float(np.median(lat)), 3), "p95": round(float(np.percentile(lat, 95)), 3), "max": round(float(np.max(lat)), 3)},
            "server_peak_mb": round(peak_kb / 1024, 1), "gate_pass": bool(fivexx == 0 and n == users * rounds * 4 and peak_kb / 1024 < MEMORY_GATE_MB)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", required=True)
    ap.add_argument("--serving", default="Models/serving")
    ap.add_argument("--out", default="evals/results/m6.json")
    ap.add_argument("--skip-load", action="store_true")
    a = ap.parse_args(argv)

    sm = ServingModels(a.serving)
    files = heldout_files(a.data_dir, sm)
    tmp = Path(tempfile.mkdtemp())
    settings = Settings(data_dir=tmp / "data", sample_dir=tmp / "nosample", auth_mode="dev", sync_jobs=False, with_lime=True,
                        upload_rate_per_hour=10_000, chat_rate_per_hour=10_000)
    res = {"held_out_files": [f.stem for f, _ in files], "limits": {"latency_gate_s": LATENCY_GATE_S, "memory_gate_mb": MEMORY_GATE_MB}}
    with TestClient(create_app(settings, verifier=DevVerifier(), models=sm)) as client:
        res["end_to_end"] = end_to_end(client, sm, files)
        res["idempotence"] = idempotence(client, files)
        res["latency"] = latency(client, files)
    if not a.skip_load:
        res["load"] = load_test(sm, files, a.serving)
    res["gates"] = {"end_to_end_equals_library": res["end_to_end"]["gate_pass"], "idempotent": res["idempotence"]["gate_pass"],
                    "latency_60min_p95_under_30s": res["latency"]["gate_pass"], **({"load_no_5xx_and_memory": res["load"]["gate_pass"]} if "load" in res else {})}
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(res, indent=1))
    print(json.dumps({"gates": res["gates"], "latency": {k: res["latency"][k] for k in ("n", "median_s", "p95_s", "max_s")},
                      "load": res.get("load"), "trips": res["end_to_end"]["n_trips"]}, indent=1))


if __name__ == "__main__":
    main()
