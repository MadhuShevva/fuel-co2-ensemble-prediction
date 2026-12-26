"""Fail if a migration leaves a public table without row-level security or with an unsafe policy. Runs in CI without a database."""
import sys

sys.path.insert(0, "backend")
from fuelco2_api.migrations_lint import lint_dir  # noqa: E402

r = lint_dir()
print(f"{len(r['files'])} migration files, {len(r['tables'])} tables: {', '.join(r['tables'])}")
for p in r["problems"]:
    print("PROBLEM:", p)
sys.exit(1 if r["problems"] else 0)
