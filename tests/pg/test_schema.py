"""Constraints and cascades of the schema (run as the database owner, so row-level security is not what is being tested here)."""
import uuid

import psycopg
import pytest
from psycopg.types.json import Jsonb

from fuelco2_api import rls_probe


def veh(admin, owner, **kw):
    d = {"name": "car", "vehicle_class": "Class I - ICEV", **kw}
    cols = ", ".join(d)
    return admin.execute(f"insert into vehicles(owner_id, {cols}) values (%s, {', '.join(['%s'] * len(d))}) returning id", (owner, *d.values())).fetchone()[0]


def test_vehicle_class_constraint(admin, users):
    a, _ = users
    for ok in ("Class I - HEV", "Class I - ICEV", "Class II"):
        veh(admin, a, vehicle_class=ok)
    for bad in ("Class III", "class ii", "", "Class I"):
        with pytest.raises(psycopg.errors.CheckViolation):
            veh(admin, a, vehicle_class=bad)


@pytest.mark.parametrize("field,bad", [("keep_raw_days", 31), ("keep_raw_days", -1), ("fuel_type", "kerosene"), ("name", ""), ("model_year", 1900), ("notes", "x" * 501)])
def test_other_vehicle_constraints(admin, users, field, bad):
    with pytest.raises(psycopg.errors.CheckViolation):
        veh(admin, users[0], **{field: bad})


def test_defaults(admin, users):
    r = admin.execute("select fuel_type, keep_raw_days, notes from vehicles where id=%s", (veh(admin, users[0]),)).fetchone()
    assert r == ("petrol", 0, "")


def test_a_child_row_cannot_point_at_another_users_parent_even_without_rls(admin, users):
    """The composite foreign keys, which hold when a mistake is made with the service role."""
    a, b = users
    vb = veh(admin, b)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        admin.execute("insert into uploads(owner_id, vehicle_id, sha256) values (%s,%s,'x')", (a, vb))
    ub = admin.execute("insert into uploads(owner_id, vehicle_id, sha256) values (%s,%s,'x') returning id", (b, vb)).fetchone()[0]
    va = veh(admin, a)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        admin.execute("insert into reports(owner_id, vehicle_id, upload_id, target, model_manifest, facts, series_path, features_path) values (%s,%s,%s,'co2','{}','{}','s','f')", (a, va, ub))


def test_status_target_and_role_constraints(admin, users):
    a, _ = users
    v = veh(admin, a)
    with pytest.raises(psycopg.errors.CheckViolation):
        admin.execute("insert into uploads(owner_id, vehicle_id, sha256, status) values (%s,%s,'x','weird')", (a, v))
    u = admin.execute("insert into uploads(owner_id, vehicle_id, sha256) values (%s,%s,'x') returning id", (a, v)).fetchone()[0]
    with pytest.raises(psycopg.errors.CheckViolation):
        admin.execute("insert into reports(owner_id, vehicle_id, upload_id, target, model_manifest, facts, series_path, features_path) values (%s,%s,%s,'nox','{}','{}','s','f')", (a, v, u))
    r = admin.execute("insert into reports(owner_id, vehicle_id, upload_id, target, model_manifest, facts, series_path, features_path) values (%s,%s,%s,'fuel','{}','{}','s','f') returning id", (a, v, u)).fetchone()[0]
    with pytest.raises(psycopg.errors.CheckViolation):
        admin.execute("insert into chat_messages(owner_id, report_id, role, content) values (%s,%s,'system','x')", (a, r))


def test_account_deletion_cascades(admin, users):
    a, b = users
    ids_a, ids_b = rls_probe.seed(admin, a), rls_probe.seed(admin, b)
    admin.execute("delete from auth.users where id=%s", (a,))
    for t, col in (("profiles", "id"), ("vehicles", "owner_id"), ("uploads", "owner_id"), ("reports", "owner_id"), ("chat_messages", "owner_id")):
        assert admin.execute(f"select count(*) from {t} where {col}=%s", (a,)).fetchone()[0] == 0, t
        assert admin.execute(f"select count(*) from {t} where {col}=%s", (b,)).fetchone()[0] == 1, f"{t} of the other user must stay"


def test_deleting_a_vehicle_removes_its_uploads_reports_messages_and_mappings(admin, users):
    a, _ = users
    ids = rls_probe.seed(admin, a)
    admin.execute("delete from vehicles where id=%s", (ids["vehicle"],))
    assert [admin.execute(f"select count(*) from {t}").fetchone()[0] for t in ("uploads", "reports", "chat_messages", "column_mappings")] == [0, 0, 0, 0]


def test_buckets_are_private(admin):
    rows = admin.execute("select id, public from storage.buckets order by id").fetchall()
    assert rows == [("reports", False), ("uploads", False)]


def test_migrations_apply_twice_only_where_they_say_so(cluster, db):
    """The storage migration is re-runnable for its bucket rows; the schema migration is not and must say so by failing loudly."""
    from pgcluster import MIGRATIONS
    with psycopg.connect(db, autocommit=True) as c:
        with pytest.raises(psycopg.errors.DuplicateTable):
            c.execute((MIGRATIONS / "0001_schema.sql").read_text())
