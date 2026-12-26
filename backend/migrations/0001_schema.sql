-- M7 accounts and vehicles, plus the report tables of M6. Run on a Supabase project (SQL editor or `supabase db push`).
-- Every table in `public` has row-level security enabled and one policy per operation that matches the signed-in user.
-- The backend also filters by owner in every query; RLS is the second lock, not the only one.

-- A person's profile, created by a trigger when Supabase creates the auth user.
create table public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  display_name text not null default '' check (char_length(display_name) <= 80),
  created_at timestamptz not null default now()
);

create table public.vehicles (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users (id) on delete cascade,
  name text not null check (char_length(name) between 1 and 80),
  vehicle_class text not null check (vehicle_class in ('Class I - HEV', 'Class I - ICEV', 'Class II')),
  fuel_type text not null default 'petrol' check (fuel_type in ('petrol', 'diesel', 'other')),
  model_year integer check (model_year between 1980 and 2100),
  notes text not null default '' check (char_length(notes) <= 500),
  keep_raw_days integer not null default 0 check (keep_raw_days between 0 and 30),
  created_at timestamptz not null default now(),
  unique (id, owner_id)            -- lets child tables prove that a vehicle belongs to the same owner
);
create index vehicles_owner on public.vehicles (owner_id, created_at);

-- Child tables reference (id, owner_id) pairs, so a row can never point at another user's vehicle, upload or report,
-- even though foreign-key checks themselves ignore row-level security.
create table public.uploads (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users (id) on delete cascade,
  vehicle_id uuid not null,
  storage_path text,
  original_name_hash text,
  sha256 text not null,
  rows integer,
  status text not null default 'queued' check (status in ('queued', 'validating', 'analysing', 'done', 'failed')),
  problems jsonb not null default '[]',
  cleaning_log jsonb not null default '[]',
  preview jsonb not null default '{}',
  mapping_id text check (char_length(mapping_id) <= 64),   -- becomes a reference to column_mappings in M10
  report_ids jsonb not null default '[]',
  created_at timestamptz not null default now(),
  expires_at timestamptz,
  unique (id, owner_id),
  foreign key (vehicle_id, owner_id) references public.vehicles (id, owner_id) on delete cascade
);
create index uploads_lookup on public.uploads (owner_id, vehicle_id, sha256);

create table public.reports (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users (id) on delete cascade,
  vehicle_id uuid not null,
  upload_id uuid not null,
  target text not null check (target in ('co2', 'fuel')),
  model_manifest jsonb not null,
  facts jsonb not null,
  series_path text not null,
  features_path text not null,
  created_at timestamptz not null default now(),
  unique (id, owner_id),
  foreign key (vehicle_id, owner_id) references public.vehicles (id, owner_id) on delete cascade,
  foreign key (upload_id, owner_id) references public.uploads (id, owner_id) on delete cascade
);
create index reports_lookup on public.reports (owner_id, vehicle_id, created_at desc);

create table public.chat_messages (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users (id) on delete cascade,
  report_id uuid not null,
  role text not null check (role in ('user', 'assistant')),
  content text not null check (char_length(content) <= 4000),
  source text,
  ungrounded jsonb not null default '[]',
  created_at timestamptz not null default now(),
  foreign key (report_id, owner_id) references public.reports (id, owner_id) on delete cascade
);
create index chat_messages_report on public.chat_messages (owner_id, report_id, created_at);

-- Row-level security: a signed-in user sees and changes only rows whose owner is that user. `anon` gets no policy, so it gets nothing.
alter table public.profiles enable row level security;
create policy "own profile" on public.profiles for all to authenticated
  using (id = (select auth.uid())) with check (id = (select auth.uid()));

alter table public.vehicles enable row level security;
create policy "own rows" on public.vehicles for all to authenticated
  using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));

alter table public.uploads enable row level security;
create policy "own rows" on public.uploads for all to authenticated
  using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));

alter table public.reports enable row level security;
create policy "own rows" on public.reports for all to authenticated
  using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));

alter table public.chat_messages enable row level security;
create policy "own rows" on public.chat_messages for all to authenticated
  using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));

-- A profile row appears when a person signs up.
create function public.handle_new_user() returns trigger language plpgsql security definer set search_path = public as $$
begin
  insert into public.profiles (id, display_name) values (new.id, coalesce(new.raw_user_meta_data ->> 'display_name', ''));
  return new;
end $$;
create trigger on_auth_user_created after insert on auth.users for each row execute function public.handle_new_user();
