-- =====================================================================
-- DocuMind AI - full schema (tables, constraints, indexes, RLS)
-- Generated from migrations/001 + 003. Functions live in functions.sql.
-- =====================================================================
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
  end if;
  if exists (select 1 from pg_roles where rolname = 'authenticated') then
    revoke all on public.documents, public.document_chunks,
                  public.conversations, public.messages from authenticated;
  end if;
end;
$$;
