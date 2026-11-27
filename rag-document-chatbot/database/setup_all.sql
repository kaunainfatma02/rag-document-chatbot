-- DocuMind AI - ONE-SHOT SETUP for a fresh Supabase project.
-- Paste into Supabase Dashboard -> SQL Editor -> Run. Safe to re-run.

-- >>> migrations/001_initial_schema.sql
-- =====================================================================
-- DocuMind AI - Migration 001: extensions, tables, constraints, indexes
-- Target: Supabase PostgreSQL 15+ with pgvector
-- Run in: Supabase Dashboard -> SQL Editor (or psql against DATABASE_URL)
-- =====================================================================

create extension if not exists vector;      -- pgvector: vector type + operators
create extension if not exists pg_trgm;     -- fast ILIKE search on file names

-- ---------------------------------------------------------------------
-- Shared trigger: keep updated_at current
-- ---------------------------------------------------------------------
create or replace function public.set_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

-- ---------------------------------------------------------------------
-- documents: one row per uploaded PDF
-- ---------------------------------------------------------------------
create table if not exists public.documents (
  id             uuid primary key default gen_random_uuid(),
  file_name      text        not null,
  file_path      text        not null,
  file_size      bigint      not null,
  file_hash      char(64)    not null,
  status         text        not null default 'uploaded',
  total_pages    integer     not null default 0,
  total_chunks   integer     not null default 0,
  error_message  text,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now(),

  constraint documents_file_name_len   check (char_length(file_name) between 1 and 255),
  constraint documents_file_size_pos   check (file_size > 0),
  constraint documents_file_hash_hex   check (file_hash ~ '^[0-9a-f]{64}$'),
  constraint documents_status_valid    check (status in ('uploaded', 'processing', 'indexed', 'failed')),
  constraint documents_pages_nonneg    check (total_pages >= 0),
  constraint documents_chunks_nonneg   check (total_chunks >= 0),
  constraint documents_file_hash_key   unique (file_hash),   -- duplicate-upload guard
  constraint documents_file_path_key   unique (file_path)
);

comment on table  public.documents           is 'Uploaded PDF documents and their processing state.';
comment on column public.documents.file_hash is 'SHA-256 of the file bytes; unique to prevent duplicate processing.';
comment on column public.documents.file_path is 'Object path inside the Supabase Storage bucket.';

create index if not exists documents_status_idx      on public.documents (status);
create index if not exists documents_created_at_idx  on public.documents (created_at desc);
create index if not exists documents_file_name_trgm  on public.documents using gin (file_name gin_trgm_ops);

drop trigger if exists documents_set_updated_at on public.documents;
create trigger documents_set_updated_at
  before update on public.documents
  for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------------
-- document_chunks: page-aware text chunks + embeddings
-- text-embedding-3-small => 1536 dimensions
-- ---------------------------------------------------------------------
create table if not exists public.document_chunks (
  id            uuid primary key default gen_random_uuid(),
  document_id   uuid        not null references public.documents (id) on delete cascade,
  chunk_index   integer     not null,
  page_number   integer     not null,
  content       text        not null,
  token_count   integer     not null default 0,
  content_hash  char(64)    not null,
  embedding     vector(1536) not null,
  created_at    timestamptz not null default now(),

  constraint document_chunks_index_nonneg  check (chunk_index >= 0),
  constraint document_chunks_page_pos      check (page_number >= 1),
  constraint document_chunks_content_len   check (char_length(content) > 0),
  constraint document_chunks_doc_idx_key   unique (document_id, chunk_index)
);

comment on column public.document_chunks.content_hash is
  'SHA-256 of (embedding model + chunk text). Lets the backend reuse an existing embedding instead of re-calling the API.';

create index if not exists document_chunks_document_id_idx  on public.document_chunks (document_id);
create index if not exists document_chunks_content_hash_idx on public.document_chunks (content_hash);

-- Approximate-nearest-neighbour index for cosine distance (<=>)
create index if not exists document_chunks_embedding_hnsw
  on public.document_chunks
  using hnsw (embedding vector_cosine_ops)
  with (m = 16, ef_construction = 64);

