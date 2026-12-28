"""PostgreSQL implementation of the Store interface (Supabase Postgres in production).

Two locks, as in the spec of module 7. Every method filters by owner (the same contract as LocalStore). In addition every statement runs
inside a transaction that first switches to the `authenticated` role and sets the user's id as the token claim, so the database's
row-level-security policies apply to the backend's own queries too. A forgotten owner filter therefore returns nothing instead of leaking.
Only `mark_interrupted` runs without that switch, because it touches every user's interrupted jobs; it needs a role that bypasses RLS.

Large arrays (series, features) and raw uploads are objects in a BlobStore, named `<owner uuid>/<id>.<kind>`.
"""
from __future__ import annotations

import io
import json
import uuid
from datetime import datetime, timedelta, timezone

import numpy as np
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from .blobs import BlobStore
from .store import VEHICLE_FIELDS

_DEV_NAMESPACE = uuid.UUID("6f1b6f0e-4b7e-4c47-9a53-0d2f6a1b8c10")
INTERRUPTED = [{"code": "internal", "severity": "error", "message": "The analysis was interrupted by a restart. Please upload the file again."}]


def owner_uuid(owner: str) -> uuid.UUID:
    """Supabase user ids are UUIDs. A development token such as `dev:alice` is mapped to a stable UUID so the same code path runs."""
    try:
        return uuid.UUID(owner)
    except ValueError:
        return uuid.uuid5(_DEV_NAMESPACE, owner)


def _val(v):
    if isinstance(v, uuid.UUID):
        return v.hex
    if isinstance(v, datetime):
        return v.astimezone(timezone.utc).isoformat(timespec="seconds")
    return v


def _row(r: dict | None) -> dict | None:
    return None if r is None else {k: _val(v) for k, v in r.items()}


def _npz(arrays: dict) -> bytes:
    b = io.BytesIO()
    np.savez_compressed(b, **arrays)
    return b.getvalue()


