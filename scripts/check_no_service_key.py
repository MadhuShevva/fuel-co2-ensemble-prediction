"""Fail if a built frontend (or any folder given) contains something that looks like a Supabase service-role key or its variable name.

Usage: python scripts/check_no_service_key.py frontend/dist [more folders]
A service-role key is a JWT whose payload says "role":"service_role"; the anon key says "anon" and is meant to be public.
"""
import base64
import json
import re
import sys
from pathlib import Path

JWT = re.compile(rb"eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")
NAMES = (b"SUPABASE_SERVICE_KEY", b"SERVICE_ROLE_KEY", b"service_role_key", b"SUPABASE_JWT_SECRET", b"DATABASE_URL")


def role_of(token: bytes) -> str | None:
    try:
        body = token.split(b".")[1]
        return json.loads(base64.urlsafe_b64decode(body + b"=" * (-len(body) % 4))).get("role")
    except Exception:
        return None


def scan(folder: Path) -> list[str]:
    found = []
    for p in folder.rglob("*"):
        if not p.is_file() or p.stat().st_size > 20_000_000:
            continue
        data = p.read_bytes()
        for m in JWT.finditer(data):
            if role_of(m.group()) == "service_role":
                found.append(f"{p}: a service_role key")
        for n in NAMES:
            if n in data:
                found.append(f"{p}: the name {n.decode()}")
    return found


if __name__ == "__main__":
    bad = [f for d in sys.argv[1:] for f in scan(Path(d))]
    print("\n".join(bad) or "no service key found")
    sys.exit(1 if bad else 0)
