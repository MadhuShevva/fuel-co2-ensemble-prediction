"""M9 evaluation: the web app, measured in a real browser.

Usage: python evals/run_m9.py            (needs node 20+, the frontend's packages, Chrome, and the model bundles in Models/serving)
Gates (docs/stage2/m09-frontend.md), fixed before the first run:
  * component tests: every Vitest test passes (every screen renders its loading, empty, error and success states from fixtures).
  * end to end (Playwright, real Chrome, real API): sign in, add a vehicle, upload a log, see the report, click a moment, ask three questions,
    delete the report; a bad file is explained in words; one person cannot open another person's report. All pass.
  * accessibility: axe (WCAG 2.0/2.1 A and AA, contrast included) finds no serious or critical issue on every screen; the keyboard-only run passes.
  * responsive: no horizontal scroll at 360 px on every screen.
  * number integrity: every number on the report screen is found in the API payloads (a Vitest test).
  * down-sampling keeps the extremes (a Vitest test).
  * key scan: the production build contains no service-role key.
  * performance: Lighthouse, mobile profile, on /sample of the production build: median performance at least 85 and first contentful paint under 2 s.
    Measured on this machine's localhost, not on the free host: the report says so. If Lighthouse cannot be installed the gate is "not run", never "pass".
Not measured here: the usability study with five people (manual), real Supabase sign-in, and Lighthouse on the deployed host (M11).
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "frontend"
PERF_GATE, FCP_GATE_S, LIGHTHOUSE_RUNS = 85, 2.0, 3
LIGHTHOUSE_VERSION = "13.9.1"


def run(cmd: list[str], cwd: Path, env: dict | None = None, timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, env={**os.environ, **(env or {})}, capture_output=True, text=True, timeout=timeout)


def leaf_tests(suites: list[dict], prefix: str = "") -> list[dict]:
    """Flatten a Playwright JSON report to {file, title, status}."""
    out = []
    for s in suites:
        for spec in s.get("specs", []):
            status = "passed" if spec.get("ok") else "failed"
            out.append({"file": spec.get("file", s.get("file", "")), "title": spec["title"], "status": status})
        out += leaf_tests(s.get("suites", []))
    return out


def vitest() -> dict:
    out = Path(tempfile.mkdtemp()) / "vitest.json"
    p = run(["npx", "vitest", "run", "--reporter=json", f"--outputFile={out}"], WEB)
    if not out.exists():
        return {"ok": False, "error": (p.stdout + p.stderr)[-1500:]}
    j = json.loads(out.read_text())
    tests = [{"file": Path(f["name"]).name, "title": t["fullName"], "status": t["status"]} for f in j["testResults"] for t in f["assertionResults"]]
    by_file: dict[str, dict] = {}
    for t in tests:
        d = by_file.setdefault(t["file"], {"passed": 0, "failed": 0})
        d["passed" if t["status"] == "passed" else "failed"] += 1
    find = lambda needle: [t for t in tests if needle in t["title"].lower()]  # noqa: E731
    return {"ok": j["numFailedTests"] == 0, "total": j["numTotalTests"], "passed": j["numPassedTests"], "failed": j["numFailedTests"], "by_file": by_file,
            "number_integrity": [t["status"] for t in find("number integrity")], "downsampling": [t["status"] for t in tests if t["file"] == "downsample.test.ts"]}


def playwright() -> dict:
    out = Path(tempfile.mkdtemp()) / "pw.json"
    p = run(["npx", "playwright", "test", "--reporter=json"], WEB, env={"PLAYWRIGHT_JSON_OUTPUT_NAME": str(out)}, timeout=1200)
    if not out.exists():
        return {"ok": False, "error": (p.stdout + p.stderr)[-1500:]}
    j = json.loads(out.read_text())
    tests = leaf_tests(j["suites"])
    by_file: dict[str, dict] = {}
    for t in tests:
        d = by_file.setdefault(t["file"], {"passed": 0, "failed": 0})
        d["passed" if t["status"] == "passed" else "failed"] += 1
    return {"ok": all(t["status"] == "passed" for t in tests) and bool(tests), "total": len(tests), "passed": sum(t["status"] == "passed" for t in tests),
            "tests": tests, "by_file": by_file, "browser": "system Chrome (headless), 1 worker"}


def build() -> dict:
    p = run(["npm", "run", "build"], WEB)
    assets = sorted((WEB / "dist" / "assets").glob("*")) if (WEB / "dist" / "assets").exists() else []
    sizes = {a.name: {"bytes": a.stat().st_size, "gzip_bytes": len(gzip.compress(a.read_bytes()))} for a in assets}
    scan = run([sys.executable, str(ROOT / "scripts" / "check_no_service_key.py"), str(WEB / "dist")], ROOT)
    js = sum(v["gzip_bytes"] for k, v in sizes.items() if k.endswith(".js"))
    return {"build_ok": p.returncode == 0, "key_scan_ok": scan.returncode == 0, "key_scan_output": (scan.stdout + scan.stderr).strip()[-300:],
            "assets": sizes, "js_gzip_kb": round(js / 1024, 1)}


def lighthouse_dir() -> Path | None:
    """Lighthouse is a measuring tool, not a dependency of the app: install it beside the repo's node_modules, in a cache folder."""
    d = Path(os.environ.get("LIGHTHOUSE_DIR", Path(tempfile.gettempdir()) / "fuelprint-lighthouse"))
    if (d / "node_modules" / ".bin" / "lighthouse").exists():
        return d
    d.mkdir(parents=True, exist_ok=True)
    (d / "package.json").write_text('{"name":"lh","private":true}')
    p = run(["npm", "install", f"lighthouse@{LIGHTHOUSE_VERSION}"], d, timeout=600)
    return d if p.returncode == 0 and (d / "node_modules" / ".bin" / "lighthouse").exists() else None


