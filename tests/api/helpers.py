"""Helpers shared by the API tests (kept out of conftest so tests can import them)."""
import io
import sys
import time
from pathlib import Path

import jwt
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from conftest import make_experiment                                     # noqa: E402  (tests/conftest.py: the tiny synthetic trip)
from fuelco2 import config as C                                           # noqa: E402

COVERAGE: dict = {}                                                         # (method, route) -> {"ok", "fail"}, filled by the client fixture
SECRET = "test-secret-with-at-least-32-bytes-in-it!!"
SERVING = Path(__file__).resolve().parents[2] / "Models" / "serving"
MODELS_PRESENT = (SERVING / "Co2").exists() and any((SERVING / "Co2").glob("*.joblib"))
needs_models = pytest.mark.skipif(not MODELS_PRESENT, reason="serving bundles (*.joblib, gitignored) are not present")


def token(user: str, exp_in: int = 3600, secret: str = SECRET, aud: str = "authenticated") -> str:
    return jwt.encode({"sub": user, "aud": aud, "exp": int(time.time()) + exp_in}, secret, algorithm="HS256")


def bearer(user: str, **kw) -> dict:
    return {"Authorization": f"Bearer {token(user, **kw)}"}


def csv_bytes(seconds: int = 400, seed: int = 0, sep: str = ",", decimal: str = ".", cols: list[str] | None = None, bom: bool = False) -> bytes:
    df = make_experiment("A", C.VEHICLE_CLASSES[1], seconds=seconds, seed=seed)
    df = df.drop(columns=["vehicle_class", "vehicle_id", "experiment_id"])
    if cols is not None:
        df = df[cols]
    s = df.to_csv(index=False, sep=sep, decimal=decimal)
    return (("\ufeff" if bom else "") + s).encode("utf-8")




def upload(client, vid, data: bytes, user="alice", name="trip.csv"):
    return client.post(f"/api/v1/vehicles/{vid}/uploads", files={"file": (name, io.BytesIO(data), "text/csv")}, headers=bearer(user))
