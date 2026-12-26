"""Upload to report: validation, analysis, models, explanations, diagnosis, with the library doing every calculation.

Nothing here computes a number the library does not. The pipeline stores what the library returns (facts, per-second series,
the per-second feature matrix needed to explain a clicked moment) and moves an upload through `queued → validating → analysing → done|failed`.
A failed run stores problems and never a half report.
"""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import numpy as np
import pandas as pd

from fuelco2 import config as C
from fuelco2 import diagnose, explain, ingest
from fuelco2 import mapping as colmap
from fuelco2.serving import ServingModels

from .settings import Settings
from .store import Store

SPEED = "Vehicle Speed [km.h-1]"
TARGETS = ("co2", "fuel")


class JobTooSlow(Exception):
    pass


@dataclass
class ReportBundle:
    target: str
    facts: dict
    series: dict
    features: dict
    manifest: dict


def _text(a) -> np.ndarray:
    """A fixed-width unicode array: object arrays would need pickle to load, and the store refuses pickle."""
    return np.asarray([str(x) for x in a], dtype="U")


def _deadline_check(deadline: float | None, stage: str) -> None:
    if deadline is not None and time.monotonic() > deadline:
        raise JobTooSlow(stage)


def profile_check(models: ServingModels, raw: pd.DataFrame) -> list[str]:
    """Signals the CO₂ model needs and the file lacks (the checklist shown to the user)."""
    return models.predictor("co2", "estimate").missing_columns(raw)


def build_report(models: ServingModels, raw: pd.DataFrame, target: str, vehicle_class: str, with_lime: bool = True,
                 deadline: float | None = None) -> ReportBundle:
    est = models.predictor(target, "estimate")
    rep = diagnose.analyze(est, raw, vehicle_class, "uploaded_vehicle", with_lime=with_lime)
    _deadline_check(deadline, "analysis")
    fc = models.forecast(raw, target, vehicle_class, "uploaded_vehicle")
    feats = rep.feats.merge(fc[["trip_id", "timestamp", "forecast_gs", "stays_as_now_gs", "baseline_source"]], on=["trip_id", "timestamp"], how="left")
    col = C.TARGETS[target]
    measured = feats[col].to_numpy(float) if col in feats.columns else np.full(len(feats), np.nan)
    series = {
        "trip_id": _text(feats["trip_id"]), "elapsed": feats["elapsed"].to_numpy(float),
        "estimate": feats["pred"].to_numpy(float), "forecast": feats["forecast_gs"].to_numpy(float),
        "stays_as_now": feats["stays_as_now_gs"].to_numpy(float), "measured": measured,
        "speed": feats[SPEED].to_numpy(float) if SPEED in feats.columns else np.full(len(feats), np.nan),
        "baseline_source": np.array(str(feats["baseline_source"].iloc[0]) if len(feats) else "estimated"),
    }
    cols = est.feature_cols
    features = {
        "trip_id": _text(rep.feats["trip_id"]), "elapsed": rep.feats["elapsed"].to_numpy(float),
        "pred": rep.feats["pred"].to_numpy(float), "X": rep.feats[cols].to_numpy(float), "cols": _text(cols),
        "base": np.array(float(rep.base)), "time": _text(rep.feats["timestamp"].dt.strftime("%H:%M:%S")),
    }
    manifest = {"estimate": models.model_version(target, "estimate"), "forecast": models.model_version(target, "forecast"),
                "package_version": models.version()["package_version"]}
    return ReportBundle(target, rep.facts, series, features, manifest)


def moment(models: ServingModels, target: str, features: dict, trip_id: str, t: float, with_lime: bool, k: int = 5) -> dict:
    """The M3 payload for one clicked second, rebuilt from the stored feature matrix (exact SHAP of one row takes milliseconds)."""
    sel = np.flatnonzero(features["trip_id"] == trip_id)
    if sel.size == 0:
        raise KeyError(trip_id)
    i = sel[int(np.argmin(np.abs(features["elapsed"][sel] - t)))]
    est = models.predictor(target, "estimate")
    cols = [str(c) for c in features["cols"]]
    x = features["X"][i]
    contrib, base = explain.contributions(est.model, x[None, :])
    bg = est.bundle.get("background")
    bg = bg if bg is not None else features["X"]
    out = explain.moment_payload(est.model, contrib[0], x, cols, float(features["base"]), float(features["pred"][i]), background=bg, with_lime=with_lime, k=k)
    out.update({"trip_id": trip_id, "elapsed_s": round(float(features["elapsed"][i]), 2), "time": str(features["time"][i])})
    return out