def lighthouse() -> dict:
    chrome = next((c for c in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser") if Path(c).exists()), None)
    d = lighthouse_dir() if chrome else None
    if not d:
        return {"status": "not run", "reason": "Lighthouse or Chrome could not be installed here"}
    srv = subprocess.Popen(["npx", "vite", "preview", "--port", "4173", "--strictPort"], cwd=WEB, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(4)
        runs = []
        for i in range(LIGHTHOUSE_RUNS):
            out = Path(tempfile.mkdtemp()) / f"lh{i}.json"
            run([str(d / "node_modules" / ".bin" / "lighthouse"), "http://localhost:4173/sample", "--form-factor=mobile", "--only-categories=performance,accessibility,best-practices",
                 "--chrome-flags=--headless=new --no-sandbox", "--output=json", f"--output-path={out}", "--quiet"], WEB, env={"CHROME_PATH": chrome}, timeout=300)
            j = json.loads(out.read_text())
            a = j["audits"]
            runs.append({"performance": round(j["categories"]["performance"]["score"] * 100), "accessibility": round(j["categories"]["accessibility"]["score"] * 100),
                         "best_practices": round(j["categories"]["best-practices"]["score"] * 100), "fcp_s": round(a["first-contentful-paint"]["numericValue"] / 1000, 2),
                         "lcp_s": round(a["largest-contentful-paint"]["numericValue"] / 1000, 2), "tbt_ms": round(a["total-blocking-time"]["numericValue"]),
                         "cls": round(a["cumulative-layout-shift"]["numericValue"], 3)})
        return {"status": "measured", "version": LIGHTHOUSE_VERSION, "page": "/sample, production build served by vite preview on localhost (not the free host)",
                "profile": "mobile (Lighthouse default: 4x CPU slowdown, simulated slow 4G)", "runs": runs,
                "median_performance": statistics.median(r["performance"] for r in runs), "median_fcp_s": statistics.median(r["fcp_s"] for r in runs)}
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except subprocess.TimeoutExpired:
            srv.kill()


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "evals" / "results" / "m9.json"))
    ap.add_argument("--skip-lighthouse", action="store_true")
    a = ap.parse_args(argv)
    if not (WEB / "node_modules").exists():
        sys.exit("run `make web-install` first")
    if not (ROOT / "Models" / "serving").exists() or not list((ROOT / "Models" / "serving").rglob("*.joblib")):
        sys.exit("the browser tests need the serving model bundles in Models/serving (they are not in git; see Models/serving/MANIFEST)")
    res: dict = {"gates": {}}
    res["components"] = vitest()
    res["build"] = build()
    res["e2e"] = playwright()
    res["lighthouse"] = {"status": "not run", "reason": "skipped by flag"} if a.skip_lighthouse else lighthouse()
    pw = res["e2e"].get("by_file", {})
    file_ok = lambda name: bool(pw.get(name)) and pw[name]["failed"] == 0  # noqa: E731
    g = res["gates"]
    g["component_tests"] = res["components"]["ok"] and res["components"]["total"] >= 40
    g["end_to_end"] = file_ok("main-path.spec.ts")
    g["accessibility"] = file_ok("a11y.spec.ts")
    g["responsive_360"] = file_ok("responsive.spec.ts")
    ni = res["components"].get("number_integrity") or []
    g["number_integrity"] = bool(ni) and set(ni) == {"passed"}
    g["downsampling_keeps_extremes"] = bool(res["components"].get("downsampling")) and set(res["components"]["downsampling"]) == {"passed"}
    g["service_key_not_shipped"] = res["build"]["build_ok"] and res["build"]["key_scan_ok"]
    lh = res["lighthouse"]
    g["performance"] = (lh["median_performance"] >= PERF_GATE and lh["median_fcp_s"] < FCP_GATE_S) if lh["status"] == "measured" else None
    res["usability"] = {"status": "open: five people, manual", "task": "upload this file and tell me the worst finding, unaided, in under 5 minutes"}
    Path(a.out).write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    print(json.dumps({"gates": g, "components": [res["components"].get("passed"), res["components"].get("total")], "e2e": [res["e2e"].get("passed"), res["e2e"].get("total")],
                      "js_gzip_kb": res["build"]["js_gzip_kb"], "lighthouse": {k: lh.get(k) for k in ("status", "median_performance", "median_fcp_s")}}, indent=1))
    sys.exit(0 if all(v is True for v in g.values()) else 1)


if __name__ == "__main__":
    main()
