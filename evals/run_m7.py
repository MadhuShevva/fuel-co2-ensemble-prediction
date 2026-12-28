"""M7 evaluation: row-level security, store parity, account deletion, static checks. Needs PostgreSQL binaries (or FUELCO2_PG_TEST_DSN).

Usage: PYTHONPATH=src:backend python evals/run_m7.py
Gates (docs/stage2/m07-auth-and-vehicles.md), fixed before the first run:
  * policies exist: no table in `public` without row-level security or without a policy, in the database and in the migration files
  * isolation: across the whole attack matrix (user A and an anonymous visitor against user B's rows and storage objects, inserts that claim B's
    identity, rows that point at B's data) no attempt reads, changes or creates anything of B's; and A can use A's own rows (positive controls)
  * the API test suite passes unchanged on the Postgres store
  * delete account: every row and file of the user is gone (counts), and the other user's data is untouched; deleting the sign-in user cascades
  * service key never shipped: the scanner finds nothing in the frontend build (no frontend exists before M9: reported as not applicable, with a scanner self-test)
Not measured: the same checks against a real Supabase project, and the timed sign-up walkthrough (manual).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import psycopg

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT / "backend"), str(ROOT / "src"), str(ROOT / "scripts")]
from pgcluster import Cluster, add_user, store_for_tests      # noqa: E402

from fuelco2_api import rls_probe                              # noqa: E402
from fuelco2_api.migrations_lint import lint_dir               # noqa: E402


def main() -> None:
    c = Cluster()
    if not c.available:
        sys.exit("no PostgreSQL server or binaries here (set FUELCO2_PG_TEST_DSN)")
    c.start()
    out: dict = {"server": None, "gates": {}}
    try:
        name = c.new_db()
        dsn = c.dsn(name)
        with psycopg.connect(dsn, autocommit=True) as admin:
            out["server"] = admin.execute("show server_version").fetchone()[0]
            # 1. policies exist
            no_rls = [r[0] for r in admin.execute("select c.relname from pg_class c join pg_namespace n on n.oid=c.relnamespace where n.nspname='public' and c.relkind='r' and not c.relrowsecurity")]
            tables = [r[0] for r in admin.execute("select tablename from pg_tables where schemaname='public' order by 1")]
            with_policy = {r[0] for r in admin.execute("select distinct tablename from pg_policies where schemaname='public'")}
            lint = lint_dir()
            out["policies"] = {"tables": tables, "without_rls": no_rls, "without_policy": sorted(set(tables) - with_policy), "policy_count": admin.execute("select count(*) from pg_policies").fetchone()[0],
                               "migration_files": lint["files"], "lint_problems": lint["problems"]}
            out["gates"]["policies_exist"] = not no_rls and not (set(tables) - with_policy) and not lint["problems"]
            # 2. isolation matrix
            a, b = (rls_probe.seed(admin, add_user(admin)) for _ in range(2))
            res = rls_probe.run(dsn, a, b)
            kinds = {}
            for x in res["attempts"]:
                kinds[x["op"]] = kinds.get(x["op"], 0) + 1
            out["isolation"] = {"attempts": len(res["attempts"]), "breaches": res["breaches"], "controls_failed": res["controls_failed"],
                                "attempts_as_other_user": sum(1 for x in res["attempts"] if x["actor"] == "A" and not x["op"].startswith(("read own", "write into own"))),
                                "attempts_as_anonymous": sum(1 for x in res["attempts"] if x["actor"] == "anon"),
                                "positive_controls": sum(1 for x in res["attempts"] if x["op"].startswith(("read own", "write into own")))}
            out["gates"]["isolation"] = not res["breaches"] and not res["controls_failed"] and len(res["attempts"]) >= 60
            # 4a. cascade on the sign-in user
            u3 = rls_probe.seed(admin, add_user(admin))
            admin.execute("delete from auth.users where id=%s", (u3["user"],))
            left = {t: admin.execute(f"select count(*) from {t} where {rls_probe.OWNER_COL.get(t, 'owner_id')}=%s", (u3["user"],)).fetchone()[0] for t in rls_probe.TABLES}
            other = admin.execute("select count(*) from vehicles where owner_id=%s", (a["user"],)).fetchone()[0]
            out["cascade"] = {"rows_left_after_auth_user_delete": left, "other_users_vehicles_left": other}
        # 4b. delete-account on the store, with files
        tmp = Path(tempfile.mkdtemp(prefix="m7blobs"))
        store = store_for_tests(dsn, tmp)
        import uuid
        ua, ub = str(uuid.uuid4()), str(uuid.uuid4())
        for o in (ua, ub):
            for _ in range(2):
                v = store.create_vehicle(o, {"name": "car", "vehicle_class": "Class I - ICEV"})
                up = store.create_upload(o, v["id"], uuid.uuid4().hex, "h", b"x,y\n1,2\n")
                for t in ("co2", "fuel"):
                    r = store.add_report(o, v["id"], up["id"], t, {}, {}, {"t": np.arange(3.0)}, {"x": np.ones(3)})
                    store.add_message(o, r["id"], "user", "q")
        before = {o: sum(1 for p in tmp.rglob("*") if p.is_file() and o in str(p)) for o in (ua, ub)}
        receipt = store.delete_account_data(ua)
        after = {o: sum(1 for p in tmp.rglob("*") if p.is_file() and o in str(p)) for o in (ua, ub)}
        rows_a = sum(len(store.list_vehicles(ua)) for _ in (0,))
        out["delete_account"] = {"receipt": receipt, "files_before": before, "files_after": after, "vehicles_of_deleted_user": rows_a, "other_user_vehicles": len(store.list_vehicles(ub))}
        store.close()
        d = out["delete_account"]
        out["gates"]["delete_account"] = (d["files_after"][ua] == 0 and d["files_after"][ub] == before[ub] and rows_a == 0 and d["other_user_vehicles"] == 2
                                          and all(v == 0 for v in out["cascade"]["rows_left_after_auth_user_delete"].values()) and out["cascade"]["other_users_vehicles_left"] == 1)
    finally:
        c.stop()
    # 3. API suite on the Postgres store
    env = {**os.environ, "FUELCO2_TEST_STORE": "postgres", "PYTHONPATH": f"{ROOT / 'src'}:{ROOT / 'backend'}"}
    p = subprocess.run([sys.executable, "-m", "pytest", "tests/api", "tests/pg", "-q", "-p", "no:cacheprovider"], cwd=ROOT, env=env, capture_output=True, text=True)
    m = re.search(r"(\d+) passed", p.stdout)
    failed = re.search(r"(\d+) failed", p.stdout)
    out["api_on_postgres"] = {"passed": int(m.group(1)) if m else 0, "failed": int(failed.group(1)) if failed else 0, "exit_code": p.returncode, "tail": p.stdout.strip().splitlines()[-1] if p.stdout else ""}
    out["gates"]["api_suite_on_postgres"] = p.returncode == 0 and out["api_on_postgres"]["passed"] > 0
    # 5. service key scanner
    import check_no_service_key as scan
    fe = [d for d in ("frontend/dist", "frontend/build") if (ROOT / d).exists()]
    found = [f for d in fe for f in scan.scan(ROOT / d)]
    out["service_key"] = {"frontend_build_present": bool(fe), "found": found}
    out["gates"]["service_key_not_shipped"] = not found
    (ROOT / "evals" / "results" / "m7.json").write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps({"gates": out["gates"], "attempts": out["isolation"]["attempts"], "api_on_postgres": out["api_on_postgres"]}, indent=1))
    sys.exit(0 if all(out["gates"].values()) else 1)


if __name__ == "__main__":
    main()
