"""Module 10 over HTTP: suggestions, saved mappings, an upload read through a mapping, and everything that keeps a mapping private and value-free."""
import io

import pandas as pd

from fuelco2 import ingest

from .helpers import bearer, csv_bytes, needs_models, upload

pytestmark = needs_models
API = "/api/v1"
H = lambda u="alice": bearer(u)                                       # noqa: E731
SPEED, RPM, TIME = ingest.SPEED, ingest.RPM, ingest.TIME_COLUMN


def odd_file() -> tuple[bytes, dict]:
    """A real-shaped trip whose columns have other names and units: speed in mph, pressure in psi, time under another name."""
    df = pd.read_csv(io.BytesIO(csv_bytes()))
    odd = df.rename(columns={SPEED: "Speed (OBD)(mph)", RPM: "Engine RPM(rpm)", TIME: "Device Time", "Intake Manifold Absolute Pressure [kpa]": "Intake Manifold Pressure(psi)"})
    odd["Speed (OBD)(mph)"] = odd["Speed (OBD)(mph)"] / 1.609344
    odd["Intake Manifold Pressure(psi)"] = odd["Intake Manifold Pressure(psi)"] / 6.894757
    mp = {"time": {"column": "Device Time", "unit": "datetime"}, "speed": {"column": "Speed (OBD)(mph)", "unit": "mph"}, "rpm": {"column": "Engine RPM(rpm)", "unit": "rpm"},
          "map": {"column": "Intake Manifold Pressure(psi)", "unit": "psi"}}
    return odd.to_csv(index=False).encode(), mp


def save(client, vehicle, mp, user="alice", name="My OBD app"):
    return client.post(f"{API}/mappings", json={"vehicle_id": vehicle["id"], "name": name, "mapping": mp}, headers=H(user))


def done(client, r, user="alice"):
    assert r.status_code in (200, 202), r.text
    return client.get(f"{API}/uploads/{r.json()['upload_id']}", headers=H(user)).json()


def test_suggest_reads_the_header_and_the_first_rows(client):
    data, _ = odd_file()
    df = pd.read_csv(io.BytesIO(data), dtype=str)
    r = client.post(f"{API}/mappings/suggest", json={"columns": list(df.columns), "sample_rows": df.head(50).values.tolist()}, headers=H())
    assert r.status_code == 200
    got = {s["signal"]: s for s in r.json()["suggestions"]}
    assert got["speed"]["column"] == "Speed (OBD)(mph)" and got["speed"]["unit_guess"] == "mph" and got["speed"]["confidence"] >= 0.8
    assert set(r.json()) >= {"suggestions", "unmapped_columns", "missing_signals"}


def test_suggest_refuses_what_is_not_a_header(client):
    assert client.post(f"{API}/mappings/suggest", json={"columns": []}, headers=H()).status_code >= 400
    assert client.post(f"{API}/mappings/suggest", json={"columns": ["a"], "sample_rows": [["1"]] * 51}, headers=H()).status_code >= 400
    assert client.post(f"{API}/mappings/suggest", json={"columns": ["x" * 500]}, headers=H()).status_code >= 400
    assert client.post(f"{API}/mappings/suggest", json={"columns": ["a"]}).status_code == 401


def test_a_mapping_is_saved_listed_and_deleted(client, vehicle):
    _, mp = odd_file()
    r = save(client, vehicle, mp)
    assert r.status_code == 201 and r.json()["mapping_id"] and r.json()["mapping"] == mp
    lst = client.get(f"{API}/vehicles/{vehicle['id']}/mappings", headers=H()).json()
    assert [m["name"] for m in lst] == ["My OBD app"] and lst[0]["mapping"] == mp
    assert client.delete(f"{API}/mappings/{r.json()['mapping_id']}", headers=H()).status_code == 204
    assert client.get(f"{API}/vehicles/{vehicle['id']}/mappings", headers=H()).json() == []
    assert client.delete(f"{API}/mappings/{r.json()['mapping_id']}", headers=H()).status_code == 404


def test_mapping_never_stores_values(client, vehicle, settings, store):
    _, mp = odd_file()
    bad = [{**mp, "speed": {"column": "v", "unit": "mph", "values": [1, 2, 3]}}, {**mp, "speed": {"column": "v", "unit": "furlongs"}},
           {**mp, "speed": {"column": "v"}}, {"speed": {"column": "same", "unit": "mph"}, "rpm": {"column": "same", "unit": "rpm"}}, {}, {"nonsense": {"column": "a", "unit": "mph"}}]
    for b in bad:
        assert save(client, vehicle, b).status_code in (400, 422), b
    assert client.post(f"{API}/mappings", json={"vehicle_id": vehicle["id"], "name": "x", "mapping": mp, "sample_rows": [["1"]]}, headers=H()).status_code in (400, 422)
    assert save(client, vehicle, mp).status_code == 201
    stored = client.get(f"{API}/vehicles/{vehicle['id']}/mappings", headers=H()).json()[0]
    assert set(stored) == {"id", "vehicle_id", "name", "mapping", "created_at"} and all(set(e) == {"column", "unit"} for e in stored["mapping"].values())


