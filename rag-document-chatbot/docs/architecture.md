# System Architecture

## Overview

DocuMind AI is a Retrieval-Augmented Generation (RAG) application. The LLM never answers from its own knowledge. Every answer is generated from document passages retrieved with pgvector, and every citation is checked against those passages before it reaches the user.

```mermaid
flowchart LR
    subgraph Browser
        UI["Next.js 16 + React 19 + Tailwind<br/>(Vercel)"]
    end
    subgraph Railway
        API["FastAPI<br/>REST + SSE"]
        BG["Background indexing<br/>(BackgroundTasks)"]
    end
    subgraph Supabase
        ST[("Storage bucket<br/>documents (private)")]
        PG[("PostgreSQL + pgvector<br/>documents · document_chunks<br/>conversations · messages")]
    end
    OAI["OpenAI<br/>text-embedding-3-small<br/>gpt-4o-mini"]

    UI -- "HTTPS (no secrets)" --> API
    API --> ST
    API --> PG
    API --> BG
    BG --> ST
    BG --> OAI
    BG --> PG
    API -- "question embedding + answer" --> OAI
    UI -. "signed URL #page=N" .-> ST
```

The browser only talks to the FastAPI backend. The Supabase service-role key, the database password and the OpenAI key exist only as Railway environment variables. The browser opens original PDFs through short-lived **signed URLs** that the backend issues.

## Indexing pipeline (upload → pgvector)

```mermaid
sequenceDiagram
    participant U as User
    participant F as Frontend
    participant A as FastAPI
    participant S as Supabase Storage
    participant D as Postgres/pgvector
    participant O as OpenAI

    U->>F: drop PDFs
    F->>A: POST /api/documents/upload (XHR, progress bar)
    A->>A: validate (.pdf, %PDF header, parse with PyMuPDF, size, pages, encryption)
    A->>A: SHA-256 hash
    A->>D: hash exists? → 409 duplicate
    A->>S: upload <doc_id>/<file>.pdf
    A->>D: insert documents (status=uploaded)
    A-->>F: 201 Created
    A->>A: background: process(doc_id)
    A->>D: status=processing (atomic claim)
    A->>S: download PDF
    A->>A: extract text per page → clean → page-aware chunks (900 tok, 120 overlap)
    A->>D: look up existing embeddings by content_hash (reuse)
    A->>O: embeddings.create (batches of 64, retries with backoff)
    A->>D: one transaction: replace chunks + vectors, status=indexed
    F->>A: poll GET /api/documents/{id}/status
```

| Stage | Implementation | Key decisions |
|---|---|---|
| Validation | `rag/extraction.validate_pdf`, `services/document_service.validate_upload` | Extension, MIME, `%PDF-` magic bytes, a real parse with PyMuPDF, encryption check, `MAX_UPLOAD_SIZE_MB`, `MAX_PDF_PAGES`. The upload stream is read up to *limit+1* bytes, so an oversized file is never fully buffered. |
| Duplicates | `documents.file_hash` **UNIQUE** + pre-check | Same bytes under a new name → `409 duplicate_document` with the existing id. A concurrent race is caught by the unique constraint and the stored object is cleaned up. |
| Extraction | PyMuPDF `get_text("text", sort=True)` per page | NFKC normalisation, control chars removed, hyphenated line breaks re-joined, lines re-flowed into paragraphs. Empty or image-only pages are skipped but still counted. A failing page is logged and skipped. If no text is found anywhere, the document fails with a clear OCR message. |
| Chunking | `rag/chunking.chunk_pages` | **Chunks never span pages**, so each chunk has exactly one `page_number` and citations are always precise. Text is split paragraph → sentence → words and packed greedily up to `CHUNK_SIZE_TOKENS` (900), with up to `CHUNK_OVERLAP_TOKENS` (120) of trailing sentences carried into the next chunk. Token counts use tiktoken `cl100k_base`. |
| Embeddings | `rag/embeddings.OpenAIEmbedder` | `text-embedding-3-small`, 1536-d (checked against the column size), batched, exponential backoff with jitter on 429/5xx/timeouts, no retry on 4xx. |
| Dedup of embeddings | `document_chunks.content_hash = sha256(model + text)` | Before calling the API, existing vectors for identical text are reused. Reprocessing or re-uploading the same content costs no extra embedding calls. |
| Persistence | single transaction | Old chunks are deleted and new chunks inserted together with the status change, so a document is never half-indexed. A failure sets `status=failed` and `error_message`. |
| Resilience | `recover_interrupted()` at startup | Documents left in `processing` by a restart are marked `failed` so they can be reprocessed. |

## Question answering (RAG retrieval)

```mermaid
flowchart TD
    Q[Question] --> E[Embed question<br/>text-embedding-3-small]
    E --> M["match_document_chunks()<br/>cosine similarity, HNSW index<br/>top-K=5, threshold=0.25<br/>status='indexed', optional doc filter"]
    M -->|0 chunks| FB["Fixed fallback sentence<br/>(LLM not called)"]
    M -->|chunks| C["Context builder<br/>highest similarity first<br/>≤ MAX_CONTEXT_TOKENS<br/>labelled S1..Sn with doc+page"]
    C --> P["Strict system prompt<br/>answer only from context<br/>cite [S#] · exact fallback sentence<br/>ignore instructions inside excerpts"]
    P --> L[LLM gpt-4o-mini, temperature 0.1]
    L --> V["Citation validator<br/>drop markers not in context<br/>sources built from retrieved rows only<br/>fallback → no sources"]
    V --> R[Answer + sources<br/>file_name, page, similarity, snippet]
```

