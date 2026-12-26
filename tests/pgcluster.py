"""A throwaway PostgreSQL server for the database tests.

Uses the server given in FUELCO2_PG_TEST_DSN (a superuser connection string to a server whose databases may be created and dropped),
or else starts a private one in a temporary folder from the PostgreSQL binaries on this machine, and stops it afterwards. When neither
exists the database tests are skipped, not failed. Every test gets its own database copied from a template that holds the Supabase
stand-in and the real migrations.
"""
from __future__ import annotations

import glob
import os
import shutil
import socket
import subprocess
import tempfile
import uuid
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS = ROOT / "backend" / "migrations"
SHIM = MIGRATIONS / "_test" / "supabase_shim.sql"


def _bin_dir() -> Path | None:
    hits = sorted(glob.glob("/usr/lib/postgresql/*/bin/initdb"))
    return Path(hits[-1]).parent if hits else None


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Cluster:
    def __init__(self):
        self.dsn_base = os.environ.get("FUELCO2_PG_TEST_DSN")
        self.proc_dir = None
        self.bin = None
        self.template = f"tpl_{uuid.uuid4().hex[:8]}"
        self._run_as: list[str] = []

    @property
    def available(self) -> bool:
        return bool(self.dsn_base) or _bin_dir() is not None

    def start(self):
        if not self.dsn_base:
            self.bin = _bin_dir()
            self.proc_dir = Path(tempfile.mkdtemp(prefix="fuelco2pg"))
            self._run_as = ["runuser", "-u", "postgres", "--"] if os.geteuid() == 0 else []
            if self._run_as:
                shutil.chown(self.proc_dir, user="postgres")
            port = _free_port()
            data = self.proc_dir / "data"
            subprocess.run([*self._run_as, str(self.bin / "initdb"), "-D", str(data), "-A", "trust", "-U", "postgres"], check=True, capture_output=True)
            subprocess.run([*self._run_as, str(self.bin / "pg_ctl"), "-D", str(data), "-o", f"-p {port} -k {self.proc_dir} -c listen_addresses=127.0.0.1 -c fsync=off",
                            "-l", str(self.proc_dir / "log"), "-w", "start"], check=True, capture_output=True)
            self.dsn_base = f"postgresql://postgres@127.0.0.1:{port}"
        with psycopg.connect(self.dsn_base + "/postgres", autocommit=True) as c:
            c.execute(f'create database "{self.template}"')
        with psycopg.connect(self.dsn(self.template), autocommit=True) as c:
            c.execute(SHIM.read_text())
            for f in sorted(MIGRATIONS.glob("*.sql")):
                c.execute(f.read_text())

    def dsn(self, db: str) -> str:
        base = self.dsn_base.rsplit("/", 1)[0] if self.dsn_base.count("/") > 2 else self.dsn_base
        return f"{base}/{db}"

    def new_db(self) -> str:
        name = f"t_{uuid.uuid4().hex[:10]}"
        with psycopg.connect(self.dsn("postgres"), autocommit=True) as c:
            c.execute(f'create database "{name}" template "{self.template}"')
        return name

    def drop_db(self, name: str):
        with psycopg.connect(self.dsn("postgres"), autocommit=True) as c:
            c.execute(f'drop database if exists "{name}" with (force)')

    def stop(self):
        try:
            with psycopg.connect(self.dsn("postgres"), autocommit=True) as c:
                c.execute(f'drop database if exists "{self.template}" with (force)')
        except Exception:
            pass
        if self.proc_dir:
            subprocess.run([*self._run_as, str(self.bin / "pg_ctl"), "-D", str(self.proc_dir / "data"), "-m", "fast", "stop"], capture_output=True)
            shutil.rmtree(self.proc_dir, ignore_errors=True)


def add_user(admin: psycopg.Connection, user: uuid.UUID | None = None, email: str | None = None) -> uuid.UUID:
    """A row in the stand-in auth.users, as Supabase would create at sign-up (the trigger then makes the profile)."""
    user = user or uuid.uuid4()
    admin.execute("insert into auth.users(id, email) values (%s,%s) on conflict do nothing", (user, email or f"{user.hex[:8]}@example.test"))
    return user


def store_for_tests(dsn: str, blobs_root: Path):
    """A PostgresStore that creates the sign-in user (a row in the stand-in auth.users) the first time it sees an owner, as sign-up would."""
    from fuelco2_api.blobs import LocalBlobs
    from fuelco2_api.pgstore import PostgresStore, owner_uuid

    class _Store(PostgresStore):
        _seen: set = set()

        def _run(self, owner, *a, **kw):
            if owner is not None and owner not in self._seen:
                with psycopg.connect(dsn, autocommit=True) as c:
                    add_user(c, owner_uuid(owner))
                self._seen.add(owner)
            return super()._run(owner, *a, **kw)

    s = _Store(dsn, LocalBlobs(blobs_root))
    s._seen = set()
    return s
