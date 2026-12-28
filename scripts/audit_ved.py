"""Coverage audit of the Vehicle Energy Dataset (VED) for the S3 external check.

No model is fitted here. It only counts which signals exist for which vehicles.
Usage: python scripts/audit_ved.py <folder with the weekly VED_*.csv files>
Data: https://github.com/gsoh/VED (Data/VED_DynamicData_Part1.7z, Part2.7z)
"""
import glob, sys
import pandas as pd

folder = sys.argv[1]
cols = ["VehId", "Trip", "Timestamp(ms)", "Vehicle Speed[km/h]", "MAF[g/sec]",
        "Engine RPM[RPM]", "Absolute Load[%]", "OAT[DegC]", "Fuel Rate[L/hr]"]
parts = []
for f in sorted(glob.glob(f"{folder}/*.csv")):
    d = pd.read_csv(f, usecols=cols, dtype="float64")
    d.columns = ["veh", "trip", "t_ms", "speed", "maf", "rpm", "load", "oat", "fuel"]
    parts.append(d)
D = pd.concat(parts, ignore_index=True)
print("rows", len(D), "vehicles", D.veh.nunique(), "trips", D[["veh", "trip"]].drop_duplicates().shape[0])
print("share of rows missing, by signal:\n", D.isna().mean().round(3).to_string())
dt = D.sort_values(["veh", "trip", "t_ms"]).groupby(["veh", "trip"]).t_ms.diff().dropna()
print("gap between rows (ms), 10/50/90 %:", dt.quantile([.1, .5, .9]).tolist())
F = D[D.fuel.notna()]
print("rows with a Fuel Rate value:", len(F), "in", F.veh.nunique(), "vehicles")
g = F.groupby("veh").agg(rows=("fuel", "size"), trips=("trip", "nunique"),
                         maf=("maf", lambda s: s.notna().mean()),
                         load=("load", lambda s: s.notna().mean()),
                         fuel_zero=("fuel", lambda s: (s == 0).mean()))
print(g.round(3).to_string())
print("rows with Fuel Rate and MAF both present:", int((D.fuel.notna() & D.maf.notna()).sum()))
