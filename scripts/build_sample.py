"""Build backend/sample/ (the public sample report) from a short excerpt of one public-dataset trip.

Usage: PYTHONPATH=src:backend python scripts/build_sample.py --data-dir Dataset/Data
The excerpt is the first 25 minutes of a held-out vehicle's trip (a vehicle the served models never trained on), so the sample is an honest example.
Source: IMaTS-McGill public dataset (github.com/IMaTS-McGill/Vehicle-CO2-emissions); confirm its licence terms before a public deployment.
"""
import argparse
import json
from pathlib import Path

import pandas as pd

from fuelco2.serving import ServingModels
from fuelco2_api.sample import build_sample

ap = argparse.ArgumentParser()
ap.add_argument("--data-dir", required=True)
ap.add_argument("--serving", default="Models/serving")
ap.add_argument("--file", default="Class I - ICEV/Chevrolet_Malibu_2019_(October_2019).csv")
ap.add_argument("--seconds", type=int, default=1500)
ap.add_argument("--out", default="backend/sample")
a = ap.parse_args()

raw = pd.read_csv(Path(a.data_dir) / a.file).iloc[: a.seconds]
cls = Path(a.file).parent.name
facts = build_sample(ServingModels(a.serving), raw, cls, a.out, with_lime=True)
m = Path(a.out) / "manifest.json"
meta = json.loads(m.read_text())
meta["source"] = {"dataset": "IMaTS-McGill Vehicle-CO2-emissions (public)", "excerpt": f"first {a.seconds} s of a held-out vehicle's trip"}
m.write_text(json.dumps(meta, indent=1))
print("sample:", facts["headline"], "->", a.out)
