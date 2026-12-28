"""Report store. `Store` is the interface the routes use; `LocalStore` is the SQLite-and-files implementation used for
development, tests and a single-container deployment. Module 7 adds a Supabase (Postgres and Storage) implementation behind the
same interface, with row-level security as the second lock.

Every method takes the owner id and filters by it. A row that belongs to someone else is indistinguishable from a row that does not
exist (the method returns None), so a route cannot leak by forgetting a check.
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol

SCHEMA = """
create table if not exists profiles (id text primary key, display_name text not null default '', created_at text not null);
create table if not exists vehicles (id text primary key, owner_id text not null, name text not null, vehicle_class text not null,
  fuel_type text not null default 'petrol', model_year integer, notes text not null default '', keep_raw_days integer not null default 0, created_at text not null);
create table if not exists uploads (id text primary key, owner_id text not null, vehicle_id text not null, storage_path text, original_name_hash text,
  sha256 text not null, rows integer, status text not null, problems text not null default '[]', cleaning_log text not null default '[]', preview text not null default '{}',
  mapping_id text, report_ids text not null default '[]', created_at text not null, expires_at text);
create table if not exists column_mappings (id text primary key, owner_id text not null, vehicle_id text not null, name text not null, mapping text not null, created_at text not null);
create table if not exists reports (id text primary key, owner_id text not null, vehicle_id text not null, upload_id text not null, target text not null,
  model_manifest text not null, facts text not null, series_path text not null, features_path text not null, created_at text not null);
create table if not exists messages (id text primary key, report_id text not null, owner_id text not null, role text not null, content text not null,
  source text, ungrounded text not null default '[]', created_at text not null);
