"""Row-level security against a real PostgreSQL server (Supabase stand-in: see backend/migrations/_test/supabase_shim.sql)."""
import psycopg
import pytest

from fuelco2_api import rls_probe


@pytest.fixture()
def world(admin, users):
    a, b = (rls_probe.seed(admin, u) for u in users)
    return a, b


def test_rls_enabled_on_all_public_tables(admin):
    rows = admin.execute("select c.relname from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind='r' and not c.relrowsecurity").fetchall()
    assert rows == []
    assert {r[0] for r in admin.execute("select tablename from pg_tables where schemaname='public'").fetchall()} == set(rls_probe.TABLES)


def test_every_public_table_has_a_policy(admin):
    have = {r[0] for r in admin.execute("select distinct tablename from pg_policies where schemaname='public'").fetchall()}
    assert have == set(rls_probe.TABLES)


def test_the_attack_matrix_finds_no_breach(db, world):
    a, b = world
    res = rls_probe.run(db, a, b)
    assert len(res["attempts"]) > 60
    assert res["breaches"] == [], res["breaches"]
    assert res["controls_failed"] == [], res["controls_failed"]


def test_user_cannot_read_other_users_vehicle(db, world):
    a, b = world
    kind, n = rls_probe._try(db, "authenticated", a["user"], "select * from vehicles where id=%s", (b["vehicle"],))
    assert (kind, n) == ("rows", 0)
    kind, n = rls_probe._try(db, "authenticated", b["user"], "select * from vehicles where id=%s", (b["vehicle"],))
    assert (kind, n) == ("rows", 1)


def test_user_cannot_write_to_other_users_storage_path(db, world):
    a, b = world
    assert rls_probe._try(db, "authenticated", a["user"], "insert into storage.objects(bucket_id,name,owner) values ('uploads',%s,%s)", (f"{b['user']}/x.bin", a["user"]))[0] == "error"
    assert rls_probe._try(db, "authenticated", a["user"], "insert into storage.objects(bucket_id,name,owner) values ('uploads',%s,%s) returning id", (f"{a['user']}/x.bin", a["user"])) == ("rows", 1)


def test_a_missing_policy_would_be_caught_by_the_matrix(db, admin, world):
    """Control for the test itself: drop one policy and add a permissive one, and the matrix must report a breach."""
    a, b = world
    admin.execute('drop policy "own rows" on public.vehicles')
    admin.execute('create policy "oops" on public.vehicles for select to authenticated using (true)')
    res = rls_probe.run(db, a, b)
    assert any(x["table"] == "vehicles" and x["op"] == "select B's rows" for x in res["breaches"])


def test_a_token_without_a_user_sees_nothing(db, world):
    assert rls_probe._try(db, "authenticated", None, "select * from vehicles") == ("rows", 0)
    assert rls_probe._try(db, "anon", None, "select * from vehicles") == ("rows", 0)


def test_a_profile_is_created_at_sign_up(admin):
    import uuid
    u = uuid.uuid4()
    admin.execute("insert into auth.users(id, email, raw_user_meta_data) values (%s,'n@example.test','{\"display_name\":\"Nia\"}')", (u,))
    assert admin.execute("select display_name from profiles where id=%s", (u,)).fetchone()[0] == "Nia"


def test_the_service_role_bypasses_rls_which_is_why_its_key_stays_on_the_server(db, world):
    a, b = world
    with psycopg.connect(db) as c:
        c.execute("set local role service_role")
        assert c.execute("select count(*) from vehicles").fetchone()[0] == 2
