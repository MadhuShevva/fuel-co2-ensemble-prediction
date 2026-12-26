"""Upload to report: the happy path, every file limit in the contract, idempotence, raw-file deletion and failure handling."""
import io

import numpy as np
import pandas as pd
import pytest

from fuelco2 import config as C
from fuelco2 import diagnose
from fuelco2_api import pipeline
from fuelco2_api.store import LocalStore

from .helpers import bearer, csv_bytes, needs_models, upload

pytestmark = needs_models
H = lambda u="alice": bearer(u)                                       # noqa: E731


def done(client, r, user="alice"):
    assert r.status_code in (200, 202), r.text
    u = client.get(f"/api/v1/uploads/{r.json()['upload_id']}", headers=H(user)).json()
    return u


def test_upload_becomes_reports_with_series_and_moment(client, vehicle):
    r = upload(client, vehicle["id"], csv_bytes())
    assert r.status_code == 202 and set(r.json()) == {"upload_id", "status"}
    u = done(client, r)
    assert u["status"] == "done" and u["problems"] == [] and len(u["report_ids"]) == 2 and u["rows"] == 400
    rid = u["report_ids"][0]
    rep = client.get(f"/api/v1/reports/{rid}", headers=H()).json()
    assert rep["target"] == "co2" and rep["facts"]["findings"] is not None and rep["trips"] and rep["model_manifest"]["estimate"].startswith("co2-estimate-")
    se = client.get(f"/api/v1/reports/{rid}/series", params={"trip_id": rep["trips"][0], "downsample": 10}, headers=H()).json()
    assert len(se["time"]) == len(se["estimate"]) == len(se["forecast"]) == len(se["stays_as_now"]) == len(se["speed"]) <= 41 and se["baseline_source"] in ("measured", "estimated")
    m = client.get(f"/api/v1/reports/{rid}/moment", params={"trip_id": rep["trips"][0], "t": 120, "lime": "false"}, headers=H()).json()
    assert m["drivers"] and m["lime_status"] == "not requested" and abs(m["elapsed_s"] - 120) <= 1 and m["caveat"]
    lst = client.get(f"/api/v1/vehicles/{vehicle['id']}/reports", headers=H()).json()
    assert {x["target"] for x in lst} == {"co2", "fuel"} and all(x["headline"] for x in lst)


def test_report_roundtrip_matches_library(client, vehicle, models):
    """The API stores exactly what the library computes: same facts for the same file."""
    data = csv_bytes(seed=3)
    rid = done(client, upload(client, vehicle["id"], data))["report_ids"][0]
    got = client.get(f"/api/v1/reports/{rid}", headers=H()).json()["facts"]
    raw = pd.read_csv(io.BytesIO(data))
    want = diagnose.analyze(models.predictor("co2", "estimate"), raw, vehicle["vehicle_class"], "uploaded_vehicle", with_lime=False).facts
    for key in ("headline", "tone", "summary", "findings", "driver_groups", "trip_facts"):
        assert got[key] == want[key], key


def test_moment_payload_matches_the_library_moment(client, vehicle, models):
    data = csv_bytes(seed=4)
    rid = done(client, upload(client, vehicle["id"], data))["report_ids"][0]
    trip = client.get(f"/api/v1/reports/{rid}", headers=H()).json()["trips"][0]
    got = client.get(f"/api/v1/reports/{rid}/moment", params={"trip_id": trip, "t": 200, "lime": "false"}, headers=H()).json()
    rep = diagnose.analyze(models.predictor("co2", "estimate"), pd.read_csv(io.BytesIO(data)), vehicle["vehicle_class"], "uploaded_vehicle", with_lime=False)
    want = rep.moment(rep.feats["trip_id"].iloc[0], 200, with_lime=False)
    assert got["drivers"] == want["drivers"] and got["predicted"] == want["predicted"] and got["time"] == want["time"]


def test_same_file_twice_reuses_the_report(client, vehicle):
    data = csv_bytes(seed=5)
    first = done(client, upload(client, vehicle["id"], data))
    second = upload(client, vehicle["id"], data, name="renamed.csv")
    assert second.status_code == 200 and second.json()["reused"] is True and second.json()["upload_id"] == first["upload_id"]
    assert len(client.get(f"/api/v1/vehicles/{vehicle['id']}/reports", headers=H()).json()) == 2     # not four


def test_raw_upload_is_deleted_after_processing_by_default(client, vehicle, settings):
    done(client, upload(client, vehicle["id"], csv_bytes(seed=6)))
    assert not list((settings.data_dir / "files" / "alice" / "uploads").glob("*"))


def test_raw_upload_is_kept_when_the_vehicle_says_so(client, vehicle, stored_files):
    client.patch(f"/api/v1/vehicles/{vehicle['id']}", json={"keep_raw_days": 3}, headers=H())
    done(client, upload(client, vehicle["id"], csv_bytes(seed=7)))
    assert len(stored_files("alice", "uploads")) == 1


