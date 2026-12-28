-- Module 10: a person's saved column choices for a vehicle ("this app's 'Speed (OBD)(mph)' is speed, in mph").
-- Only column NAMES and UNITS are stored (the API validates the shape; the checks here are the second lock): no readings, no file contents.
create table public.column_mappings (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users (id) on delete cascade,
  vehicle_id uuid not null,
  name text not null check (char_length(name) between 1 and 80),
  mapping jsonb not null check (jsonb_typeof(mapping) = 'object' and pg_column_size(mapping) < 8192),
  created_at timestamptz not null default now(),
  unique (id, owner_id),
  foreign key (vehicle_id, owner_id) references public.vehicles (id, owner_id) on delete cascade
);
create index column_mappings_vehicle on public.column_mappings (owner_id, vehicle_id, created_at desc);

alter table public.column_mappings enable row level security;
create policy "own rows" on public.column_mappings for all to authenticated
  using (owner_id = (select auth.uid())) with check (owner_id = (select auth.uid()));

-- uploads.mapping_id was free text in 0001 ("becomes a reference in M10"). Nothing reads it yet, so it becomes the reference now.
alter table public.uploads drop constraint if exists uploads_mapping_id_check;
alter table public.uploads alter column mapping_id type uuid using null::uuid;
alter table public.uploads add foreign key (mapping_id, owner_id) references public.column_mappings (id, owner_id) on delete set null (mapping_id);
