"""Write a small synthetic OBD log for the browser tests (frontend/e2e). It is made from the same generator the API tests use, so no data file is committed.

usage: python scripts/make_e2e_log.py OUT.csv [TORQUE_OUT.csv]

The optional second file is the same trip written the way the Torque Android app writes a log (its own header names, mph, the
Device Time format and "-" for missing values), so the browser can test the column-matching screen.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from api.helpers import csv_bytes  # noqa: E402

Path(sys.argv[1]).write_bytes(csv_bytes())

if len(sys.argv) > 2:
    import io
    import pandas as pd
    df = pd.read_csv(io.BytesIO(csv_bytes()))
    t = pd.to_datetime(df["DateTime"])
    kpa_to_psi = 1 / 6.894757
    out = pd.DataFrame({
        "GPS Time": t.dt.strftime("%a %b %d %H:%M:%S GMT%z %Y"),
        "Device Time": t.dt.strftime("%d-%b-%Y %H:%M:%S.000"),
        "Longitude": df["Longitude [deg]"], "Latitude": df["Latitude [deg]"],
        "GPS Altitude(m)": df["Altitude [m]"],
        "GPS Speed (Meters/second)": (df["GPS Speed [km.h-1]"] / 3.6).round(3),
        "Speed (OBD)(mph)": (df["Vehicle Speed [km.h-1]"] / 1.609344).round(2),
        "Engine RPM(rpm)": df["Engine Speed [rpm]"].round(0),
        "Acceleration (m/s2)": df["Acceleration [m.s-2]"],
        "Intake Air Temp(\u00b0F)": (df["Intake Air Temperature [c]"] * 9 / 5 + 32).round(1),
        "Mass Air Flow Rate(g/s)": df["Mass Air Flow Rate [g.s-1]"],
        "Intake Manifold Pressure(psi)": (df["Intake Manifold Absolute Pressure [kpa]"] * kpa_to_psi).round(3),
        "Barometric pressure (from vehicle)(psi)": (df["Barometric Pressure [kpa]"] * kpa_to_psi).round(3),
        "Ambient air temp(\u00b0F)": (df["Ambient Air Temperature [c]"] * 9 / 5 + 32).round(1),
        "Engine Coolant Temperature(\u00b0F)": (df["Temperature [c]"] * 9 / 5 + 32).round(1),
        "Air Fuel Ratio(Commanded)(phi)": df["Phi"],
        "Road Slope(%)": df["Slope [%]"],
        "Trip Distance(miles)": "-",
    })
    Path(sys.argv[2]).write_text(out.to_csv(index=False), encoding="utf-8")
