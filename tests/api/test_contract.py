"""The HTTP contract: which paths need a sign-in, the one error shape, plain messages, vehicle CRUD, and the committed OpenAPI file."""
import json
from pathlib import Path

import pytest

from fuelco2_api.app import API, create_app
from fuelco2_api.errors import STATUS

from .helpers import bearer

PUBLIC = {"/api/v1/health", "/api/v1/sample", "/api/v1/sample/series", "/api/v1/sample/moment", "/api/v1/sample/chat"}


def _routes(client):
    out = []
    for r in client.app.routes:
        if r.path.startswith(API) and getattr(r, "methods", None):
            for m in r.methods - {"HEAD", "OPTIONS"}:
                out.append((m, r.path))
    return sorted(out)


def test_every_endpoint_requires_auth_except_health_and_sample(client):
    checked = 0
    for method, path in _routes(client):
        if path in PUBLIC:
            continue
        url = path.replace("{vid}", "v").replace("{rid}", "r").replace("{upload_id}", "u")
        r = client.request(method, url, params={"trip_id": "t", "t": 1, "vehicle_id": "v", "report_ids": "r"})
        assert r.status_code == 401, (method, path, r.status_code)
        assert r.json()["error"]["code"] == "unauthorised"
        checked += 1
    assert checked >= 14


def test_health_and_sample_need_no_sign_in(client):
    assert client.get("/api/v1/health").json()["status"] == "ok"
    assert client.get("/api/v1/sample").status_code == 404           # not installed in this fixture: still no 401
    assert client.get("/api/v1/sample").json()["error"]["code"] == "not_found"


def test_errors_have_one_shape_and_plain_messages(client):
    for r in (client.get("/api/v1/vehicles"), client.get("/api/v1/nothing-here"), client.post("/api/v1/vehicles", json={}, headers=bearer("a"))):
        e = r.json()["error"]
        assert set(e) == {"code", "message", "details"} and e["code"] in STATUS
        assert len(e["message"]) > 10 and "Traceback" not in e["message"] and "Exception" not in e["message"] and "/" not in e["message"].replace("and/or", "")


def test_a_server_bug_is_reported_without_a_stack_trace(client, monkeypatch):
    from fuelco2_api import app as appmod

    def boom(*a, **k):
        raise RuntimeError("secret internal path /srv/x")
    monkeypatch.setattr(appmod, "_vehicle_out", boom)
    r = client.post("/api/v1/vehicles", json={"name": "x", "vehicle_class": "Class II"}, headers=bearer("a"))
    assert r.status_code == 500 and r.json()["error"]["code"] == "internal" and "/srv" not in r.text


def test_vehicle_crud(client):
    h = bearer("alice")
    v = client.post("/api/v1/vehicles", json={"name": "Fiesta", "vehicle_class": "Class I - ICEV", "model_year": 2015}, headers=h)
    assert v.status_code == 201
    vid = v.json()["id"]
    assert [x["name"] for x in client.get("/api/v1/vehicles", headers=h).json()] == ["Fiesta"]
    p = client.patch(f"/api/v1/vehicles/{vid}", json={"name": "Fiesta ST", "keep_raw_days": 7}, headers=h).json()
    assert p["name"] == "Fiesta ST" and p["keep_raw_days"] == 7 and p["vehicle_class"] == "Class I - ICEV"
    assert client.delete(f"/api/v1/vehicles/{vid}", headers=h).status_code == 204
    assert client.get("/api/v1/vehicles", headers=h).json() == []
    assert client.delete(f"/api/v1/vehicles/{vid}", headers=h).status_code == 404


def test_vehicle_class_must_be_one_the_models_know(client):
    r = client.post("/api/v1/vehicles", json={"name": "Truck", "vehicle_class": "Class IV"}, headers=bearer("a"))
    assert r.status_code == 422 and r.json()["error"]["code"] == "unsupported_vehicle_class"
    assert "Class I - ICEV" in r.json()["error"]["message"]
    r = client.patch("/api/v1/vehicles/zzz", json={"vehicle_class": "Class IV"}, headers=bearer("a"))
    assert r.json()["error"]["code"] == "unsupported_vehicle_class"


def test_vehicle_warnings_name_what_the_models_have_not_seen(client):
    h = bearer("a")
    diesel = client.post("/api/v1/vehicles", json={"name": "d", "vehicle_class": "Class II", "fuel_type": "diesel"}, headers=h).json()
    hybrid = client.post("/api/v1/vehicles", json={"name": "h", "vehicle_class": "Class I - HEV"}, headers=h).json()
    assert any("petrol" in w for w in diesel["warnings"]) and any("hybrid" in w.lower() for w in hybrid["warnings"])


def test_field_limits(client):
    h = bearer("a")
    for body in ({"name": "", "vehicle_class": "Class II"}, {"name": "x" * 81, "vehicle_class": "Class II"}, {"name": "x", "vehicle_class": "Class II", "keep_raw_days": 31},
                 {"name": "x", "vehicle_class": "Class II", "model_year": 1800}):
        assert client.post("/api/v1/vehicles", json=body, headers=h).status_code == 422
    assert client.post("/api/v1/vehicles", json={"name": "x", "vehicle_class": "Class II", "fuel_type": "steam"}, headers=h).json()["error"]["code"] == "invalid_request"


def test_vehicle_cap(client, settings):
    settings.max_vehicles_per_user = 2
    h = bearer("a")
    for _ in range(2):
        assert client.post("/api/v1/vehicles", json={"name": "x", "vehicle_class": "Class II"}, headers=h).status_code == 201
    assert client.post("/api/v1/vehicles", json={"name": "x", "vehicle_class": "Class II"}, headers=h).status_code == 429


def test_openapi_file_matches_the_app(client):
    """The committed schema is what the frontend client is generated from; a route change without regenerating it fails here."""
    committed = Path(__file__).resolve().parents[2] / "backend" / "openapi.json"
    assert committed.exists(), "run: python scripts/export_openapi.py"
    assert json.loads(committed.read_text()) == client.app.openapi(), "backend/openapi.json is stale: run python scripts/export_openapi.py"
