-- DocuMind AI - database functions (same as migrations/002_functions.sql)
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
