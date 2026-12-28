"""M11: the API can also serve the built web app (one container is the whole product), and /health tells an uptime monitor the truth."""
import pytest
from fastapi.testclient import TestClient

from fuelco2_api.app import create_app
from fuelco2_api.auth import JwtVerifier
from fuelco2_api.settings import Settings

from .helpers import SECRET


@pytest.fixture()
def dist(tmp_path):
    d = tmp_path / "dist"
    (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text("<!doctype html><title>app</title><div id=root></div>")
    (d / "assets" / "index-abc123.js").write_text("console.log(1)")
    (d / "favicon.svg").write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    (tmp_path / "secret.txt").write_text("not for the web")           # next to dist, must stay unreachable
    return d


def web_client(tmp_path, models, dist):
    s = Settings(data_dir=tmp_path / "data", sample_dir=tmp_path / "nosample", sync_jobs=True, with_lime=False, auth_mode="secret", jwt_secret=SECRET, web_dist=dist)
    app = create_app(s, verifier=JwtVerifier(SECRET, ["HS256"]), models=models, client=None)
    return TestClient(app, raise_server_exceptions=False)


def test_without_a_build_the_api_serves_no_pages(client):
    assert client.get("/").status_code == 404 and client.get("/vehicles").status_code == 404


def test_the_front_page_and_every_screen_route_return_the_app(tmp_path, models, dist):
    with web_client(tmp_path, models, dist) as c:
        for path in ("/", "/vehicles", "/reports/abc", "/sign-in"):
            r = c.get(path)
            assert r.status_code == 200 and "<title>app</title>" in r.text, path
            assert r.headers["cache-control"] == "no-cache"


def test_built_files_are_served_and_hashed_ones_are_cached_for_a_year(tmp_path, models, dist):
    with web_client(tmp_path, models, dist) as c:
        r = c.get("/assets/index-abc123.js")
        assert r.status_code == 200 and "immutable" in r.headers["cache-control"] and "max-age=31536000" in r.headers["cache-control"]
        assert c.get("/favicon.svg").headers["cache-control"] == "no-cache"


def test_the_web_route_never_reaches_outside_the_build_folder(tmp_path, models, dist):
    with web_client(tmp_path, models, dist) as c:
        for path in ("/..%2fsecret.txt", "/%2e%2e/secret.txt", "/assets/..%2f..%2fsecret.txt", "/assets/../../secret.txt"):
            r = c.get(path)
            assert "not for the web" not in r.text, path


def test_an_unknown_api_path_is_still_a_json_error_not_the_app(tmp_path, models, dist):
    with web_client(tmp_path, models, dist) as c:
        r = c.get("/api/v1/nothing-here")
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
        assert "<title>" not in r.text


def test_api_answers_are_never_cached_but_the_web_files_are_not_marked_no_store(tmp_path, models, dist):
    with web_client(tmp_path, models, dist) as c:
        assert c.get("/api/v1/health").headers["cache-control"] == "no-store"
        assert "no-store" not in c.get("/").headers["cache-control"]


def test_health_reports_database_and_whether_a_language_model_is_configured(client):
    h = client.get("/api/v1/health").json()
    assert h["status"] == "ok" and h["database"] == "ok" and h["llm_configured"] is False
    assert h["models"] and h["models_created"] and h["sample_available"] is False
    assert not any("key" in k.lower() and k != "llm_configured" for k in h)          # a yes or no, never a value


def test_health_says_degraded_when_the_database_cannot_be_reached(client):
    def broken():
        raise RuntimeError("connection refused")
    client.app.state.store.ping = broken
    h = client.get("/api/v1/health")
    assert h.status_code == 200 and h.json()["status"] == "degraded" and h.json()["database"] == "unreachable"
    assert "refused" not in h.text                                                 # no internals in a public answer
