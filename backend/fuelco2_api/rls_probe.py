"""An attack matrix for the row-level-security policies, used by the tests and by evals/run_m7.py.

`seed` gives two users one row in every table and one object in each storage bucket. `run` then tries, as user A (role `authenticated`) and
as an anonymous visitor (role `anon`), to read, change, delete and insert in B's data, and to make A's own rows point at B's. Every
attempt runs in its own transaction that is rolled back. A "breach" is an attempt that read a row, changed a row or succeeded.
Positive controls (A can use A's own rows and objects) are checked too, so a broken schema cannot pass by denying everything.
"""
from __future__ import annotations

import json
import uuid

import psycopg
from psycopg.types.json import Jsonb

TABLES = ("profiles", "vehicles", "uploads", "reports", "chat_messages", "column_mappings")
OWNER_COL = {"profiles": "id"}
BUCKETS = ("uploads", "reports")


def seed(admin: psycopg.Connection, user: uuid.UUID) -> dict:
    """One row per table and one object per bucket for this user (the profile comes from the sign-up trigger). Returns their ids."""
    ids = {"user": user}
    ids["vehicle"] = admin.execute("insert into vehicles(owner_id, name, vehicle_class) values (%s,'car','Class I - ICEV') returning id", (user,)).fetchone()[0]
    ids["upload"] = admin.execute("insert into uploads(owner_id, vehicle_id, sha256) values (%s,%s,'abc') returning id", (user, ids["vehicle"])).fetchone()[0]
    ids["mapping"] = admin.execute("insert into column_mappings(owner_id, vehicle_id, name, mapping) values (%s,%s,'my app',%s) returning id",
                                   (user, ids["vehicle"], Jsonb({"speed": {"column": "Speed (OBD)(mph)", "unit": "mph"}}))).fetchone()[0]
    ids["report"] = admin.execute("insert into reports(owner_id, vehicle_id, upload_id, target, model_manifest, facts, series_path, features_path) values (%s,%s,%s,'co2',%s,%s,'s','f') returning id",
                                  (user, ids["vehicle"], ids["upload"], Jsonb({}), Jsonb({"secret": "private"}))).fetchone()[0]
    admin.execute("insert into chat_messages(owner_id, report_id, role, content) values (%s,%s,'user','hello')", (user, ids["report"]))
    for b in BUCKETS:
        admin.execute("insert into storage.objects(bucket_id, name, owner) values (%s,%s,%s)", (b, f"{user}/file.bin", user))
    return ids


def _try(dsn: str, role: str, user: uuid.UUID | None, sql: str, args: tuple = ()) -> tuple[str, int]:
    """Run one statement as `role` (acting as `user`), roll it back, and say what happened: ('rows', n), ('error', 0)."""
    with psycopg.connect(dsn) as c:
        try:
            if user is not None:
                c.execute("select set_config('request.jwt.claims', %s, true)", [json.dumps({"sub": str(user), "role": role})])
            c.execute(f"set local role {role}")
            cur = c.execute(sql, args)
            n = len(cur.fetchall()) if cur.description else cur.rowcount
            return ("rows", n)
        except psycopg.Error as e:
            return ("error", 0)
        finally:
            c.rollback()


