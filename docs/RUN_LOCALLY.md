# Run the app on your own computer

Everything runs on your machine. Nothing is uploaded anywhere. Sign-in is a development sign-in (any name works) and is switched off in a production build, so this is for trying and developing only.

## One time

You need Python 3.10 to 3.12 and Node 20 or newer (on a Mac: `brew install node libomp`).

```bash
git clone https://github.com/MadhuShevva/fuel-co2-ensemble-prediction.git
cd fuel-co2-ensemble-prediction
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[explain,stage2]"
```

The trained model files (`Models/serving/`) are not in git because they are large. Copy that folder from the computer where you trained them, next to `Models/serving/manifest.json`, which is in git. The script stops with a clear message if they are missing.

## Every time

```bash
source .venv/bin/activate
make local          # same as: bash scripts/run_local.sh
```

Open **http://localhost:5173**. Ctrl+C stops everything. Your vehicles and reports are kept in `.local-data/` (delete that folder to start fresh).

## What to try, in order

1. **Try the sample** on the first page: a finished report, no sign-in. Open the chart, click a moment, and ask the chat a question about the trip.
2. **Sign in** (development sign-in), **add a vehicle**. Either pick your car from the lists (make, model, fuel, model year) or start from a driving log and say which car it came from. The type of vehicle and the fuel matter: they choose the trained model, the peer group and the fuel density. The model year is required but is only shown and used to label your cars; it does not change the estimate.
3. **Upload a log.** Use a file from the public dataset, or any CSV that has time, vehicle speed and engine speed plus the other signals the model reads.
4. **Upload a log from another app** with different column names. The column-matching screen opens; check the table, choose units, confirm. Tick the saved choice next time and it skips the screen.
5. Open the **report**, compare two trips on **Compare**, and try **Account** (export and delete).

## What to expect, honestly

* The served model reads 15 signals. A log with only time, speed and engine speed is matched but then refused, with a list of what is missing. A smaller model for such logs is on the roadmap, not built.
* The chat answers only from the report. It uses the rule-based answerer unless you set a hosted-model key in your own shell; no key is needed to try it.
* If a port is busy: `lsof -i :8000` and `lsof -i :5173` show what holds it.
* Developer commands: `make api` and `make web-dev` in two terminals instead of `make local`; `make web-test`, `python -m pytest -q`.