def downsample(series: dict, trip_id: str, k: int) -> dict:
    """Mean over blocks of k seconds (k=1 returns every second). NaN-aware, so a measured gap stays a gap."""
    sel = series["trip_id"] == trip_id
    out = {}
    for name in ("elapsed", "estimate", "forecast", "stays_as_now", "measured", "speed"):
        a = series[name][sel]
        if k > 1 and len(a):
            n = len(a) // k * k
            head = a[:n].reshape(-1, k)
            with np.errstate(all="ignore"):
                m = np.nanmean(head, axis=1) if n else np.array([])
            tail = a[n:]
            if len(tail):
                m = np.append(m, np.nanmean(tail) if np.isfinite(tail).any() else np.nan)
            a = m
        out[name] = [None if not np.isfinite(v) else round(float(v), 4) for v in a]
    out["time"] = out.pop("elapsed")
    return out


def trip_ids(series: dict) -> list[str]:
    seen: dict[str, None] = {}
    for t in series["trip_id"]:
        seen.setdefault(str(t), None)
    return list(seen)


def run_upload(store: Store, models: ServingModels, settings: Settings, owner: str, upload_id: str) -> None:
    """The background job. Never raises: every outcome is written to the upload row."""
    up = store.get_upload(owner, upload_id)
    if up is None:
        return
    vehicle = store.get_vehicle(owner, up["vehicle_id"])
    deadline = time.monotonic() + settings.job_timeout_s

    def fail(code: str, message: str, **extra):
        store.update_upload(owner, upload_id, status="failed", problems=[{"code": code, "severity": "error", "message": message, **extra}])

    try:
        if vehicle is None:
            return fail("not_found", "The vehicle for this upload no longer exists.")
        store.update_upload(owner, upload_id, status="validating")
        data = store.read_upload_bytes(owner, upload_id)
        if data is None:
            return fail("internal", "The uploaded file is no longer available. Please upload it again.")
        mp = None
        if up.get("mapping_id"):
            saved = store.get_mapping(owner, up["mapping_id"])
            if saved is None:
                return fail("not_found", "The column choice saved for this upload no longer exists. Choose the columns again and upload the file again.")
            mp = saved["mapping"]
        ing = ingest.read_upload(data, mapping=mp, fuel_density=colmap.FUEL_DENSITY_G_PER_ML.get(vehicle.get("fuel_type", "petrol"), 0.745))
        missing = profile_check(models, ing.raw)
        if missing:
            raise ingest.IngestError("missing_columns", "Your file has no column for: " + ", ".join(missing[:8]) + (" and more" if len(missing) > 8 else "")
                                     + ". Choose them in the column step, or add them with these exact names, and upload again.", {"missing": missing})
        _deadline_check(deadline, "validation")
        store.update_upload(owner, upload_id, status="analysing", rows=int(len(ing.raw)), preview=ing.preview, cleaning_log=ing.cleaning_log)
        problems = list(ing.problems)
        bundles = []
        for target in TARGETS:
            if target == "fuel" and any(models.predictor("fuel", task).missing_columns(ing.raw) for task in ("estimate", "forecast")):
                problems.append({"code": "no_fuel_report", "severity": "warning",
                                 "message": "No fuel report was made because the file has no fuel-rate column (Fuel Rate1 [g.s-1]). The CO2 report is complete."})
                continue
            bundles.append(build_report(models, ing.raw, target, vehicle["vehicle_class"], settings.with_lime, deadline))
            _deadline_check(deadline, f"{target} report")
        ids = [store.add_report(owner, up["vehicle_id"], upload_id, b.target, b.manifest, b.facts, b.series, b.features)["id"] for b in bundles]   # stored only when every report is built
        store.update_upload(owner, upload_id, status="done", report_ids=ids, problems=problems)
    except ingest.IngestError as e:
        fail(e.code, e.message, **({"details": e.details} if e.details else {}))
    except JobTooSlow:
        fail("internal", "The analysis took too long and was stopped. Try a shorter log.")
    except Exception:                                      # a bug or a model problem must never leave the upload 'analysing'
        fail("internal", "We could not analyse this file. If it is a normal log, please tell us so we can fix it.")
    finally:
        if vehicle is None or int(vehicle.get("keep_raw_days", 0)) == 0:
            store.drop_upload_bytes(owner, upload_id)


class Jobs:
    """One worker: a report takes seconds of CPU and memory, and the free hosts have little of either."""

    def __init__(self, sync: bool = False):
        self.sync = sync
        self.pool = None if sync else ThreadPoolExecutor(max_workers=1, thread_name_prefix="reports")

    def submit(self, fn, *args) -> None:
        if self.sync:
            fn(*args)
        else:
            self.pool.submit(fn, *args)

    def shutdown(self) -> None:
        if self.pool:
            self.pool.shutdown(wait=False, cancel_futures=True)
