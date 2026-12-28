"""Static checks on the SQL migrations, run in CI without a database.

The rules come from how row-level-security mistakes happen: a table created and never protected, a policy that applies to everybody,
a policy that is always true, a storage bucket made public, a security-definer function that can be hijacked through the search path.
A clean run does not prove the policies are right; the isolation tests against a database do that. This catches the silent omissions.
"""
from __future__ import annotations

import re
from pathlib import Path

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"


def _statements(sql: str) -> list[str]:
    sql = re.sub(r"--[^\n]*", "", sql)
    return [s.strip() for s in re.split(r";", sql) if s.strip()]


def _name(raw: str) -> str:
    return raw.replace('"', "").lower().removeprefix("public.")


def lint(sql: str) -> list[str]:
    problems: list[str] = []
    # `$$ ... $$` function bodies contain semicolons, so blank them before splitting into statements
    flat = re.sub(r"\$\$.*?\$\$", "$$body$$", sql, flags=re.S)
    tables, rls, policies = set(), set(), {}
    for st in _statements(flat):
        low = " ".join(st.lower().split())
        m = re.match(r"create table (?:if not exists )?((?:public\.)?\"?\w+\"?)\b", low)
        if m and not re.match(r"create table (?:if not exists )?(auth|storage)\.", low):
            tables.add(_name(m.group(1)))
        m = re.match(r"alter table (?:only )?((?:public\.)?\"?\w+\"?) enable row level security", low)
        if m:
            rls.add(_name(m.group(1)))
        m = re.match(r"create policy (?:\"[^\"]*\"|\w+) on ((?:public\.|storage\.)?\"?[\w.]+\"?)(.*)", low)
        if m:
            target, rest = _name(m.group(1)), m.group(2)
            policies.setdefault(target, []).append(rest)
            if not re.search(r"\bto (authenticated|service_role)\b", rest):
                problems.append(f"policy on {target} has no `to authenticated`, so it also applies to anonymous visitors")
            if re.search(r"(using|with check)\s*\(\s*true\s*\)", rest):
                problems.append(f"policy on {target} is always true")
            if target == "storage.objects" and not ("foldername" in rest and "auth.uid" in rest):
                problems.append("a policy on storage.objects does not match the folder against auth.uid()")
            if target != "storage.objects" and "auth.uid" not in rest:
                problems.append(f"policy on {target} never mentions auth.uid()")
        if re.search(r"insert into storage\.buckets", low) and re.search(r"\btrue\b", low.split("values", 1)[-1].split("on conflict")[0]):
            problems.append("a storage bucket is created public")
    for t in sorted(tables - rls):
        problems.append(f"table {t} has no row-level security")
    for t in sorted(tables & rls):
        if t not in policies:
            problems.append(f"table {t} has row-level security but no policy (nobody can use it, probably a mistake)")
    for m in re.finditer(r"create (?:or replace )?function[^$]*?security definer([^$]*)\$\$", sql, flags=re.I | re.S):
        if "search_path" not in m.group(1).lower():
            problems.append("a security definer function does not set search_path")
    return problems


def lint_dir(directory: Path = MIGRATIONS) -> dict:
    files = sorted(p for p in directory.glob("*.sql"))
    text = "\n".join(p.read_text() for p in files)
    return {"files": [p.name for p in files], "problems": lint(text),
            "tables": sorted({_name(m) for m in re.findall(r"create table (?:if not exists )?((?:public\.)?\w+)", text, flags=re.I)})}
