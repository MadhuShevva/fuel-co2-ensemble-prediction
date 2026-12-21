# Dataset

The notebooks expect **34 CSV files** (one per vehicle experiment) under `Dataset/Data/`, organised in one sub-folder per vehicle class:

```
Dataset/Data/
├── <vehicle_class_1>/<Make_Model_Year>_(<Month_Year>).csv
├── <vehicle_class_2>/...
└── ...
```

The file name (`<Make_Model_Year>_(...)`) is used to derive `vehicle_id`; the parent folder name is used as `vehicle_class`.

## Format

Each file is a 1 Hz driving log. Columns used by the notebooks include:

`DateTime`, `Latitude [deg]`, `Longitude [deg]`, `Altitude [m]`, `GPS Speed [km.h-1]`, `Vehicle Speed [km.h-1]`, `Engine Speed [rpm]`, `Acceleration [m.s-2]`, `Fuel Rate [l.h-1]`, `Fuel Rate1 [g.s-1]`, `Intake Air Temperature [c]`, `Mass Air Flow Rate [g.s-1]`, `Intake Manifold Absolute Pressure [kpa]`, `Barometric Pressure [kpa]`, `Temperature [c]`, `Phi`, `Slope [%]`, `CO2 Conc. [%]`, `CO2 Rate [g.s-1]`.

## Source

> **TODO:** add the dataset name, authors, licence and citation here before publishing.

## Notes

- The raw CSVs are **not** committed (see `.gitignore`) — download them and place them here.
- The notebooks also try `Dataset/Synthetic Data` and a `generate_synthetic_dataset` helper if `Dataset/Data` is empty. That helper module is not included in this repo.
