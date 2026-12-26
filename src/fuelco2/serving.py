"""Serving layer (Stage II, module M1): current-second estimate and 5-second-average forecast.

``ServingModels`` loads the small LightGBM bundles in ``Models/serving`` once, checks them against
``manifest.json`` (SHA-256), and returns tidy frames that always carry the "stays as now" baseline
next to the forecast, so the model is never shown alone.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from . import __version__, config as C
from .predict import Predictor

TASKS = {"estimate": "lgbm_vehicle_h0.joblib", "forecast": "lgbm_vehicle_h5_win.joblib"}
TARGET_DIRS = {"co2": "Co2", "fuel": "Fuel"}
MANIFEST = "manifest.json"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def write_manifest(root: str | Path) -> dict:
    """Describe every bundle under ``root`` (file, hash, task, held-out metrics) and save manifest.json."""
    root = Path(root)
    entries = []
    for target, folder in TARGET_DIRS.items():
        for task, fname in TASKS.items():
            p = root / folder / fname
            if not p.exists():
                continue
            b = Predictor.load(p).bundle
            entries.append({
                "file": f"{folder}/{fname}", "sha256": sha256(p), "target": target, "task": task,
                "horizon_s": int(b["horizon"]), "target_kind": b.get("target_kind", "point"),
                "n_features": len(b["feature_cols"]), "split": b.get("split"),
                "n_train": int(b.get("n_train", 0)), "n_test": int(b.get("n_test", 0)),
                "heldout_metrics": {k: float(v) for k, v in b.get("metrics", {}).items()},
                "long_context": bool(b.get("long_context", False)), "drop_geo": bool(b.get("drop_geo", False)),
                "package_version": b.get("package_version"), "size_bytes": p.stat().st_size,
            })
    manifest = {"created": date.today().isoformat(), "package_version": __version__, "bundles": entries}
    (root / MANIFEST).write_text(json.dumps(manifest, indent=2))
    return manifest


class ServingModels:
    def __init__(self, root: str | Path = "Models/serving", verify: bool = True):
        self.root = Path(root)
        self._pred: dict[tuple[str, str], Predictor] = {}
        self.manifest = json.loads((self.root / MANIFEST).read_text()) if (self.root / MANIFEST).exists() else None
        if verify:
            self.verify()

    # -- integrity ---------------------------------------------------------------------
    def verify(self) -> None:
        """Fail if a bundle on disk differs from the manifest (a changed bundle needs a new manifest)."""
        if self.manifest is None:
            raise FileNotFoundError(f"{self.root / MANIFEST} not found; run write_manifest() after training")
        for e in self.manifest["bundles"]:
            p = self.root / e["file"]
            if not p.exists():
                raise FileNotFoundError(p)
            if sha256(p) != e["sha256"]:
                raise ValueError(f"{e['file']} does not match the manifest (hash differs)")

    def _entry(self, target: str, task: str) -> dict:
        folder = TARGET_DIRS[target]
        for e in self.manifest["bundles"]:
            if e["file"] == f"{folder}/{TASKS[task]}":
                return e
        raise KeyError((target, task))

    def predictor(self, target: str, task: str) -> Predictor:
        if target not in TARGET_DIRS or task not in TASKS:
            raise ValueError(f"target must be one of {list(TARGET_DIRS)} and task one of {list(TASKS)}")
        key = (target, task)
        if key not in self._pred:
            self._pred[key] = Predictor.load(self.root / TARGET_DIRS[target] / TASKS[task])
        return self._pred[key]

    def version(self) -> dict:
        return {"package_version": __version__, "manifest_created": self.manifest["created"],
                "bundles": {e["file"]: e["sha256"][:12] for e in self.manifest["bundles"]}}

    def model_version(self, target: str, task: str) -> str:
        e = self._entry(target, task)
        return f"{target}-{task}-{e['sha256'][:8]}"

    # -- predictions -------------------------------------------------------------------
    def estimate(self, raw: pd.DataFrame, target: str, vehicle_class: str,
                 vehicle_id: str = "uploaded_vehicle") -> pd.DataFrame:
        """Rate in the current second, from the current signals."""
        pr = self.predictor(target, "estimate")
        out = pr.predict(raw, vehicle_class, vehicle_id)
        return pd.DataFrame({
            "trip_id": out["trip_id"], "timestamp": out["timestamp"],
            "estimate_gs": out["predicted"], "model_version": self.model_version(target, "estimate"),
        })

    def forecast(self, raw: pd.DataFrame, target: str, vehicle_class: str,
                 vehicle_id: str = "uploaded_vehicle") -> pd.DataFrame:
        """Mean rate over t+1..t+5, with the 'stays as now' baseline beside it.

        The baseline is the measured current rate when the log has it, otherwise the current estimate.
        """
        pr = self.predictor(target, "forecast")
        out = pr.predict(raw, vehicle_class, vehicle_id)
        h = pr.horizon
        res = pd.DataFrame({
            "trip_id": out["trip_id"], "timestamp": out["timestamp"],
            "window_start": out["timestamp"] + pd.Timedelta(seconds=1),
            "window_end": out["timestamp"] + pd.Timedelta(seconds=h),
            "forecast_gs": out["predicted"], "model_version": self.model_version(target, "forecast"),
        })
        col = C.TARGETS[target]
        if col in raw.columns and raw[col].notna().any():
            now = self._measured_now(raw, col, vehicle_class, vehicle_id, res)
            res["stays_as_now_gs"] = now
            res["baseline_source"] = "measured"
        else:
            est = self.estimate(raw, target, vehicle_class, vehicle_id)
            res = res.merge(est[["trip_id", "timestamp", "estimate_gs"]], on=["trip_id", "timestamp"], how="left")
            res = res.rename(columns={"estimate_gs": "stays_as_now_gs"})
            res["baseline_source"] = "estimated"
        return res

    def _measured_now(self, raw, col, vehicle_class, vehicle_id, res) -> np.ndarray:
        from . import data
        trips = data.prepare_upload_frame(raw, vehicle_class, vehicle_id)
        key = trips[["trip_id", "timestamp", col]].rename(columns={col: "_now"})
        merged = res[["trip_id", "timestamp"]].merge(key, on=["trip_id", "timestamp"], how="left")
        return np.clip(merged["_now"].to_numpy(dtype=float), 0, None)

    def reliability(self, target: str, task: str) -> dict:
        """Held-out accuracy stored with the bundle, with plain cautions."""
        e = self._entry(target, task)
        m = e["heldout_metrics"]
        cautions = ["Evaluated on unseen vehicles of the public dataset (27 vehicles, one region).",
                    "Only petrol vehicles of three classes were in training."]
        if task == "forecast":
            cautions.append("The forecast target is the 5-second average; it is not comparable with the current-second score.")
            cautions.append("A hybrid vehicle can be predicted better by 'stays as now' than by the model.")
        return {"target": target, "task": task, "split": e["split"], "n_train": e["n_train"], "n_test": e["n_test"],
                "r2": m.get("R2"), "mae": m.get("MAE"), "cautions": cautions}
