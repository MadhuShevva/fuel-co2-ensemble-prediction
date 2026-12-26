# M7: Accounts and vehicles (Supabase)

**Depends on:** nothing technical (Supabase project). **Used by:** M6, M8, M9.

## Purpose

Let people sign in, keep their own vehicles and reports private, and compare trips of one vehicle over time.

## Status

Not started. Decision taken: Supabase for Auth, Postgres and Storage.

## Scope

In: email-and-password plus one social login, email verification, profile, vehicle CRUD, per-vehicle upload retention setting, account deletion with all data, row-level security on every table.
Out: teams or fleets with several members (listed as an extension), billing, admin dashboards.

## Data model

```
profiles (id uuid pk references auth.users, display_name text, created_at)
vehicles (id uuid pk, owner_id uuid references auth.users, name text, vehicle_class text check in ('Class I - HEV','Class I - ICEV','Class II'),
          fuel_type text default 'petrol', model_year int null, notes text, keep_raw_days int default 0 check (0..30), created_at)
```

`vehicle_class` is what the model needs; the form explains it in plain words ("Class I: cars up to a typical family size; HEV: hybrid; Class II: larger vehicles"). A vehicle that fits none is accepted with a warning that the model has not seen its kind.
`fuel_type` changes the density used to convert litres to grams (petrol 745 g/L, diesel 832 g/L); only petrol vehicles are in the training data, so diesel and others carry the same warning.

Row-level security on every table, including `uploads`, `reports`, `chat_messages`, `column_mappings`:

```sql
alter table vehicles enable row level security;
create policy "own rows" on vehicles for all using (owner_id = auth.uid()) with check (owner_id = auth.uid());
```

Storage buckets `uploads` and `reports` are private; object paths start with the owner id and policies match `(storage.foldername(name))[1] = auth.uid()::text`.
The service-role key is used only by the backend and never reaches the browser.

## Flows

1. Sign up with email: verification mail, then a first-run prompt to add a vehicle or try the sample.
2. Sign in: the browser holds the Supabase session; every API call sends the access token; the backend verifies it against the project's JWKS.
3. Delete account: the backend deletes reports, series, contributions, uploads and messages first, then the user, and returns a receipt of what was deleted.

## Evaluation

| Check | Gate |
|---|---|
| Two-user isolation on every table and bucket, using the anon key and a real token | user A can read, insert, update or delete none of B's rows or objects (SQL tests via `pgTAP` or Python against a test project) |
| Policies exist | a script lists tables in `public` without RLS enabled; the list must be empty (runs in CI against the migration files) |
| Service key never shipped | a build check greps the frontend bundle for the service-role key pattern |
| Delete account | every row and object of the test user is gone (count queries) |
| Sign-up flow | a new user reaches a first report in under 5 minutes in a scripted walkthrough (timed, manual) |

## Acceptance tests

`test_rls_enabled_on_all_public_tables`, `test_user_cannot_read_other_users_vehicle`, `test_user_cannot_write_to_other_users_storage_path`,
`test_vehicle_class_constraint`, `test_account_deletion_cascades`.

## Tasks

1. Create the Supabase project, keep the URL and keys in environment files that are git-ignored (user does this; never pasted into chat) (0.5 day).
2. Migrations in `backend/migrations/*.sql` with tables, constraints, policies, buckets (1 day).
3. Auth dependency and profile endpoints in M6; frontend auth screens in M9 (shared with those modules).
4. Isolation tests and the RLS-presence check in CI (1 day).
5. Account deletion endpoint and receipt (0.5 day).

## Risks

* Free projects pause after a week of inactivity: add a keep-alive check to the deploy notes and tell users the first request may be slow.
* A policy typo exposes data silently: tests are the control.
* Email deliverability on the free tier is limited: allow the social login as an alternative.