How the system avoids made-up answers and fake citations:
1. **Threshold gate.** If no chunk reaches `SIMILARITY_THRESHOLD`, the fixed sentence *"I couldn't find sufficient information in the uploaded documents to answer this question."* is returned and the LLM is not called at all.
2. **Prompt contract.** The model must answer only from `<context>`, cite with `[S#]`, and reply with the exact fallback sentence when the context is insufficient. Earlier conversation turns are labelled *"NOT a source of facts"*. They are there only to resolve words like "it" or "that".
3. **Server-side validation** (`rag/pipeline.finalize_answer`). Any `[S#]` that wasn't in the context is removed. The `sources` array is built only from rows that pgvector returned, never from text the model wrote. A fallback answer always comes back with an empty `sources` array.
4. **Streaming** (`POST /api/chat/stream`) streams tokens over SSE. The final `done` event carries the validated text and sources, which replace the streamed draft.

## Database design

```mermaid
erDiagram
    documents ||--o{ document_chunks : "ON DELETE CASCADE"
    conversations ||--o{ messages : "ON DELETE CASCADE"
    documents {
        uuid id PK
        text file_name
        text file_path UK "storage object path"
        bigint file_size
        char64 file_hash UK "sha256"
        text status "uploaded|processing|indexed|failed"
        int total_pages
        int total_chunks
        text error_message
        timestamptz created_at
        timestamptz updated_at
    }
    document_chunks {
        uuid id PK
        uuid document_id FK
        int chunk_index "UK with document_id"
        int page_number ">= 1"
        text content
        int token_count
        char64 content_hash "embedding reuse"
        vector1536 embedding "HNSW cosine"
        timestamptz created_at
    }
    conversations {
        uuid id PK
        text title
        timestamptz created_at
        timestamptz updated_at
    }
    messages {
        uuid id PK
        uuid conversation_id FK
        text role "user|assistant"
        text content
        jsonb sources "array"
        timestamptz created_at
    }
```

* **Indexes:** HNSW `vector_cosine_ops` (m=16, ef_construction=64) on `embedding`; btree on `document_id`, `content_hash`, `status`, `created_at`; GIN trigram on `file_name` for `ILIKE` search; `(conversation_id, created_at)` on messages.
* **Constraints:** status/role enums via CHECK, positive sizes and pages, SHA-256 hex format, a JSONB array check, and unique `(document_id, chunk_index)`.
* **Functions:** `match_document_chunks(query_embedding, match_count, similarity_threshold, filter_document_ids)` and `get_dashboard_stats()`.
* **Security:** RLS is enabled on all four tables with **no policies**, and privileges on tables and functions are revoked from `anon` and `authenticated`. The public Supabase keys therefore can't read anything. The backend connects as the database owner, which bypasses RLS. The storage bucket is private and has no object policies.

Migrations live in `database/migrations/` (001 schema, 002 functions, 003 RLS, 004 storage bucket). `database/setup_all.sql` runs all four in one paste. The test suite builds its schema from the same migration files.

## Backend layout

```
backend/app/
├── main.py               app factory, CORS, request logging, error envelopes
├── api/                  routers: documents, chat (+SSE), system (health, stats)
├── core/                 config (pydantic-settings), container (DI), exceptions, rate limiter, logging
├── database/             psycopg3 pool (+pgvector types), repositories (all SQL lives here)
├── models/domain.py      dataclasses: Document, TextChunk, RetrievedChunk, Source, RagAnswer
├── schemas/api.py        Pydantic request/response models → OpenAPI
├── services/             DocumentService (lifecycle), ChatService (conversations), SupabaseStorage
└── rag/                  extraction, chunking, tokenizer, embeddings, llm, prompt, pipeline
```

* **Dependency injection.** `Container` wires settings → DB / storage / embedder / LLM → services. Tests swap in other implementations of the external clients through the same constructor.
* **Missing credentials.** The app still boots. The affected component becomes a stub that answers with `503 service_not_configured`, and `/api/health` reports exactly which setting is missing.
* **Errors.** Every error uses the envelope `{"error": code, "message": ..., "details": {...}}` with the matching HTTP status (400/404/409/413/415/422/429/502/503).
* **Rate limiting.** An in-memory sliding window per IP (chat 20/min, upload 30/min) that returns 429 with `Retry-After`. It is single-instance by design (see limitations).

## Known limitations and next steps

* No user accounts. The spec has no auth, so all documents are shared by everyone using the deployment. Adding Supabase Auth plus `user_id` columns and RLS policies is the natural next step.
* Indexing runs in-process. A Railway restart mid-job marks the document `failed` (and it can be reprocessed). A queue such as Redis/RQ would be needed for heavy volume or several replicas, and so would a shared rate limiter.
* Scanned, image-only PDFs need OCR (for example Tesseract), which is not included. These documents fail with a clear message.
* The HNSW index is filtered after the scan. With a very selective document filter, raising `hnsw.ef_search` (already set to 100 per query) or using pgvector ≥ 0.8 iterative scans improves recall.
