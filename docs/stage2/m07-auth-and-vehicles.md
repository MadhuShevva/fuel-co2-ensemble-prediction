# M7: Accounts and vehicles (Supabase)

> **Status of the code (28 Dec 2026):** this module's code is not on `main`. It is kept, tested, on the branch `archive/stage2-full` (commit `b2a2d6e`). This file is the specification and the record of what was built and what was left open. Paths such as `src/fuelco2/...`, `backend/...`, `frontend/...`, `evals/...` and `make eval-mN` refer to that branch.

**Depends on:** nothing technical (Supabase project). **Used by:** M6, M8, M9.

## Purpose

Let people sign in, keep their own vehicles and reports private, and compare trips of one vehicle over time.

## Status

Built and evaluated on a real PostgreSQL server with a stand-in for Supabase's `auth` and `storage` schemas (see `evals/REPORT.md`). Decision taken: Supabase for Auth, Postgres and Storage.

What exists: `backend/migrations/0001_schema.sql` (profiles, vehicles, uploads, reports, chat_messages, constraints, row-level security, sign-up trigger), `0002_storage.sql` (two private buckets and folder policies), `fuelco2_api/pgstore.py` (the Postgres store; every statement runs under the signed-in user's role so RLS also protects the backend's own queries), `blobs.py` (local folder or Supabase Storage), `migrations_lint.py` and `scripts/check_migrations.py` (static RLS check, runs in CI), `scripts/check_no_service_key.py` (frontend build scan), `rls_probe.py` (the attack matrix), `GET/PATCH /me`, `DELETE /account` with a receipt (also removes the sign-in user when Supabase is configured), `backend/.env.example`.

What differs from the first draft, and why:

* **Composite foreign keys.** Child tables reference `(id, owner_id)` of their parents, so a row cannot point at another user's vehicle, upload or report even when the service role is used by mistake (foreign-key checks ignore RLS).
* **`column_mappings` is not created yet.** It arrives with M10; `uploads.mapping_id` is plain text until then. The lint treats any table added later the same way.
* **Fuel types** are `petrol`, `diesel`, `other`; the API warns for the last two as specified.
* **The backend's second lock.** The spec said RLS protects the browser; the backend uses the service connection. It now also switches to the `authenticated` role per statement, so a forgotten owner filter returns nothing. `mark_interrupted` is the one statement that runs unswitched.
* **Not Supabase itself.** The stand-in copies `auth.uid()`, the three API roles and the storage helpers from Supabase's documentation. A variant of the harness that runs the attack matrix against a real Supabase test project is still to be written and run before launch.
* **Not done here:** frontend auth screens and the social login (M9); the timed sign-up walkthrough; a keep-alive check for free-tier pausing (M11); the frontend-bundle key scan has no bundle to scan before M9.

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
