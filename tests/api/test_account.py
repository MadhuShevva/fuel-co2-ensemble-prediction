"""Profile and account endpoints: who am I, rename me, delete everything of mine (and the sign-in account itself when Supabase is configured)."""

from fuelco2_api import app as app_module

from .helpers import bearer, csv_bytes, needs_models, upload

A, B = bearer("alice"), bearer("bob")


def test_me_shows_the_signed_in_user_and_can_be_renamed(client):
    r = client.get("/api/v1/me", headers=A)
    assert r.status_code == 200 and r.json()["id"] == "alice" and r.json()["display_name"] == ""
    r = client.patch("/api/v1/me", json={"display_name": "  Asha K  "}, headers=A)
    assert r.status_code == 200 and r.json()["display_name"] == "Asha K"
    assert client.get("/api/v1/me", headers=A).json()["display_name"] == "Asha K"
    assert client.get("/api/v1/me", headers=B).json()["display_name"] == ""


def test_a_name_that_is_too_long_is_refused_with_a_plain_message(client):
    r = client.patch("/api/v1/me", json={"display_name": "x" * 81}, headers=A)
    assert r.status_code == 422 and r.json()["error"]["message"]


def test_me_needs_a_token(client):
    assert client.get("/api/v1/me").status_code == 401
    assert client.patch("/api/v1/me", json={"display_name": "x"}).status_code == 401


def test_deleting_an_account_removes_vehicles_and_gives_a_receipt(client):
    client.post("/api/v1/vehicles", json={"name": "car", "vehicle_class": "Class II", "model_year": 2018}, headers=A)
    client.post("/api/v1/vehicles", json={"name": "other", "vehicle_class": "Class II", "model_year": 2018}, headers=B)
    client.patch("/api/v1/me", json={"display_name": "Asha"}, headers=A)
    r = client.delete("/api/v1/account", headers=A)
    assert r.status_code == 200 and r.json()["deleted"]["vehicles"] == 1 and "sign_in_account_deleted" not in r.json()
    assert client.get("/api/v1/vehicles", headers=A).json() == [] and len(client.get("/api/v1/vehicles", headers=B).json()) == 1
    assert client.get("/api/v1/me", headers=A).json()["display_name"] == ""


@needs_models
def test_account_deletion_removes_reports_and_files(client, vehicle):
    r = upload(client, vehicle["id"], csv_bytes(seed=40))
    rid = client.get(f"/api/v1/uploads/{r.json()['upload_id']}", headers=A).json()["report_ids"][0]
    receipt = client.delete("/api/v1/account", headers=A).json()["deleted"]
    assert receipt["reports"] >= 1 and receipt["uploads"] == 1
    assert client.get(f"/api/v1/reports/{rid}", headers=A).status_code == 404


def test_the_sign_in_account_is_removed_too_when_supabase_is_configured(client, settings, monkeypatch):
    calls = []
    monkeypatch.setattr(app_module, "delete_auth_user", lambda url, key, uid: calls.append((url, key, uid)) or True)
    settings.supabase_url, settings.supabase_service_key = "https://proj.supabase.test", "svc"
    r = client.delete("/api/v1/account", headers=A)
    assert r.json()["sign_in_account_deleted"] is True and calls == [("https://proj.supabase.test", "svc", "alice")]


def test_if_the_sign_in_account_cannot_be_removed_the_data_is_still_gone_and_the_user_is_told(client, settings, monkeypatch):
    client.post("/api/v1/vehicles", json={"name": "car", "vehicle_class": "Class II", "model_year": 2018}, headers=A)

    def boom(*a):
        raise RuntimeError("down")
    monkeypatch.setattr(app_module, "delete_auth_user", boom)
    settings.supabase_url, settings.supabase_service_key = "https://proj.supabase.test", "svc"
    r = client.delete("/api/v1/account", headers=A)
    assert r.status_code == 200 and r.json()["sign_in_account_deleted"] is False and "try again" in r.json()["note"]
    assert client.get("/api/v1/vehicles", headers=A).json() == []