class PostgresStore:
    def __init__(self, dsn: str, blobs: BlobStore, rls_session: bool = True, pool_size: int = 4):
        self.blobs, self.rls_session = blobs, rls_session
        self.pool = ConnectionPool(dsn, min_size=1, max_size=pool_size, kwargs={"row_factory": dict_row}, open=True)

    def close(self):
        self.pool.close()

    # -- plumbing -----------------------------------------------------------------------
    def _run(self, owner: str | None, sql: str, args: tuple = (), one: bool = False, many: bool = True):
        """One statement in one transaction as `owner` (or as the connecting role when owner is None)."""
        with self.pool.connection() as c:
            if owner is not None and self.rls_session:
                c.execute("select set_config('request.jwt.claims', %s, true)", [json.dumps({"sub": str(owner_uuid(owner)), "role": "authenticated"})])
                c.execute("set local role authenticated")
            cur = c.execute(sql, args)
            if cur.description is None:
                return cur.rowcount
            rows = [_row(r) for r in cur.fetchall()]
        return (rows[0] if rows else None) if one else rows

    @staticmethod
    def _id(x: str) -> uuid.UUID | None:
        try:
            return uuid.UUID(x)
        except (ValueError, AttributeError, TypeError):
            return None

    # -- profile ------------------------------------------------------------------------
    def get_profile(self, owner):
        return self._run(owner, "select id, display_name, created_at from profiles where id=%s", (owner_uuid(owner),), one=True)

    def update_profile(self, owner, display_name):
        return self._run(owner, "insert into profiles(id, display_name) values (%s,%s) on conflict (id) do update set display_name=excluded.display_name returning id, display_name, created_at",
                         (owner_uuid(owner), display_name), one=True)

    # -- vehicles -----------------------------------------------------------------------
    def create_vehicle(self, owner, data):
        return self._run(owner, "insert into vehicles(owner_id, name, vehicle_class, fuel_type, model_year, notes, keep_raw_days) values (%s,%s,%s,%s,%s,%s,%s) returning *",
                         (owner_uuid(owner), data["name"], data["vehicle_class"], data.get("fuel_type", "petrol"), data.get("model_year"), data.get("notes", ""),
                          int(data.get("keep_raw_days", 0))), one=True)

    def list_vehicles(self, owner):
        return self._run(owner, "select * from vehicles where owner_id=%s order by created_at, id", (owner_uuid(owner),))

    def get_vehicle(self, owner, vid):
        v = self._id(vid)
        return self._run(owner, "select * from vehicles where id=%s and owner_id=%s", (v, owner_uuid(owner)), one=True) if v else None

    def update_vehicle(self, owner, vid, changes):
        v = self._id(vid)
        changes = {k: x for k, x in changes.items() if k in VEHICLE_FIELDS}
        if v is None:
            return None
        if not changes:
            return self.get_vehicle(owner, vid)
        return self._run(owner, f"update vehicles set {', '.join(k + '=%s' for k in changes)} where id=%s and owner_id=%s returning *", (*changes.values(), v, owner_uuid(owner)), one=True)

    def delete_vehicle(self, owner, vid):
        v = self._id(vid)
        if v is None or not self.get_vehicle(owner, vid):
            return False
        o = owner_uuid(owner)
        for u in self._run(owner, "select id from uploads where owner_id=%s and vehicle_id=%s", (o, v)):
            self.drop_upload_bytes(owner, u["id"])
        for r in self.list_reports(owner, vid):
            self._drop_report_files(owner, r)
        return self._run(owner, "delete from vehicles where id=%s and owner_id=%s", (v, o)) > 0     # reports, uploads and messages follow by cascade

    # -- uploads ------------------------------------------------------------------------
    def create_upload(self, owner, vehicle_id, sha256, original_name_hash, data):
        o, uid = owner_uuid(owner), uuid.uuid4()
        path = None
        if data is not None:
            path = f"{o}/{uid.hex}.bin"
            self.blobs.put("uploads", path, data)
        expires = datetime.now(timezone.utc) + timedelta(days=30)
        self._run(owner, "insert into uploads(id, owner_id, vehicle_id, storage_path, original_name_hash, sha256, status, expires_at) values (%s,%s,%s,%s,%s,%s,'queued',%s)",
                  (uid, o, self._id(vehicle_id), path, original_name_hash, sha256, expires))
        return self.get_upload(owner, uid.hex)

    def get_upload(self, owner, uid):
        u = self._id(uid)
        return self._run(owner, "select * from uploads where id=%s and owner_id=%s", (u, owner_uuid(owner)), one=True) if u else None

    def find_upload(self, owner, vehicle_id, sha256, mapping_id=None):
        v, m = self._id(vehicle_id), self._id(mapping_id) if mapping_id else None
        return self._run(owner, "select * from uploads where owner_id=%s and vehicle_id=%s and sha256=%s and status='done' and mapping_id is not distinct from %s "
                                "order by created_at desc limit 1", (owner_uuid(owner), v, sha256, m), one=True) if v else None

    def update_upload(self, owner, uid, **fields):
        for k in ("problems", "cleaning_log", "preview", "report_ids"):
            if k in fields:
                fields[k] = Jsonb(fields[k])
        self._run(owner, f"update uploads set {', '.join(k + '=%s' for k in fields)} where id=%s and owner_id=%s", (*fields.values(), self._id(uid), owner_uuid(owner)))

    def read_upload_bytes(self, owner, uid):
        row = self.get_upload(owner, uid)
        return self.blobs.get("uploads", row["storage_path"]) if row and row["storage_path"] else None

    def drop_upload_bytes(self, owner, uid):
        row = self.get_upload(owner, uid)
        if row and row["storage_path"]:
            self.blobs.delete("uploads", row["storage_path"])
            self._run(owner, "update uploads set storage_path=null where id=%s and owner_id=%s", (self._id(uid), owner_uuid(owner)))

    # -- column mappings (module 10): names and units only, never values -----------------
    def create_mapping(self, owner, vehicle_id, name, mapping):
        v = self._id(vehicle_id)
        if v is None or not self.get_vehicle(owner, vehicle_id):
            return None
        return self._run(owner, "insert into column_mappings(owner_id, vehicle_id, name, mapping) values (%s,%s,%s,%s) returning *", (owner_uuid(owner), v, name, Jsonb(mapping)), one=True)

    def list_mappings(self, owner, vehicle_id):
        v = self._id(vehicle_id)
        return self._run(owner, "select * from column_mappings where owner_id=%s and vehicle_id=%s order by created_at desc, id", (owner_uuid(owner), v)) if v else []

    def get_mapping(self, owner, mid):
        m = self._id(mid)
        return self._run(owner, "select * from column_mappings where id=%s and owner_id=%s", (m, owner_uuid(owner)), one=True) if m else None

    def delete_mapping(self, owner, mid):
        m = self._id(mid)
        return bool(m) and self._run(owner, "delete from column_mappings where id=%s and owner_id=%s", (m, owner_uuid(owner))) > 0

    # -- reports ------------------------------------------------------------------------
    def add_report(self, owner, vehicle_id, upload_id, target, manifest, facts, series, features):
        o, rid = owner_uuid(owner), uuid.uuid4()
        sp, fp = f"{o}/{rid.hex}.series.npz", f"{o}/{rid.hex}.features.npz"
        self.blobs.put("reports", sp, _npz(series))
        self.blobs.put("reports", fp, _npz(features))
        try:
            self._run(owner, "insert into reports(id, owner_id, vehicle_id, upload_id, target, model_manifest, facts, series_path, features_path) values (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                      (rid, o, self._id(vehicle_id), self._id(upload_id), target, Jsonb(manifest), Jsonb(facts), sp, fp))
        except Exception:
            self.blobs.delete("reports", sp)
            self.blobs.delete("reports", fp)
            raise
        return self.get_report(owner, rid.hex)

    def get_report(self, owner, rid):
        r = self._id(rid)
        return self._run(owner, "select * from reports where id=%s and owner_id=%s", (r, owner_uuid(owner)), one=True) if r else None

    def list_reports(self, owner, vehicle_id):
        v = self._id(vehicle_id)
        return self._run(owner, "select * from reports where owner_id=%s and vehicle_id=%s order by created_at desc, id", (owner_uuid(owner), v)) if v else []

    def load_arrays(self, owner, rid, kind):
        row = self.get_report(owner, rid)
        if not row:
            return None
        raw = self.blobs.get("reports", row["series_path" if kind == "series" else "features_path"])
        if raw is None:
            return None
        with np.load(io.BytesIO(raw), allow_pickle=False) as z:
            return {k: z[k] for k in z.files}

    def _drop_report_files(self, owner, row):
        for k in ("series_path", "features_path"):
            self.blobs.delete("reports", row[k])

    def delete_report(self, owner, rid):
        row = self.get_report(owner, rid)
        if not row:
            return False
        self._drop_report_files(owner, row)
        return self._run(owner, "delete from reports where id=%s and owner_id=%s", (self._id(rid), owner_uuid(owner))) > 0     # messages follow by cascade

    # -- chat ---------------------------------------------------------------------------
    def add_message(self, owner, report_id, role, content, source=None, ungrounded=None):
        r = self._run(owner, "insert into chat_messages(owner_id, report_id, role, content, source, ungrounded) values (%s,%s,%s,%s,%s,%s) returning id, role, content, source",
                      (owner_uuid(owner), self._id(report_id), role, content, source, Jsonb(ungrounded or [])), one=True)
        return r

    def list_messages(self, owner, report_id, limit=None):
        r = self._id(report_id)
        rows = self._run(owner, "select id, role, content, source, ungrounded, created_at from chat_messages where report_id=%s and owner_id=%s order by created_at, id", (r, owner_uuid(owner))) if r else []
        return rows[-limit:] if limit else rows

    # -- account ------------------------------------------------------------------------
    def delete_account_data(self, owner):
        """Every row and object of one user, and the receipt (counts) shown to them. The sign-in account itself is removed by the caller."""
        o = owner_uuid(owner)
        counts = {t: self._run(owner, f"select count(*) as n from {t} where owner_id=%s", (o,), one=True)["n"] for t in ("vehicles", "uploads", "reports")}
        counts["messages"] = self._run(owner, "select count(*) as n from chat_messages where owner_id=%s", (o,), one=True)["n"]
        counts["column_mappings"] = self._run(owner, "select count(*) as n from column_mappings where owner_id=%s", (o,), one=True)["n"]
        counts["objects"] = self.blobs.delete_prefix("uploads", str(o)) + self.blobs.delete_prefix("reports", str(o))
        self._run(owner, "delete from vehicles where owner_id=%s", (o,))        # uploads, reports and messages follow by cascade
        self._run(owner, "delete from profiles where id=%s", (o,))
        return counts

    def ping(self) -> bool:
        self._run(None, "select 1")
        return True

    def mark_interrupted(self):
        return self._run(None, "update uploads set status='failed', problems=%s where status in ('queued','validating','analysing')", (Jsonb(INTERRUPTED),))
