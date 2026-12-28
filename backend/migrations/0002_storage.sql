-- Private buckets for uploaded logs and report files. Object paths start with the owner's id: <owner uuid>/<file>.
insert into storage.buckets (id, name, public) values ('uploads', 'uploads', false), ('reports', 'reports', false)
  on conflict (id) do update set public = false;

create policy "uploads: own folder" on storage.objects for all to authenticated
  using (bucket_id = 'uploads' and (storage.foldername(name))[1] = (select auth.uid())::text)
  with check (bucket_id = 'uploads' and (storage.foldername(name))[1] = (select auth.uid())::text);

create policy "reports: own folder" on storage.objects for all to authenticated
  using (bucket_id = 'reports' and (storage.foldername(name))[1] = (select auth.uid())::text)
  with check (bucket_id = 'reports' and (storage.foldername(name))[1] = (select auth.uid())::text);