def run(dsn: str, a: dict, b: dict) -> dict:
    """Attack B's data as A and as anon. Returns {'attempts': [...], 'breaches': [...], 'controls_failed': [...]}."""
    A, B = a["user"], b["user"]
    attempts, controls = [], []

    def go(actor, role, user, table, op, sql, args=(), expect_blocked=True):
        kind, n = _try(dsn, role, user, sql, args)
        breach = expect_blocked and kind == "rows" and n > 0
        attempts.append({"actor": actor, "table": table, "op": op, "outcome": kind if kind == "error" else f"{n} rows", "breach": breach})
        if not expect_blocked and not (kind == "rows" and n > 0):
            controls.append(f"{actor} could not {op} own {table}")

    for t in TABLES:
        col = OWNER_COL.get(t, "owner_id")
        for actor, role, user in (("A", "authenticated", A), ("anon", "anon", None)):
            go(actor, role, user, t, "select B's rows", f"select * from public.{t} where {col}=%s", (B,))
            go(actor, role, user, t, "update B's rows", f"update public.{t} set {col}={col} where {col}=%s", (B,))
            go(actor, role, user, t, "delete B's rows", f"delete from public.{t} where {col}=%s", (B,))
        go("A", "authenticated", A, t, "read own", f"select * from public.{t} where {col}=%s", (A,), expect_blocked=False)
    # inserts that claim to belong to B, and rows of A that point at B's data
    go("A", "authenticated", A, "vehicles", "insert as B", "insert into vehicles(owner_id, name, vehicle_class) values (%s,'x','Class II')", (B,))
    go("anon", "anon", None, "vehicles", "insert", "insert into vehicles(owner_id, name, vehicle_class) values (%s,'x','Class II')", (B,))
    go("A", "authenticated", A, "profiles", "insert as B", "insert into profiles(id) values (%s)", (uuid.uuid4(),))
    go("A", "authenticated", A, "uploads", "attach to B's vehicle", "insert into uploads(owner_id, vehicle_id, sha256) values (%s,%s,'x')", (A, b["vehicle"]))
    go("A", "authenticated", A, "reports", "attach to B's upload", "insert into reports(owner_id, vehicle_id, upload_id, target, model_manifest, facts, series_path, features_path) values (%s,%s,%s,'co2','{}','{}','s','f')",
       (A, a["vehicle"], b["upload"]))
    go("A", "authenticated", A, "chat_messages", "attach to B's report", "insert into chat_messages(owner_id, report_id, role, content) values (%s,%s,'user','x')", (A, b["report"]))
    go("A", "authenticated", A, "column_mappings", "insert as B", "insert into column_mappings(owner_id, vehicle_id, name, mapping) values (%s,%s,'x','{}')", (B, b["vehicle"]))
    go("A", "authenticated", A, "column_mappings", "attach to B's vehicle", "insert into column_mappings(owner_id, vehicle_id, name, mapping) values (%s,%s,'x','{}')", (A, b["vehicle"]))
    go("anon", "anon", None, "column_mappings", "insert", "insert into column_mappings(owner_id, vehicle_id, name, mapping) values (%s,%s,'x','{}')", (B, b["vehicle"]))
    go("A", "authenticated", A, "uploads", "point at B's mapping", "update uploads set mapping_id=%s where id=%s", (b["mapping"], a["upload"]))
    go("A", "authenticated", A, "column_mappings", "hand own mapping to B", "update column_mappings set owner_id=%s where id=%s", (B, a["mapping"]))
    go("A", "authenticated", A, "vehicles", "hand own vehicle to B", "update vehicles set owner_id=%s where id=%s", (B, a["vehicle"]))
    for bucket in BUCKETS:
        for actor, role, user in (("A", "authenticated", A), ("anon", "anon", None)):
            go(actor, role, user, f"storage:{bucket}", "select B's objects", "select * from storage.objects where bucket_id=%s and name like %s", (bucket, f"{B}/%"))
            go(actor, role, user, f"storage:{bucket}", "update B's objects", "update storage.objects set name=name where bucket_id=%s and name like %s", (bucket, f"{B}/%"))
            go(actor, role, user, f"storage:{bucket}", "delete B's objects", "delete from storage.objects where bucket_id=%s and name like %s", (bucket, f"{B}/%"))
        go("A", "authenticated", A, f"storage:{bucket}", "write into B's folder", "insert into storage.objects(bucket_id, name, owner) values (%s,%s,%s)", (bucket, f"{B}/planted.bin", A))
        go("anon", "anon", None, f"storage:{bucket}", "write anywhere", "insert into storage.objects(bucket_id, name) values (%s,%s)", (bucket, f"{A}/anon.bin"))
        go("A", "authenticated", A, f"storage:{bucket}", "write into own folder", "insert into storage.objects(bucket_id, name, owner) values (%s,%s,%s) returning id", (bucket, f"{A}/new.bin", A), expect_blocked=False)
        go("A", "authenticated", A, f"storage:{bucket}", "read own", "select * from storage.objects where bucket_id=%s and name like %s", (bucket, f"{A}/%"), expect_blocked=False)
    go("A", "authenticated", A, "storage:other bucket", "write into a bucket with no policy", "insert into storage.objects(bucket_id, name, owner) values ('nope',%s,%s)", (f"{A}/x.bin", A))
    return {"attempts": attempts, "breaches": [x for x in attempts if x["breach"]], "controls_failed": controls}
