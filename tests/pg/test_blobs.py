"""Blob stores. The Supabase one is checked against a mocked transport: right addresses, headers and bodies, never a live project."""
import json

import httpx
import pytest

from fuelco2_api.blobs import LocalBlobs, SupabaseBlobs, delete_auth_user

KEY = "service-key-for-test"


def test_local_blobs_roundtrip_and_prefix_delete(tmp_path):
    b = LocalBlobs(tmp_path)
    b.put("reports", "u1/a.npz", b"1")
    b.put("reports", "u1/b.npz", b"2")
    b.put("reports", "u2/a.npz", b"3")
    assert b.get("reports", "u1/a.npz") == b"1" and b.get("reports", "u9/x") is None
    assert b.delete_prefix("reports", "u1") == 2 and b.get("reports", "u1/a.npz") is None and b.get("reports", "u2/a.npz") == b"3"


def test_local_blobs_refuse_paths_that_leave_the_bucket(tmp_path):
    b = LocalBlobs(tmp_path)
    with pytest.raises(ValueError):
        b.put("reports", "../outside.txt", b"x")
    with pytest.raises(ValueError):
        b.get("reports", "../../etc/passwd")


def supabase(handler):
    return SupabaseBlobs("https://proj.supabase.test/", KEY, client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_put_get_delete_use_the_documented_storage_routes():
    seen = []

    def h(req: httpx.Request):
        seen.append((req.method, str(req.url), req.headers.get("authorization"), req.headers.get("apikey"), req.headers.get("x-upsert"), req.content))
        return httpx.Response(200, content=b"data" if req.method == "GET" else b"{}")
    s = supabase(h)
    s.put("reports", "u/a.npz", b"xyz")
    assert s.get("reports", "u/a.npz") == b"data"
    s.delete("reports", "u/a.npz")
    assert seen[0] == ("POST", "https://proj.supabase.test/storage/v1/object/reports/u/a.npz", f"Bearer {KEY}", KEY, "true", b"xyz")
    assert seen[1][:2] == ("GET", "https://proj.supabase.test/storage/v1/object/reports/u/a.npz")
    assert seen[2][0] == "DELETE" and json.loads(seen[2][5]) == {"prefixes": ["u/a.npz"]}


def test_a_missing_object_is_none_not_an_error():
    assert supabase(lambda r: httpx.Response(404, json={"error": "not found"})).get("uploads", "u/x") is None


def test_a_server_error_is_raised():
    with pytest.raises(httpx.HTTPStatusError):
        supabase(lambda r: httpx.Response(500)).put("uploads", "u/x", b"1")


def test_delete_prefix_walks_folders_and_deletes_in_batches():
    tree = {"u": [{"name": "a.bin", "id": "1"}, {"name": "sub", "id": None}], "u/sub": [{"name": "b.bin", "id": "2"}]}
    deleted = []

    def h(req):
        if req.url.path.endswith("/object/list/uploads"):
            return httpx.Response(200, json=tree.get(json.loads(req.content)["prefix"], []))
        deleted.extend(json.loads(req.content)["prefixes"])
        return httpx.Response(200, json=[])
    assert supabase(h).delete_prefix("uploads", "u") == 2
    assert sorted(deleted) == ["u/a.bin", "u/sub/b.bin"]


def test_auth_user_deletion_uses_the_admin_route_and_treats_404_as_done():
    seen = []

    def h(req):
        seen.append((req.method, str(req.url), req.headers["authorization"]))
        return httpx.Response(404)
    assert delete_auth_user("https://proj.supabase.test", KEY, "uid-1", httpx.Client(transport=httpx.MockTransport(h))) is True
    assert seen == [("DELETE", "https://proj.supabase.test/auth/v1/admin/users/uid-1", f"Bearer {KEY}")]
    with pytest.raises(httpx.HTTPStatusError):
        delete_auth_user("https://proj.supabase.test", KEY, "u", httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))))