def test_saved_mapping_applies_in_upload(client, vehicle):
    data, mp = odd_file()
    mid = save(client, vehicle, mp).json()["mapping_id"]
    refused = done(client, upload(client, vehicle["id"], data))                                        # the same file with no mapping: refused in plain words
    assert refused["status"] == "failed" and refused["problems"][0]["code"] == "missing_columns"
    r = client.post(f"{API}/vehicles/{vehicle['id']}/uploads", files={"file": ("trip.csv", io.BytesIO(data), "text/csv")}, data={"mapping_id": mid}, headers=H())
    assert r.status_code == 202, r.text                                                               # a failed upload is not "the same upload": the mapped one runs
    u = done(client, r)
    assert u["status"] == "done" and len(u["report_ids"]) == 2
    assert any("your column choice" in x["what"] for x in u["cleaning_log"]) and any("psi" in x["what"] for x in u["cleaning_log"])
    again = client.post(f"{API}/vehicles/{vehicle['id']}/uploads", files={"file": ("trip.csv", io.BytesIO(data), "text/csv")}, data={"mapping_id": mid}, headers=H())
    assert again.status_code == 200 and again.json()["reused"] is True and again.json()["report_ids"] == u["report_ids"]


def test_the_same_file_with_another_mapping_is_a_new_analysis(client, vehicle):
    data, mp = odd_file()
    m1 = save(client, vehicle, mp, name="one").json()["mapping_id"]
    m2 = save(client, vehicle, {**mp, "speed": {"column": "Speed (OBD)(mph)", "unit": "km/h"}}, name="two").json()["mapping_id"]
    ids = []
    for mid in (m1, m2):
        r = client.post(f"{API}/vehicles/{vehicle['id']}/uploads", files={"file": ("t.csv", io.BytesIO(data), "text/csv")}, data={"mapping_id": mid}, headers=H())
        assert r.status_code == 202
        ids.append(done(client, r)["report_ids"])
    assert ids[0] and ids[1] and not set(ids[0]) & set(ids[1])


def test_a_mapping_of_someone_else_or_another_vehicle_is_not_found(client, vehicle):
    data, mp = odd_file()
    mid = save(client, vehicle, mp).json()["mapping_id"]
    other = client.post(f"{API}/vehicles", json={"name": "Second", "vehicle_class": "Class I - ICEV", "model_year": 2018}, headers=H()).json()
    bobs = client.post(f"{API}/vehicles", json={"name": "Bob's", "vehicle_class": "Class II", "model_year": 2018}, headers=H("bob")).json()
    send = lambda vid, user, m: client.post(f"{API}/vehicles/{vid}/uploads", files={"file": ("t.csv", io.BytesIO(data), "text/csv")}, data={"mapping_id": m}, headers=H(user))   # noqa: E731
    assert send(other["id"], "alice", mid).status_code == 404                  # another vehicle of the same user
    assert send(bobs["id"], "bob", mid).status_code == 404                     # another user
    assert send(vehicle["id"], "alice", "not-a-real-id").status_code == 404
    assert client.get(f"{API}/vehicles/{vehicle['id']}/mappings", headers=H("bob")).status_code == 404
    assert client.delete(f"{API}/mappings/{mid}", headers=H("bob")).status_code == 404
    assert save(client, vehicle, mp, user="bob").status_code == 404            # saving onto someone else's vehicle
    assert client.get(f"{API}/vehicles/{vehicle['id']}/mappings", headers=H()).json()                  # and nothing was taken from the owner


def test_deleting_a_vehicle_or_the_account_removes_its_mappings(client, vehicle):
    _, mp = odd_file()
    save(client, vehicle, mp)
    save(client, vehicle, mp, name="again")
    assert client.delete(f"{API}/vehicles/{vehicle['id']}", headers=H()).status_code == 204
    v2 = client.post(f"{API}/vehicles", json={"name": "B", "vehicle_class": "Class I - ICEV", "model_year": 2018}, headers=H()).json()
    save(client, v2, mp)
    receipt = client.delete(f"{API}/account", headers=H())
    assert receipt.status_code in (200, 204) and (receipt.status_code == 204 or receipt.json().get("deleted", receipt.json()).get("column_mappings") == 1)


def test_a_mapping_deleted_before_the_job_runs_gives_a_plain_failure(client, vehicle, store, settings):
    data, mp = odd_file()
    mid = save(client, vehicle, mp).json()["mapping_id"]
    from fuelco2_api import pipeline
    s = client.app.state.store
    up = s.create_upload("alice", vehicle["id"], "abc", "h", data)
    s.update_upload("alice", up["id"], mapping_id=mid)
    s.delete_mapping("alice", mid)
    up = s.get_upload("alice", up["id"])
    if up.get("mapping_id"):                                                    # Postgres nulls the link on delete; the local store keeps the dangling id
        pipeline.run_upload(s, client.app.state.models, settings, "alice", up["id"])
        out = s.get_upload("alice", up["id"])
        assert out["status"] == "failed" and out["problems"][0]["code"] == "not_found"
    else:
        pipeline.run_upload(s, client.app.state.models, settings, "alice", up["id"])
        assert s.get_upload("alice", up["id"])["status"] == "failed"


def test_suggest_catalog_says_what_the_served_model_needs(client):
    """The mapping screen must tell people up front which signals the analysis cannot do without; the list is the served profile's, not a copy."""
    r = client.post("/api/v1/mappings/suggest", json={"columns": ["Device Time", "Speed (OBD)(mph)", "Engine RPM(rpm)"], "sample_rows": []}, headers=H())
    assert r.status_code == 200
    cat = r.json()["catalog"]
    assert set(cat) >= {"time", "speed", "rpm", "maf", "map", "fuel_rate"}
    needed = {k for k, v in cat.items() if v["model_needs"]}
    assert {"time", "speed", "rpm", "maf", "map", "baro", "phi", "slope"} <= needed
    assert not cat["fuel_rate"]["model_needs"]                                  # only the fuel report's history needs it, and that report is optional
    assert all(v["required"] <= v["model_needs"] for v in cat.values())         # required to read the file always implies needed
    assert {k for k, v in cat.items() if v["required"]} == {"time", "speed", "rpm"}
