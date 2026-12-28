"""Shared fixtures for the API tests: a real app over a temporary store, the real serving models, and a signed-token helper."""
import os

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
def store(settings, tmp_path):
    """The local store, or with FUELCO2_TEST_STORE=postgres a PostgresStore on a throwaway server (`make test-pg`): the same API tests, a different store."""
    if os.environ.get("FUELCO2_TEST_STORE") != "postgres":
        yield None
        return
    cluster = request_cluster()
    name = cluster.new_db()
    from pgcluster import store_for_tests
    s = store_for_tests(cluster.dsn(name), tmp_path / "blobs")
    yield s
    s.close()
    cluster.drop_db(name)


_CLUSTER = []


def request_cluster():
    if not _CLUSTER:
        from pgcluster import Cluster
        c = Cluster()
        if not c.available:
            pytest.skip("no PostgreSQL available for FUELCO2_TEST_STORE=postgres")
        c.start()
        _CLUSTER.append(c)
    return _CLUSTER[0]


def pytest_sessionfinish(session, exitstatus):
    for c in _CLUSTER:
        c.stop()


@pytest.fixture()
def stored_files(settings, store):
    """files(owner, kind) -> the stored files of one user in the local store folder or in the Postgres store's blob folder; kind is 'uploads' or 'reports'."""
    def files(owner: str, kind: str) -> list:
        if store is None:
            return list((settings.data_dir / "files" / owner / kind).glob("*"))
        from fuelco2_api.pgstore import owner_uuid
        return list((store.blobs.root / kind / str(owner_uuid(owner))).glob("*"))
    return files


@pytest.fixture()
def client(settings, models, store):
    app = create_app(settings, verifier=JwtVerifier(SECRET, ["HS256"]), store=store, models=models, client=None)
    with TestClient(app, raise_server_exceptions=False) as c:
        instrument(c, app)
        yield c


@pytest.fixture()
def vehicle(client):
    r = client.post("/api/v1/vehicles", json={"name": "Test car", "vehicle_class": "Class I - ICEV", "model_year": 2018}, headers=bearer("alice"))
    assert r.status_code == 201, r.text
    return r.json()