-- ---------------------------------------------------------------------
-- conversations + messages: chat history
-- ---------------------------------------------------------------------
create table if not exists public.conversations (
  id          uuid primary key default gen_random_uuid(),
  title       text        not null default 'New conversation',
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now(),
  constraint conversations_title_len check (char_length(title) between 1 and 200)
);

create index if not exists conversations_updated_at_idx on public.conversations (updated_at desc);

drop trigger if exists conversations_set_updated_at on public.conversations;
create trigger conversations_set_updated_at
  before update on public.conversations
  for each row execute function public.set_updated_at();

create table if not exists public.messages (
  id               uuid primary key default gen_random_uuid(),
  conversation_id  uuid        not null references public.conversations (id) on delete cascade,
  role             text        not null,
  content          text        not null,
  sources          jsonb       not null default '[]'::jsonb,
  -- clock_timestamp(): keeps user/assistant order stable even inside one transaction
  created_at       timestamptz not null default clock_timestamp(),

  constraint messages_role_valid     check (role in ('user', 'assistant')),
  constraint messages_sources_array  check (jsonb_typeof(sources) = 'array')
);

create index if not exists messages_conversation_created_idx
  on public.messages (conversation_id, created_at);
create index if not exists messages_role_idx on public.messages (role);

-- >>> migrations/002_functions.sql
-- =====================================================================
-- DocuMind AI - Migration 002: pgvector similarity search function
-- =====================================================================

-- Cosine-similarity search over indexed documents.
--   query_embedding      : embedding of the user question (1536-d)
--   match_count          : top-K (default 5)
--   similarity_threshold : minimum cosine similarity (0..1) to be returned
--   filter_document_ids  : optional list of document ids to restrict search
-- Similarity = 1 - cosine distance.  ORDER BY the raw distance so the HNSW
-- index (vector_cosine_ops) can be used.
create or replace function public.match_document_chunks(
  query_embedding       vector(1536),
  match_count           integer default 5,
  similarity_threshold  double precision default 0.3,
  filter_document_ids   uuid[] default null
)
returns table (
  id           uuid,
  document_id  uuid,
  file_name    text,
  chunk_index  integer,
  page_number  integer,
  content      text,
  similarity   double precision
)
language sql
stable
parallel safe
as $$
  select
    c.id,
    c.document_id,
    d.file_name,
    c.chunk_index,
    c.page_number,
    c.content,
    1 - (c.embedding <=> query_embedding) as similarity
  from public.document_chunks c
  join public.documents d on d.id = c.document_id
  where d.status = 'indexed'
    and (filter_document_ids is null
         or cardinality(filter_document_ids) = 0
         or c.document_id = any (filter_document_ids))
    and 1 - (c.embedding <=> query_embedding) >= similarity_threshold
  order by c.embedding <=> query_embedding
  limit greatest(1, least(match_count, 50));
$$;

comment on function public.match_document_chunks is
  'Top-K cosine similarity search over chunks of indexed documents, with threshold and optional document filter.';

-- Dashboard counters in one round trip.
create or replace function public.get_dashboard_stats()
returns table (
  total_documents      bigint,
  indexed_documents    bigint,
  processing_documents bigint,
  failed_documents     bigint,
  total_chunks         bigint,
  total_questions      bigint,
  total_conversations  bigint,
  storage_bytes        bigint
)
language sql
stable
as $$
  select
    (select count(*) from public.documents),
    (select count(*) from public.documents where status = 'indexed'),
    (select count(*) from public.documents where status in ('uploaded', 'processing')),
    (select count(*) from public.documents where status = 'failed'),
    (select count(*) from public.document_chunks),
    (select count(*) from public.messages where role = 'user'),
    (select count(*) from public.conversations),
    (select coalesce(sum(file_size), 0)::bigint from public.documents);
$$;

-- >>> migrations/003_security_rls.sql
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

-- >>> migrations/004_storage_bucket.sql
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
