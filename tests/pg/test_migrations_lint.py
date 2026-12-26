"""The static check on the SQL files: clean on the real migrations, and it must catch each mistake it exists for."""
import pytest

from fuelco2_api.migrations_lint import lint, lint_dir

GOOD = """
create table public.t (id uuid primary key, owner_id uuid not null);
alter table public.t enable row level security;
create policy "own" on public.t for all to authenticated using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));
"""


def test_the_real_migrations_are_clean():
    r = lint_dir()
    assert r["problems"] == [] and r["files"] == ["0001_schema.sql", "0002_storage.sql", "0003_column_mappings.sql"]
    assert set(r["tables"]) == {"profiles", "vehicles", "uploads", "reports", "chat_messages", "column_mappings"}


def test_the_good_example_is_clean():
    assert lint(GOOD) == []


@pytest.mark.parametrize("sql,needle", [
    (GOOD + "create table public.u (id uuid primary key, owner_id uuid);", "table u has no row-level security"),
    ("create table public.u (id uuid primary key); alter table public.u enable row level security;", "no policy"),
    (GOOD.replace(" to authenticated", ""), "anonymous visitors"),
    (GOOD.replace("using (owner_id = (select auth.uid()))", "using (true)"), "always true"),
    (GOOD.replace("owner_id = (select auth.uid())", "owner_id is not null"), "never mentions auth.uid"),
    (GOOD + "insert into storage.buckets (id, name, public) values ('x','x', true);", "public"),
    (GOOD + 'create policy "p" on storage.objects for all to authenticated using (bucket_id = \'x\');', "folder"),
    (GOOD + "create function f() returns trigger language plpgsql security definer as $$ begin return new; end $$;", "search_path"),
])
def test_each_mistake_is_caught(sql, needle):
    assert any(needle in p for p in lint(sql)), lint(sql)


def test_comments_and_quoted_names_do_not_fool_it():
    assert lint("-- create table public.fake (id int);\n" + GOOD) == []
    assert lint('create table public."Quoted" (id int);') != []
