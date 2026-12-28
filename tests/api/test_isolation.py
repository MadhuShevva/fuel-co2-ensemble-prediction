"""User A must never read, change or delete user B's data, and must not be able to tell that it exists: always 404, never 403, never data."""
import pytest

from .helpers import bearer, csv_bytes, needs_models, upload

pytestmark = needs_models
A, B = bearer("alice"), bearer("bob")


@pytest.fixture()
def world(client):
    """Alice has a vehicle, an upload with two reports and a chat; Bob has nothing of hers."""
    v = client.post("/api/v1/vehicles", json={"name": "Alice's car", "vehicle_class": "Class I - ICEV", "model_year": 2018}, headers=A).json()
    r = upload(client, v["id"], csv_bytes(seed=30))
    u = client.get(f"/api/v1/uploads/{r.json()['upload_id']}", headers=A).json()
    rid = u["report_ids"][0]
    trip = client.get(f"/api/v1/reports/{rid}", headers=A).json()["trips"][0]
    client.post("/api/v1/chat", json={"report_id": rid, "question": "Why was my CO2 high?"}, headers=A)
    return {"vid": v["id"], "uid": u["upload_id"], "rid": rid, "trip": trip}


def test_the_owner_can_see_everything(client, world):
    for path in (f"/api/v1/reports/{world['rid']}", f"/api/v1/reports/{world['rid']}/series", f"/api/v1/reports/{world['rid']}/chat",
                 f"/api/v1/uploads/{world['uid']}", f"/api/v1/vehicles/{world['vid']}/reports"):
        assert client.get(path, headers=A).status_code == 200, path


def test_cross_user_access_returns_404(client, world):
    rid, vid, uid, trip = world["rid"], world["vid"], world["uid"], world["trip"]
    gets = [f"/api/v1/reports/{rid}", f"/api/v1/reports/{rid}/series", f"/api/v1/reports/{rid}/moment?trip_id={trip}&t=50", f"/api/v1/reports/{rid}/chat",
            f"/api/v1/uploads/{uid}", f"/api/v1/vehicles/{vid}/reports", f"/api/v1/compare?vehicle_id={vid}&report_ids={rid}"]
    for path in gets:
        r = client.get(path, headers=B)
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found", path
        assert "Alice" not in r.text and rid not in r.text
    assert client.post("/api/v1/chat", json={"report_id": rid, "question": "hi"}, headers=B).status_code == 404
    assert client.post(f"/api/v1/vehicles/{vid}/uploads", files={"file": ("x.csv", csv_bytes(seed=31))}, headers=B).status_code == 404
    assert client.patch(f"/api/v1/vehicles/{vid}", json={"name": "mine now"}, headers=B).status_code == 404
    assert client.delete(f"/api/v1/reports/{rid}", headers=B).status_code == 404
    assert client.delete(f"/api/v1/vehicles/{vid}", headers=B).status_code == 404


def test_404_is_the_same_for_missing_and_foreign_ids(client, world):
    foreign = client.get(f"/api/v1/reports/{world['rid']}", headers=B)
    missing = client.get("/api/v1/reports/" + "0" * 32, headers=B)
    assert foreign.status_code == missing.status_code == 404 and foreign.json() == missing.json()


def test_after_the_attack_the_owners_data_is_intact(client, world):
    client.delete(f"/api/v1/reports/{world['rid']}", headers=B)
    client.delete(f"/api/v1/vehicles/{world['vid']}", headers=B)
    client.patch(f"/api/v1/vehicles/{world['vid']}", json={"name": "hijacked"}, headers=B)
    assert client.get(f"/api/v1/reports/{world['rid']}", headers=A).status_code == 200
    assert client.get("/api/v1/vehicles", headers=A).json()[0]["name"] == "Alice's car"


def test_same_file_by_two_users_gives_two_independent_reports(client, world):
    v = client.post("/api/v1/vehicles", json={"name": "Bob's car", "vehicle_class": "Class I - ICEV", "model_year": 2018}, headers=B).json()
    r = upload(client, v["id"], csv_bytes(seed=30), user="bob")
    assert r.status_code == 202 and r.json()["upload_id"] != world["uid"]                 # Alice's identical file is not reused for Bob
    ub = client.get(f"/api/v1/uploads/{r.json()['upload_id']}", headers=B).json()
    assert set(ub["report_ids"]).isdisjoint({world["rid"]})


def test_compare_lists_reports_of_one_vehicle(client, world):
    r2 = upload(client, world["vid"], csv_bytes(seed=33))
    rid2 = client.get(f"/api/v1/uploads/{r2.json()['upload_id']}", headers=A).json()["report_ids"][0]
    out = client.get(f"/api/v1/compare?vehicle_id={world['vid']}&report_ids={world['rid']},{rid2}", headers=A).json()
    assert [o["id"] for o in out] == [world["rid"], rid2] and all(o["totals"]["g_per_km"] > 0 for o in out)


def test_vehicle_lists_are_per_user(client, world):
    assert client.get("/api/v1/vehicles", headers=B).json() == []


def test_report_of_another_vehicle_cannot_be_compared_under_mine(client, world):
    mine = client.post("/api/v1/vehicles", json={"name": "Second", "vehicle_class": "Class II", "model_year": 2018}, headers=A).json()
    r = client.get(f"/api/v1/compare?vehicle_id={mine['id']}&report_ids={world['rid']}", headers=A)
    assert r.status_code == 404


def test_account_deletion_removes_every_row_and_file(client, world, stored_files):
    assert stored_files("alice", "reports")
    r = client.delete("/api/v1/account", headers=A)
    assert {k: r.json()["deleted"][k] for k in ("vehicles", "uploads", "reports", "messages")} == {"vehicles": 1, "uploads": 1, "reports": 2, "messages": 2}
    assert stored_files("alice", "reports") == [] and stored_files("alice", "uploads") == []
    assert client.get("/api/v1/vehicles", headers=A).json() == []
    assert client.get(f"/api/v1/reports/{world['rid']}", headers=A).status_code == 404


def test_account_deletion_leaves_other_users_alone(client, world):
    v = client.post("/api/v1/vehicles", json={"name": "Bob's", "vehicle_class": "Class II", "model_year": 2018}, headers=B).json()
    client.delete("/api/v1/account", headers=A)
    assert [x["id"] for x in client.get("/api/v1/vehicles", headers=B).json()] == [v["id"]]
