"""The second lock: the backend's own queries run under the signed-in user's role, so a forgotten owner filter returns nothing."""
import uuid

import psycopg
import pytest

from pgcluster import store_for_tests


@pytest.fixture()
def two(cluster, tmp_path):
    name = cluster.new_db()
    s = store_for_tests(cluster.dsn(name), tmp_path)
    a, b = str(uuid.uuid4()), str(uuid.uuid4())
    s.create_vehicle(a, {"name": "A's", "vehicle_class": "Class II"})
    s.create_vehicle(b, {"name": "B's", "vehicle_class": "Class II"})
    yield s, a, b
    s.close()
    cluster.drop_db(name)


def test_a_query_with_no_owner_filter_still_returns_only_the_users_rows(two):
    s, a, b = two
    rows = s._run(a, "select name from vehicles")           # the mistake: no `where owner_id = ...`
    assert [r["name"] for r in rows] == ["A's"]


def test_without_the_role_switch_the_same_mistake_would_leak(two):
    """Control: with the switch off (rls_session=False) the backend connects as the owner role, which bypasses RLS."""
    s, a, b = two
    s.rls_session = False
    assert sorted(r["name"] for r in s._run(a, "select name from vehicles")) == ["A's", "B's"]


def test_a_write_with_no_owner_filter_touches_only_the_users_rows(two):
    s, a, b = two
    assert s._run(a, "update vehicles set name='renamed'") == 1
    assert [r["name"] for r in s._run(b, "select name from vehicles")] == ["B's"]


def test_the_transaction_role_does_not_leak_to_the_next_statement(two):
    """Each statement sets its own user; a pooled connection must not carry the previous user's identity."""
    s, a, b = two
    for _ in range(10):
        assert [r["name"] for r in s._run(a, "select name from vehicles")] == ["A's"]
        assert [r["name"] for r in s._run(b, "select name from vehicles")] == ["B's"]
    assert len(s._run(None, "select * from vehicles")) == 2          # service-side statements (mark_interrupted) see all


def test_a_non_uuid_dev_user_maps_to_a_stable_uuid(two):
    from fuelco2_api.pgstore import owner_uuid
    assert owner_uuid("alice") == owner_uuid("alice") != owner_uuid("bob")
    u = uuid.uuid4()
    assert owner_uuid(str(u)) == u
