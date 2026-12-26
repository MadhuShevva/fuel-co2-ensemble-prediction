"""Build the bundled sample report that /api/v1/sample serves without a sign-in. It is a normal report made by the normal pipeline,
cached as files, so a visitor can try the app before creating an account and the demo never depends on a free host's cold start."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from fuelco2.serving import ServingModels

from . import pipeline


def build_sample(models: ServingModels, raw: pd.DataFrame, vehicle_class: str, out_dir: str | Path, target: str = "co2", with_lime: bool = True) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    b = pipeline.build_report(models, raw, target, vehicle_class, with_lime)
    (out / "facts.json").write_text(json.dumps(b.facts, separators=(",", ":")))
    (out / "manifest.json").write_text(json.dumps({"target": target, "model_manifest": b.manifest, "vehicle_class": vehicle_class,
                                                    "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}, indent=1))
    np.savez_compressed(out / "series.npz", **b.series)
    np.savez_compressed(out / "features.npz", **b.features)
    return b.facts
