"""Shared fixtures for the API tests: a real app over a temporary store, the real serving models, and a signed-token helper."""
import pytest
from fastapi.testclient import TestClient

from .helpers import COVERAGE, MODELS_PRESENT, SECRET, SERVING, bearer, needs_models      # noqa: F401
from fuelco2.serving import ServingModels                                 # noqa: E402
from fuelco2_api.app import create_app                                    # noqa: E402
from fuelco2_api.auth import JwtVerifier                                  # noqa: E402
from fuelco2_api.settings import Settings                                 # noqa: E402

@pytest.fixture(scope="session")
def models():
    if MODELS_PRESENT:
        return ServingModels(SERVING)
    pytest.skip("serving bundles (*.joblib, gitignored) are not present")


def instrument(c, app):
    """Record (method, route, outcome) of every call made through this client, for test_zz_coverage."""
    real = c.request

    def recording(method, url, *a, **kw):
        resp = real(method, url, *a, **kw)
        route = _route_of(app, method.upper(), str(url).split("?")[0])
        if route:
            COVERAGE.setdefault((method.upper(), route), set()).add("ok" if resp.status_code < 400 else "fail")
        return resp
    c.request = recording
    return c


def _route_of(app, method: str, path: str) -> str | None:
    for r in app.routes:
        if getattr(r, "methods", None) and method in r.methods and r.matches({"type": "http", "path": path, "method": method})[0].name == "FULL":
            return r.path
    return None


@pytest.fixture()
def settings(tmp_path):
    return Settings(data_dir=tmp_path / "data", sample_dir=tmp_path / "nosample", sync_jobs=True, with_lime=False, auth_mode="secret", jwt_secret=SECRET)


@pytest.fixture()
def client(settings, models):
    app = create_app(settings, verifier=JwtVerifier(SECRET, ["HS256"]), models=models, client=None)
    with TestClient(app, raise_server_exceptions=False) as c:
        instrument(c, app)
        yield c


@pytest.fixture()
def vehicle(client):
    r = client.post("/api/v1/vehicles", json={"name": "Test car", "vehicle_class": "Class I - ICEV"}, headers=bearer("alice"))
    assert r.status_code == 201, r.text
    return r.json()


