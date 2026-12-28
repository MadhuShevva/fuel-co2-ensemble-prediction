"""One set of tests for both stores: whatever LocalStore promises, PostgresStore must keep, and a second user must never see the first's data."""
import uuid

import numpy as np
import pytest

from pgcluster import store_for_tests
from fuelco2_api.store import LocalStore

A, B = str(uuid.uuid4()), str(uuid.uuid4())


@pytest.fixture(params=["local", "postgres"])
def store(request, tmp_path):
    if request.param == "local":
        yield LocalStore(tmp_path / "local")
        return
    cluster = request.getfixturevalue("cluster")
    name = cluster.new_db()
    s = store_for_tests(cluster.dsn(name), tmp_path / "blobs")
    s.blobs_root = tmp_path / "blobs"
    yield s
    s.close()
    cluster.drop_db(name)


def files_of(store, owner):
    root = getattr(store, "blobs_root", None)
    if root is not None:
        return [p for p in root.rglob("*") if p.is_file() and owner in str(p)]
    return [p for p in (store.root / "files" / owner).rglob("*") if p.is_file()] if (store.root / "files" / owner).exists() else []


def make_report(store, owner=A, target="co2"):
    v = store.create_vehicle(owner, {"name": "car", "vehicle_class": "Class I - ICEV"})
    u = store.create_upload(owner, v["id"], "sha-1", "h", b"a,b\n1,2\n")
    r = store.add_report(owner, v["id"], u["id"], target, {"model": "m1"}, {"headline": "hi", "n": [1, 2]}, {"t": np.arange(5.0), "name": np.array(["a", "bb"])}, {"x": np.ones((5, 3))})
    store.update_upload(owner, u["id"], status="done", report_ids=[r["id"]], problems=[{"code": "w"}], rows=5, preview={"k": 1})
    return v, u, r


def test_vehicle_roundtrip_update_and_delete(store):
    v = store.create_vehicle(A, {"name": "Golf", "vehicle_class": "Class I - ICEV", "model_year": 2016, "keep_raw_days": 3})
    assert v["name"] == "Golf" and v["fuel_type"] == "petrol" and v["keep_raw_days"] == 3 and v["owner_id"].replace("-", "") == A.replace("-", "")
    assert [x["id"] for x in store.list_vehicles(A)] == [v["id"]]
    assert store.update_vehicle(A, v["id"], {"name": "Golf GTI", "ignored": 1})["name"] == "Golf GTI"
    assert store.update_vehicle(A, v["id"], {})["name"] == "Golf GTI"
    assert store.delete_vehicle(A, v["id"]) is True and store.get_vehicle(A, v["id"]) is None and store.delete_vehicle(A, v["id"]) is False


def test_profile_roundtrip(store):
    assert (store.get_profile(A) or {"display_name": ""})["display_name"] == ""
    assert store.update_profile(A, "Asha")["display_name"] == "Asha"
    assert store.update_profile(A, "Asha K")["display_name"] == "Asha K"
    assert (store.get_profile(B) or {"display_name": ""})["display_name"] == ""


def test_upload_report_messages_and_arrays_roundtrip(store):
    v, u, r = make_report(store)
    got = store.get_upload(A, u["id"])
    assert got["status"] == "done" and got["report_ids"] == [r["id"]] and got["problems"] == [{"code": "w"}] and got["preview"] == {"k": 1} and got["rows"] == 5
    assert store.find_upload(A, v["id"], "sha-1")["id"] == u["id"] and store.find_upload(A, v["id"], "other") is None
    assert store.read_upload_bytes(A, u["id"]) == b"a,b\n1,2\n"
    store.drop_upload_bytes(A, u["id"])
    assert store.read_upload_bytes(A, u["id"]) is None and store.get_upload(A, u["id"])["storage_path"] is None
    rep = store.get_report(A, r["id"])
    assert rep["facts"] == {"headline": "hi", "n": [1, 2]} and rep["model_manifest"] == {"model": "m1"} and rep["target"] == "co2"
    s = store.load_arrays(A, r["id"], "series")
    assert np.array_equal(s["t"], np.arange(5.0)) and list(s["name"]) == ["a", "bb"] and store.load_arrays(A, r["id"], "features")["x"].shape == (5, 3)
    store.add_message(A, r["id"], "user", "q?")
    store.add_message(A, r["id"], "assistant", "a.", "rules", ["12"])
    m = store.list_messages(A, r["id"])
    assert [x["role"] for x in m] == ["user", "assistant"] and m[1]["ungrounded"] == ["12"] and len(store.list_messages(A, r["id"], limit=1)) == 1
    assert [x["id"] for x in store.list_reports(A, v["id"])] == [r["id"]]


