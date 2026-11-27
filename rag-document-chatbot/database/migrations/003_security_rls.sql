-- =====================================================================
-- DocuMind AI - Migration 003: Row Level Security
--
-- Access model: the browser NEVER talks to Supabase directly. All reads and
-- writes go through the FastAPI backend, which connects with the database
-- owner role (DATABASE_URL) and the service-role key for Storage. Both bypass
-- RLS. Enabling RLS with no policies therefore locks the tables against the
-- public `anon` / `authenticated` API keys, so a leaked anon key cannot read
-- documents, chunks or chat history through Supabase's auto-generated REST API.
-- =====================================================================

alter table public.documents        enable row level security;
alter table public.document_chunks  enable row level security;
alter table public.conversations    enable row level security;
alter table public.messages         enable row level security;

-- Belt and braces: remove table privileges from the public API roles.
-- (Wrapped so the migration also runs on plain Postgres without these roles.)
do $$
begin
  if exists (select 1 from pg_roles where rolname = 'anon') then
    revoke all on public.documents, public.document_chunks,
                  public.conversations, public.messages from anon;
    revoke execute on function public.match_document_chunks(vector, integer, double precision, uuid[]) from anon;
    revoke execute on function public.get_dashboard_stats() from anon;
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    revoke all on public.documents, public.document_chunks,
                  public.conversations, public.messages from authenticated;
    revoke execute on function public.match_document_chunks(vector, integer, double precision, uuid[]) from authenticated;
    revoke execute on function public.get_dashboard_stats() from authenticated;
  end if;
end;
$$;

revoke execute on function public.match_document_chunks(vector, integer, double precision, uuid[]) from public;
revoke execute on function public.get_dashboard_stats() from public;
