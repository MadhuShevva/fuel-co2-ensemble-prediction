"""Write a small synthetic OBD log for the browser tests (frontend/e2e). It is made from the same generator the API tests use, so no data file is committed.

usage: python scripts/make_e2e_log.py OUT.csv
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]
from api.helpers import csv_bytes  # noqa: E402

Path(sys.argv[1]).write_bytes(csv_bytes())
