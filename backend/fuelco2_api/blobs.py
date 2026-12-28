"""Where uploaded logs and report arrays live: a folder (development, single container) or Supabase Storage (private buckets).

Object names always start with the owner's id, which is what the storage policies in migrations/0002_storage.sql match on.
"""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Protocol

import httpx


class BlobStore(Protocol):
    def put(self, bucket: str, path: str, data: bytes) -> None: ...
    def get(self, bucket: str, path: str) -> bytes | None: ...
    def delete(self, bucket: str, path: str) -> None: ...
    def delete_prefix(self, bucket: str, prefix: str) -> int: ...


class LocalBlobs:
    def __init__(self, root: str | Path):
        self.root = Path(root)

    def _p(self, bucket: str, path: str) -> Path:
        p = (self.root / bucket / path).resolve()
        if not str(p).startswith(str((self.root / bucket).resolve())):
            raise ValueError("path escapes the bucket")
        return p

    def put(self, bucket, path, data):
        p = self._p(bucket, path)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def get(self, bucket, path):
        p = self._p(bucket, path)
        return p.read_bytes() if p.exists() else None

    def delete(self, bucket, path):
        self._p(bucket, path).unlink(missing_ok=True)

    def delete_prefix(self, bucket, prefix):
        d = self._p(bucket, prefix)
        n = sum(1 for f in d.rglob("*") if f.is_file()) if d.exists() else 0
        shutil.rmtree(d, ignore_errors=True)
        return n


class SupabaseBlobs:
    """Supabase Storage over its REST API with the service-role key (server side only). Written from the documented API and checked with a
    mocked transport; it has not been run against a live project."""

    def __init__(self, url: str, service_key: str, client: httpx.Client | None = None, timeout: float = 30.0):
        self.base = url.rstrip("/") + "/storage/v1"
        self.client = client or httpx.Client(timeout=timeout)
        self.headers = {"apikey": service_key, "Authorization": f"Bearer {service_key}"}

    def put(self, bucket, path, data):
        r = self.client.post(f"{self.base}/object/{bucket}/{path}", content=data, headers={**self.headers, "x-upsert": "true", "Content-Type": "application/octet-stream"})
        r.raise_for_status()

    def get(self, bucket, path):
        r = self.client.get(f"{self.base}/object/{bucket}/{path}", headers=self.headers)
        if r.status_code in (400, 404):
            return None
        r.raise_for_status()
        return r.content

    def delete(self, bucket, path):
        self.client.request("DELETE", f"{self.base}/object/{bucket}", json={"prefixes": [path]}, headers=self.headers).raise_for_status()

    def _list(self, bucket: str, prefix: str) -> list[str]:
        """Every object path below prefix (folders are listed with no id and are walked)."""
        out, offset = [], 0
        while True:
            r = self.client.post(f"{self.base}/object/list/{bucket}", json={"prefix": prefix, "limit": 100, "offset": offset}, headers=self.headers)
            r.raise_for_status()
            rows = r.json()
            for row in rows:
                full = f"{prefix.rstrip('/')}/{row['name']}" if prefix else row["name"]
                out.extend(self._list(bucket, full) if row.get("id") is None else [full])
            if len(rows) < 100:
                return out
            offset += 100

    def delete_prefix(self, bucket, prefix):
        paths = self._list(bucket, prefix)
        for i in range(0, len(paths), 100):
            self.client.request("DELETE", f"{self.base}/object/{bucket}", json={"prefixes": paths[i:i + 100]}, headers=self.headers).raise_for_status()
        return len(paths)


def delete_auth_user(url: str, service_key: str, user_id: str, client: httpx.Client | None = None) -> bool:
    """Remove the sign-in account itself (Supabase Auth admin API). Returns True if it was deleted or was already gone."""
    r = (client or httpx.Client(timeout=30.0)).request("DELETE", url.rstrip("/") + f"/auth/v1/admin/users/{user_id}",
                                                      headers={"apikey": service_key, "Authorization": f"Bearer {service_key}"})
    if r.status_code == 404:
        return True
    r.raise_for_status()
    return True