def test_delete_removes_files_and_messages(client, vehicle, stored_files):
    rid = done(client, upload(client, vehicle["id"], csv_bytes(seed=8)))["report_ids"][0]
    client.post("/api/v1/chat", json={"report_id": rid, "question": "Why was my CO2 high?"}, headers=H())
    files = lambda: stored_files("alice", "reports")      # noqa: E731
    assert len(files()) == 4
    assert client.delete(f"/api/v1/reports/{rid}", headers=H()).status_code == 204
    assert len(files()) == 2                                                                  # the other target's report remains
    assert client.get(f"/api/v1/reports/{rid}", headers=H()).status_code == 404
    assert client.get(f"/api/v1/reports/{rid}/chat", headers=H()).status_code == 404


# --- the limits table of the contract: each gives its code and a plain message ---------------------------------------------------------------

def _fail(client, vehicle, data):
    r = upload(client, vehicle["id"], data)
    if r.status_code >= 400:
        return r.status_code, r.json()["error"]
    u = done(client, r)
    assert u["status"] == "failed", u
    return 200, u["problems"][0]


@pytest.mark.parametrize("name, data, code", [
    ("empty file", b"", "not_csv"),
    ("binary file", b"PK\x03\x04" + b"\x00" * 200, "not_csv"),
    ("png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 100, "not_csv"),
    ("prose", b"Hello, this is not a table of readings, it is a sentence.\n" * 30, "not_csv"),
    ("two rows", csv_bytes(seconds=2), "too_few_rows"),
    ("59 rows", csv_bytes(seconds=59), "too_few_rows"),
    ("no speed column", csv_bytes(cols=["DateTime", "Engine Speed [rpm]", "Phi"]), "missing_columns"),
    ("no time column", csv_bytes(cols=["Vehicle Speed [km.h-1]", "Engine Speed [rpm]", "Phi"]), "missing_columns"),
    ("missing model signals", csv_bytes(cols=["DateTime", "Vehicle Speed [km.h-1]", "Engine Speed [rpm]"]), "missing_columns"),
])
def test_file_problems_get_a_code_and_a_message(client, vehicle, name, data, code):
    status, err = _fail(client, vehicle, data)
    assert err["code"] == code, name
    assert len(err["message"]) > 25 and "Traceback" not in err["message"]


def test_a_file_over_25_mb_is_refused_before_it_is_read(client, vehicle):
    status, err = _fail(client, vehicle, b"a,b\n" + b"1,2\n" * (7 * 1024 * 1024))          # 28 MB
    assert status == 413 and err["code"] == "too_large" and "25" in err["message"]


def test_more_than_200000_rows_is_refused(client, vehicle):
    t = pd.date_range("2022-01-01", periods=200_001, freq="s")
    df = pd.DataFrame({"DateTime": t.strftime("%Y-%m-%d %H:%M:%S"), "Vehicle Speed [km.h-1]": 1.0, "Engine Speed [rpm]": 900.0})
    status, err = _fail(client, vehicle, df.to_csv(index=False).encode())
    assert err["code"] == "too_large" and "200,000" in err["message"]


def _at_rate(seconds, per_second):
    df = pd.read_csv(io.BytesIO(csv_bytes(seconds=seconds)))
    n = len(df) * per_second
    out = df.loc[df.index.repeat(per_second)].reset_index(drop=True)
    out["DateTime"] = (pd.to_datetime(df["DateTime"].iloc[0]) + pd.to_timedelta(np.arange(n) / per_second, unit="s")).strftime("%Y-%m-%d %H:%M:%S.%f")
    return out.to_csv(index=False).encode()


def test_a_hopeless_sampling_rate_is_refused_in_plain_words(client, vehicle):
    status, err = _fail(client, vehicle, _at_rate(200, 20))                                    # 20 readings a second cannot be repaired
    assert err["code"] == "bad_sampling_rate" and "per second" in err["message"]


def test_a_fast_log_is_repaired_and_the_report_says_so(client, vehicle):                       # module 8: this was a refusal in module 6
    u = done(client, upload(client, vehicle["id"], _at_rate(500, 5)))
    assert u["status"] == "done" and u["rows"] == 500
    assert any(p["code"] == "resampled" for p in u["problems"]) and any("averaged into one reading per second" in e["how"] for e in u["cleaning_log"])


def test_a_file_that_never_moves_is_refused_with_its_own_code(client, vehicle):
    df = pd.read_csv(io.BytesIO(csv_bytes()))
    df["Vehicle Speed [km.h-1]"] = 0.0
    status, err = _fail(client, vehicle, df.to_csv(index=False).encode())
    assert err["code"] == "no_movement" and "never moves" in err["message"]


@pytest.mark.parametrize("kind", ["semicolon", "tab", "bom", "decimal comma", "cp1252"])
def test_common_exports_are_read_and_the_change_is_logged(client, vehicle, kind):
    data = {"semicolon": csv_bytes(sep=";"), "tab": csv_bytes(sep="\t"), "bom": csv_bytes(bom=True),
            "decimal comma": csv_bytes(sep=";", decimal=","), "cp1252": csv_bytes().replace(b"Intake Air Temperature [c]", "Intake Air Temperature [c]".encode())}[kind]
    u = done(client, upload(client, vehicle["id"], data))
    assert u["status"] == "done", u["problems"]
    if kind != "cp1252":
        assert u["cleaning_log"], "what was changed must be shown to the user"


def test_decimal_comma_file_gives_the_same_report_as_the_decimal_point_file(client, vehicle):
    a = done(client, upload(client, vehicle["id"], csv_bytes(seed=9)))
    b = done(client, upload(client, vehicle["id"], csv_bytes(seed=9, sep=";", decimal=",")))
    fa = client.get(f"/api/v1/reports/{a['report_ids'][0]}", headers=H()).json()["facts"]["trip_facts"]["totals"]
    fb = client.get(f"/api/v1/reports/{b['report_ids'][0]}", headers=H()).json()["facts"]["trip_facts"]["totals"]
    assert fa["estimated_g"] == pytest.approx(fb["estimated_g"], rel=1e-6)


def test_no_fuel_column_still_gives_a_co2_report_and_says_why(client, vehicle):
    cols = [c for c in pd.read_csv(io.BytesIO(csv_bytes(seconds=100))).columns if c != C.FUEL_HISTORY_SIGNAL]
    u = done(client, upload(client, vehicle["id"], csv_bytes(cols=cols)))
    assert u["status"] == "done" and len(u["report_ids"]) == 1
    assert [p["code"] for p in u["problems"]] == ["no_fuel_report"]


def test_a_crash_inside_the_pipeline_stores_a_problem_and_no_report(client, vehicle, monkeypatch):
    def boom(*a, **k):
        raise ValueError("model exploded at /secret/path")
    monkeypatch.setattr(pipeline, "build_report", boom)
    u = done(client, upload(client, vehicle["id"], csv_bytes(seed=10)))
    assert u["status"] == "failed" and u["report_ids"] == [] and u["problems"][0]["code"] == "internal" and "/secret" not in str(u)
    assert client.get(f"/api/v1/vehicles/{vehicle['id']}/reports", headers=H()).json() == []


def test_a_job_over_the_time_limit_fails_cleanly(client, vehicle, settings):
    settings.job_timeout_s = -1
    u = done(client, upload(client, vehicle["id"], csv_bytes(seed=11)))
    assert u["status"] == "failed" and "too long" in u["problems"][0]["message"]


def test_the_second_report_failing_stores_no_first_report(client, vehicle, monkeypatch):
    real = pipeline.build_report

    def second_fails(models, raw, target, *a, **k):
        if target == "fuel":
            raise ValueError("fuel model failed")
        return real(models, raw, target, *a, **k)
    monkeypatch.setattr(pipeline, "build_report", second_fails)
    u = done(client, upload(client, vehicle["id"], csv_bytes(seed=12)))
    assert u["status"] == "failed" and client.get(f"/api/v1/vehicles/{vehicle['id']}/reports", headers=H()).json() == []


def test_uploads_are_rate_limited(client, vehicle, settings):
    settings.upload_rate_per_hour = 2
    codes = [upload(client, vehicle["id"], csv_bytes(seed=20 + i)).status_code for i in range(3)]
    assert codes == [202, 202, 429]


def test_restart_marks_unfinished_uploads_as_failed(tmp_path):
    s = LocalStore(tmp_path)
    v = s.create_vehicle("u", {"name": "x", "vehicle_class": "Class II"})
    up = s.create_upload("u", v["id"], "abc", "h", b"x")
    s.update_upload("u", up["id"], status="analysing")
    assert s.mark_interrupted() == 1
    assert s.get_upload("u", up["id"])["status"] == "failed"


@pytest.mark.parametrize("name", ["../../evil.csv", "..\\..\\evil.csv", "/etc/passwd", "a" * 400 + ".csv", "=cmd|calc.csv", "x\x00y.csv"])
def test_a_file_name_is_never_used_as_a_path(client, vehicle, stored_files, settings, name):
    r = upload(client, vehicle["id"], csv_bytes(), name=name)
    assert r.status_code in (200, 202), r.text
    done(client, r)
    under = [p.name for kind in ("uploads", "reports") for p in stored_files("alice", kind)]
    assert not any("evil" in n or "passwd" in n or "cmd" in n for n in under)                    # stored under a hash, never under the name
    assert not list(settings.data_dir.parent.glob("evil*")) and not list(settings.data_dir.glob("**/evil*"))