create index if not exists ix_uploads_owner on uploads(owner_id, vehicle_id, sha256);
create index if not exists ix_mappings_owner on column_mappings(owner_id, vehicle_id, created_at);
create index if not exists ix_reports_owner on reports(owner_id, vehicle_id, created_at);
create index if not exists ix_messages_report on messages(report_id, owner_id, created_at);
"""

VEHICLE_FIELDS = ("name", "vehicle_class", "fuel_type", "model_year", "notes", "keep_raw_days")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id() -> str:
    return uuid.uuid4().hex


class Store(Protocol):
    def get_profile(self, owner: str) -> dict | None: ...
    def update_profile(self, owner: str, display_name: str) -> dict: ...
    def create_vehicle(self, owner: str, data: dict) -> dict: ...
    def list_vehicles(self, owner: str) -> list[dict]: ...
    def get_vehicle(self, owner: str, vid: str) -> dict | None: ...
    def update_vehicle(self, owner: str, vid: str, changes: dict) -> dict | None: ...
    def delete_vehicle(self, owner: str, vid: str) -> bool: ...
    def create_upload(self, owner: str, vehicle_id: str, sha256: str, original_name_hash: str, data: bytes | None) -> dict: ...
    def get_upload(self, owner: str, uid: str) -> dict | None: ...
    def find_upload(self, owner: str, vehicle_id: str, sha256: str, mapping_id: str | None = None) -> dict | None: ...
    def create_mapping(self, owner: str, vehicle_id: str, name: str, mapping: dict) -> dict | None: ...
    def list_mappings(self, owner: str, vehicle_id: str) -> list[dict]: ...
    def get_mapping(self, owner: str, mid: str) -> dict | None: ...
    def delete_mapping(self, owner: str, mid: str) -> bool: ...
    def update_upload(self, owner: str, uid: str, **fields) -> None: ...
    def read_upload_bytes(self, owner: str, uid: str) -> bytes | None: ...
    def drop_upload_bytes(self, owner: str, uid: str) -> None: ...
    def add_report(self, owner: str, vehicle_id: str, upload_id: str, target: str, manifest: dict, facts: dict, series: dict, features: dict) -> dict: ...
    def get_report(self, owner: str, rid: str) -> dict | None: ...
    def list_reports(self, owner: str, vehicle_id: str) -> list[dict]: ...
    def load_arrays(self, owner: str, rid: str, kind: str) -> dict | None: ...
    def delete_report(self, owner: str, rid: str) -> bool: ...
    def add_message(self, owner: str, report_id: str, role: str, content: str, source: str | None = None, ungrounded: list | None = None) -> dict: ...
    def list_messages(self, owner: str, report_id: str, limit: int | None = None) -> list[dict]: ...
    def delete_account_data(self, owner: str) -> dict: ...
    def mark_interrupted(self) -> int: ...
    def ping(self) -> bool: ...


class LocalStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = self.root / "store.sqlite"
        self._lock = threading.Lock()
        with self._conn() as c:
            c.executescript(SCHEMA)

    # -- plumbing -----------------------------------------------------------------------
    def _conn(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.db, timeout=30, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("pragma journal_mode=wal")
        return c

    def _q(self, sql: str, args: tuple = (), one: bool = False):
        with self._lock, self._conn() as c:
            cur = c.execute(sql, args)
            rows = [dict(r) for r in cur.fetchall()]
        return (rows[0] if rows else None) if one else rows

    def _x(self, sql: str, args: tuple = ()) -> int:
        with self._lock, self._conn() as c:
            return c.execute(sql, args).rowcount

    def _dir(self, owner: str, kind: str) -> Path:
        d = self.root / "files" / owner / kind
        d.mkdir(parents=True, exist_ok=True)
        return d

    @staticmethod
    def _jload(row: dict | None, *keys: str) -> dict | None:
        if row is None:
            return None
        for k in keys:
            row[k] = json.loads(row[k])
        return row

    # -- profile ------------------------------------------------------------------------
    def get_profile(self, owner):
        return self._q("select id, display_name, created_at from profiles where id=?", (owner,), one=True)

    def update_profile(self, owner, display_name):
        self._x("insert into profiles(id, display_name, created_at) values (?,?,?) on conflict(id) do update set display_name=excluded.display_name", (owner, display_name, now()))
        return self.get_profile(owner)

    # -- vehicles -----------------------------------------------------------------------
    def create_vehicle(self, owner, data):
        vid = new_id()
        self._x("insert into vehicles(id, owner_id, name, vehicle_class, fuel_type, model_year, notes, keep_raw_days, created_at) values (?,?,?,?,?,?,?,?,?)",
                (vid, owner, data["name"], data["vehicle_class"], data.get("fuel_type", "petrol"), data.get("model_year"), data.get("notes", ""),
                 int(data.get("keep_raw_days", 0)), now()))
        return self.get_vehicle(owner, vid)

    def list_vehicles(self, owner):
        return self._q("select * from vehicles where owner_id=? order by created_at, id", (owner,))

    def get_vehicle(self, owner, vid):
        return self._q("select * from vehicles where id=? and owner_id=?", (vid, owner), one=True)

    def update_vehicle(self, owner, vid, changes):
        changes = {k: v for k, v in changes.items() if k in VEHICLE_FIELDS}
        if changes and self._x(f"update vehicles set {', '.join(k + '=?' for k in changes)} where id=? and owner_id=?", (*changes.values(), vid, owner)) == 0:
            return None
        return self.get_vehicle(owner, vid)

    def delete_vehicle(self, owner, vid):
        if not self.get_vehicle(owner, vid):
            return False
        for r in self.list_reports(owner, vid):
            self.delete_report(owner, r["id"])
        for u in self._q("select id from uploads where owner_id=? and vehicle_id=?", (owner, vid)):
            self.drop_upload_bytes(owner, u["id"])
        self._x("delete from uploads where owner_id=? and vehicle_id=?", (owner, vid))
        self._x("delete from column_mappings where owner_id=? and vehicle_id=?", (owner, vid))
        return self._x("delete from vehicles where id=? and owner_id=?", (vid, owner)) > 0

    # -- uploads ------------------------------------------------------------------------
    def create_upload(self, owner, vehicle_id, sha256, original_name_hash, data):
        if not self.get_vehicle(owner, vehicle_id):
            raise ValueError("vehicle does not belong to this owner")
        uid = new_id()
        path = None
        if data is not None:
            p = self._dir(owner, "uploads") / f"{uid}.bin"
            p.write_bytes(data)
            path = str(p.relative_to(self.root))
        self._x("insert into uploads(id, owner_id, vehicle_id, storage_path, original_name_hash, sha256, status, created_at, expires_at) values (?,?,?,?,?,?,?,?,?)",
                (uid, owner, vehicle_id, path, original_name_hash, sha256, "queued", now(), (datetime.now(timezone.utc) + timedelta(days=30)).isoformat(timespec="seconds")))
        return self.get_upload(owner, uid)

    def get_upload(self, owner, uid):
        return self._jload(self._q("select * from uploads where id=? and owner_id=?", (uid, owner), one=True), "problems", "cleaning_log", "preview", "report_ids")

    def find_upload(self, owner, vehicle_id, sha256, mapping_id=None):
        """The same file with the same column choice is the same upload; the same file read with another mapping is a new analysis."""
        return self._jload(self._q("select * from uploads where owner_id=? and vehicle_id=? and sha256=? and status='done' and coalesce(mapping_id,'')=? order by created_at desc limit 1",
                                   (owner, vehicle_id, sha256, mapping_id or ""), one=True), "problems", "cleaning_log", "preview", "report_ids")

    def update_upload(self, owner, uid, **fields):
        for k in ("problems", "cleaning_log", "preview", "report_ids"):
            if k in fields:
                fields[k] = json.dumps(fields[k])
        self._x(f"update uploads set {', '.join(k + '=?' for k in fields)} where id=? and owner_id=?", (*fields.values(), uid, owner))

    def read_upload_bytes(self, owner, uid):
        row = self._q("select storage_path from uploads where id=? and owner_id=?", (uid, owner), one=True)
        return (self.root / row["storage_path"]).read_bytes() if row and row["storage_path"] and (self.root / row["storage_path"]).exists() else None

    def drop_upload_bytes(self, owner, uid):
        row = self._q("select storage_path from uploads where id=? and owner_id=?", (uid, owner), one=True)
        if row and row["storage_path"]:
            (self.root / row["storage_path"]).unlink(missing_ok=True)
            self._x("update uploads set storage_path=null where id=? and owner_id=?", (uid, owner))

    # -- column mappings (module 10): names and units only, never values -----------------
    def create_mapping(self, owner, vehicle_id, name, mapping):
        if not self.get_vehicle(owner, vehicle_id):
            return None
        mid = new_id()
        self._x("insert into column_mappings(id, owner_id, vehicle_id, name, mapping, created_at) values (?,?,?,?,?,?)", (mid, owner, vehicle_id, name, json.dumps(mapping), now()))
        return self.get_mapping(owner, mid)

    def list_mappings(self, owner, vehicle_id):
        rows = self._q("select * from column_mappings where owner_id=? and vehicle_id=? order by created_at desc, id", (owner, vehicle_id))
        return [self._jload(r, "mapping") for r in rows]

    def get_mapping(self, owner, mid):
        return self._jload(self._q("select * from column_mappings where id=? and owner_id=?", (mid, owner), one=True), "mapping")

    def delete_mapping(self, owner, mid):
        return self._x("delete from column_mappings where id=? and owner_id=?", (mid, owner)) > 0

    # -- reports ------------------------------------------------------------------------
    def add_report(self, owner, vehicle_id, upload_id, target, manifest, facts, series, features):
        import numpy as np
        if not self.get_vehicle(owner, vehicle_id) or not self.get_upload(owner, upload_id):
            raise ValueError("vehicle or upload does not belong to this owner")
        rid = new_id()
        d = self._dir(owner, "reports")
        sp, fp = d / f"{rid}.series.npz", d / f"{rid}.features.npz"
        np.savez_compressed(sp, **series)
        np.savez_compressed(fp, **features)
        self._x("insert into reports(id, owner_id, vehicle_id, upload_id, target, model_manifest, facts, series_path, features_path, created_at) values (?,?,?,?,?,?,?,?,?,?)",
                (rid, owner, vehicle_id, upload_id, target, json.dumps(manifest), json.dumps(facts), str(sp.relative_to(self.root)), str(fp.relative_to(self.root)), now()))
        return self.get_report(owner, rid)

    def get_report(self, owner, rid):
        return self._jload(self._q("select * from reports where id=? and owner_id=?", (rid, owner), one=True), "model_manifest", "facts")

    def list_reports(self, owner, vehicle_id):
        rows = self._q("select * from reports where owner_id=? and vehicle_id=? order by created_at desc, id", (owner, vehicle_id))
        return [self._jload(r, "model_manifest", "facts") for r in rows]

    def load_arrays(self, owner, rid, kind):
        import numpy as np
        row = self._q("select series_path, features_path from reports where id=? and owner_id=?", (rid, owner), one=True)
        if not row:
            return None
        p = self.root / row["series_path" if kind == "series" else "features_path"]
        if not p.exists():
            return None
        with np.load(p, allow_pickle=False) as z:
            return {k: z[k] for k in z.files}

    def delete_report(self, owner, rid):
        row = self._q("select series_path, features_path from reports where id=? and owner_id=?", (rid, owner), one=True)
        if not row:
            return False
        for k in ("series_path", "features_path"):
            (self.root / row[k]).unlink(missing_ok=True)
        self._x("delete from messages where report_id=? and owner_id=?", (rid, owner))
        self._x("delete from reports where id=? and owner_id=?", (rid, owner))
        return True

    # -- chat ---------------------------------------------------------------------------
    def add_message(self, owner, report_id, role, content, source=None, ungrounded=None):
        mid = new_id()
        self._x("insert into messages(id, report_id, owner_id, role, content, source, ungrounded, created_at) values (?,?,?,?,?,?,?,?)",
                (mid, report_id, owner, role, content, source, json.dumps(ungrounded or []), now()))
        return {"id": mid, "role": role, "content": content, "source": source}

    def list_messages(self, owner, report_id, limit=None):
        rows = self._q("select id, role, content, source, ungrounded, created_at from messages where report_id=? and owner_id=? order by rowid", (report_id, owner))
        rows = [self._jload(r, "ungrounded") for r in rows]
        return rows[-limit:] if limit else rows

    # -- account ------------------------------------------------------------------------
    def delete_account_data(self, owner):
        """Everything of one user: rows and files. Returns counts, which is the receipt shown to the user."""
        counts = {t: self._q(f"select count(*) as n from {t} where owner_id=?", (owner,), one=True)["n"] for t in ("vehicles", "uploads", "reports", "messages", "column_mappings")}
        for t in ("messages", "reports", "column_mappings", "uploads", "vehicles"):
            self._x(f"delete from {t} where owner_id=?", (owner,))
        self._x("delete from profiles where id=?", (owner,))
        shutil.rmtree(self.root / "files" / owner, ignore_errors=True)
        return counts

    def ping(self) -> bool:
        """Is the database reachable? (used by /health)"""
        self._q("select 1")
        return True

    def mark_interrupted(self):
        """After a restart, jobs that were running cannot continue: say so instead of leaving them 'analysing' forever."""
        prob = json.dumps([{"code": "internal", "severity": "error", "message": "The analysis was interrupted by a restart. Please upload the file again."}])
        return self._x("update uploads set status='failed', problems=? where status in ('queued','validating','analysing')", (prob,))
