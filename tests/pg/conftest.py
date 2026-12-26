"""Fixtures for the database tests: one private PostgreSQL server per test session, one database per test."""
import sys
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pgcluster import Cluster, add_user      # noqa: E402


@pytest.fixture(scope="session")
def cluster():
    c = Cluster()
    if not c.available:
        pytest.skip("no PostgreSQL server or binaries on this machine (set FUELCO2_PG_TEST_DSN to use one)")
    c.start()
    yield c
    c.stop()


@pytest.fixture()
def db(cluster):
    name = cluster.new_db()
    yield cluster.dsn(name)
    cluster.drop_db(name)


@pytest.fixture()
def admin(db):
    """A superuser connection: stands in for the Supabase dashboard / service role when preparing data."""
    with psycopg.connect(db, autocommit=True) as c:
        yield c


@pytest.fixture()
def users(admin):
    return add_user(admin), add_user(admin)
