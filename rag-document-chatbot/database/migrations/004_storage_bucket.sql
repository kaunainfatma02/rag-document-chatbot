-- =====================================================================
-- DocuMind AI - Migration 004: Supabase Storage bucket (Supabase only)
--
-- Creates a PRIVATE bucket for original PDFs. Objects are only reachable
-- with the service-role key (backend) or short-lived signed URLs that the
-- backend issues. No storage.objects policies are created, so anon /
-- authenticated keys cannot list, read or write files.
--
-- Skip this file on plain Postgres (the `storage` schema only exists in
-- Supabase). You can also create the bucket in Dashboard -> Storage.
-- =====================================================================

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('documents', 'documents', false, 20971520, array['application/pdf'])
on conflict (id) do update
  set public             = excluded.public,
      file_size_limit    = excluded.file_size_limit,
      allowed_mime_types = excluded.allowed_mime_types;