def test_a_second_user_sees_nothing_and_changes_nothing(store):
    v, u, r = make_report(store)
    assert store.list_vehicles(B) == [] and store.get_vehicle(B, v["id"]) is None
    assert store.get_upload(B, u["id"]) is None and store.find_upload(B, v["id"], "sha-1") is None and store.read_upload_bytes(B, u["id"]) is None
    assert store.get_report(B, r["id"]) is None and store.list_reports(B, v["id"]) == [] and store.load_arrays(B, r["id"], "series") is None
    assert store.list_messages(B, r["id"]) == []
    assert store.update_vehicle(B, v["id"], {"name": "mine"}) is None and store.delete_vehicle(B, v["id"]) is False and store.delete_report(B, r["id"]) is False
    store.drop_upload_bytes(B, u["id"])
    assert store.read_upload_bytes(A, u["id"]) is not None and store.get_vehicle(A, v["id"])["name"] == "car"


def test_ids_that_are_not_ids_are_just_not_found(store):
    for bad in ("", "not-an-id", "../../etc/passwd", "1" * 80):
        assert store.get_vehicle(A, bad) is None and store.get_report(A, bad) is None and store.get_upload(A, bad) is None
        assert store.delete_report(A, bad) is False and store.list_reports(A, bad) == [] and store.list_messages(A, bad) == []


def test_delete_report_removes_messages_and_files(store):
    v, u, r = make_report(store)
    store.add_message(A, r["id"], "user", "q")
    assert store.delete_report(A, r["id"]) is True
    assert store.get_report(A, r["id"]) is None and store.list_messages(A, r["id"]) == [] and store.load_arrays(A, r["id"], "series") is None
    assert not [p for p in files_of(store, A) if "npz" in p.name]


def test_delete_vehicle_removes_everything_under_it(store):
    v, u, r = make_report(store)
    store.add_message(A, r["id"], "user", "q")
    assert store.delete_vehicle(A, v["id"]) is True
    assert store.get_upload(A, u["id"]) is None and store.get_report(A, r["id"]) is None and files_of(store, A) == []


def test_delete_account_data_gives_a_receipt_and_leaves_others_alone(store):
    make_report(store, A)
    vb, ub, rb = make_report(store, B)
    receipt = store.delete_account_data(A)
    assert {k: receipt[k] for k in ("vehicles", "uploads", "reports", "messages")} == {"vehicles": 1, "uploads": 1, "reports": 2 - 1, "messages": 0}
    assert store.list_vehicles(A) == [] and files_of(store, A) == []
    assert store.get_report(B, rb["id"]) is not None and files_of(store, B)


def test_a_report_for_someone_elses_vehicle_cannot_be_stored(store):
    v, u, r = make_report(store, A)
    with pytest.raises(Exception):
        store.add_report(B, v["id"], u["id"], "co2", {}, {}, {"t": np.zeros(2)}, {"x": np.zeros(2)})


def test_interrupted_jobs_are_marked_failed(store):
    v, u, r = make_report(store)
    store.update_upload(A, u["id"], status="analysing")
    assert store.mark_interrupted() == 1
    got = store.get_upload(A, u["id"])
    assert got["status"] == "failed" and got["problems"][0]["code"] == "internal"
