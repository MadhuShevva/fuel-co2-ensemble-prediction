#!/usr/bin/env python3
"""Smoke test for a running deployment (after every deploy, and in CI against the container).

Usage:  python scripts/smoke.py http://localhost:8000
        SMOKE_TOKEN=<a bearer token> python scripts/smoke.py https://your.host --log trip.csv

Without a token it checks everything that needs no sign-in (health, the web page, the public sample, that private routes refuse strangers).
With a token it also makes a throw-away vehicle, uploads the log if --log is given, waits for the report, fetches it and deletes everything it made.
Exits 0 when every step passed, 1 otherwise. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
import uuid

failures: list[str] = []


def call(base: str, method: str, path: str, token: str | None = None, body: bytes | None = None, ctype: str | None = None, timeout: float = 60):
    req = urllib.request.Request(base + path, data=body, method=method)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if ctype:
        req.add_header("Content-Type", ctype)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read()


def check(name: str, ok: bool, detail: str = "") -> bool:
    print(f"  {'ok  ' if ok else 'FAIL'} {name}" + (f"  ({detail})" if detail and not ok else ""))
    if not ok:
        failures.append(name)
    return ok


def multipart(filename: str, data: bytes) -> tuple[bytes, str]:
    b = uuid.uuid4().hex
    head = f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\nContent-Type: text/csv\r\n\r\n'.encode()
    return head + data + f"\r\n--{b}--\r\n".encode(), f"multipart/form-data; boundary={b}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("base")
    ap.add_argument("--log", help="a driving-log CSV to upload (needs SMOKE_TOKEN)")
    ap.add_argument("--wait", type=float, default=300, help="seconds to wait for the first request (free hosts sleep)")
    a = ap.parse_args()
    base, token = a.base.rstrip("/"), os.environ.get("SMOKE_TOKEN")

    print(f"smoke test of {base}")
    t0 = time.time()
    while True:                                                           # a sleeping free host needs up to ~30 s for the first answer
        try:
            st, hd, body = call(base, "GET", "/api/v1/health", timeout=40)
            break
        except OSError as e:
            if time.time() - t0 > a.wait:
                check("the server answers", False, str(e))
                return 1
            time.sleep(3)
    first = time.time() - t0
    h = json.loads(body) if st == 200 else {}
    check("health answers 200 and the database is reachable", st == 200 and h.get("status") == "ok" and h.get("database") == "ok", body[:200].decode(errors="replace"))
    check("health lists the model bundles", bool(h.get("models")))
    check("health never carries a key", not any(k.lower().endswith("key") for k in h))
    check("answers to the API are never cached", "no-store" in hd.get("Cache-Control", hd.get("cache-control", "")))
    print(f"  first request after start: {first:.1f} s")

    st, hd, body = call(base, "GET", "/")
    check("the web app is served at /", st == 200 and b"<div id=\"root\">" in body, f"status {st}")
    st, hd, body = call(base, "GET", "/vehicles")
    check("a screen address returns the app, not a 404", st == 200 and b"<div id=\"root\">" in body, f"status {st}")

    st, hd, body = call(base, "GET", "/api/v1/sample")
    sample = json.loads(body) if st == 200 else {}
    check("the public sample report is there", st == 200 and bool(sample), f"status {st}")
    t1 = time.time()
    for _ in range(5):
        call(base, "GET", "/api/v1/sample")
    check("the sample answers quickly", (time.time() - t1) / 5 < 1.0, f"{(time.time() - t1) / 5:.2f} s each")

    st, _, _ = call(base, "GET", "/api/v1/vehicles")
    check("private routes refuse a stranger (401)", st == 401, f"status {st}")
    st, _, body = call(base, "GET", "/api/v1/nothing-here")
    check("an unknown API path is a JSON error", st == 404 and b"error" in body and b"<html" not in body.lower(), f"status {st}")

    if token:
        st, _, body = call(base, "POST", "/api/v1/vehicles", token, json.dumps({"name": "smoke test", "vehicle_class": "Class I - ICEV", "model_year": 2018}).encode(), "application/json")
        ok = check("a signed-in user can add a vehicle", st == 201, f"status {st} {body[:150]!r}")
        vid = json.loads(body).get("id") if ok else None
        try:
            if vid and a.log:
                data = open(a.log, "rb").read()
                mp, ct = multipart("smoke.csv", data)
                st, _, body = call(base, "POST", f"/api/v1/vehicles/{vid}/uploads", token, mp, ct, timeout=120)
                ok = check("the log is accepted", st in (200, 202), f"status {st} {body[:200]!r}")
                uid = json.loads(body).get("upload_id") if ok else None
                done = None
                for _ in range(120):
                    if not uid:
                        break
                    st, _, body = call(base, "GET", f"/api/v1/uploads/{uid}", token)
                    done = json.loads(body)
                    if done.get("status") in ("done", "failed"):
                        break
                    time.sleep(2)
                check("the analysis finishes", bool(done) and done.get("status") == "done", json.dumps(done)[:200] if done else "")
                st, _, body = call(base, "GET", f"/api/v1/vehicles/{vid}/reports", token)
                reports = json.loads(body) if st == 200 else []
                check("a report exists for the vehicle", len(reports) >= 1, f"status {st}")
                if reports:
                    st, _, body = call(base, "GET", f"/api/v1/reports/{reports[0]['id']}", token)
                    check("the report can be fetched", st == 200, f"status {st}")
                    st, _, _ = call(base, "DELETE", f"/api/v1/reports/{reports[0]['id']}", token)
                    check("the report can be deleted", st == 204, f"status {st}")
            elif vid:
                print("  (no --log given: upload step skipped)")
        finally:
            if vid:
                st, _, _ = call(base, "DELETE", f"/api/v1/vehicles/{vid}", token)
                check("the throw-away vehicle is deleted", st == 204, f"status {st}")
    else:
        print("  (no SMOKE_TOKEN: signed-in steps skipped)")

    print("\nFAILED: " + ", ".join(failures) if failures else "\nall steps passed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
