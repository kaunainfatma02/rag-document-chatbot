# DocuMind AI – Intelligent Document Assistant

Upload PDFs, ask questions, and get answers **grounded in your documents**, with the document name and page number for every claim.

DocuMind AI is a full Retrieval-Augmented Generation (RAG) application. PDFs are extracted page by page with PyMuPDF, split into overlapping page-aware chunks, embedded with OpenAI `text-embedding-3-small`, and stored in **Supabase PostgreSQL + pgvector**. For each question, the backend embeds it, runs a cosine-similarity search in pgvector, builds a token-budgeted context, and asks the LLM to answer **only** from that context. Every citation is then checked on the server against the passages that were actually retrieved.

| | |
|---|---|
| **Live app (Vercel)** | https://rag-document-chatbot-mu.vercel.app |
| **API (Railway)** | https://rag-document-chatbot-production-1ae8cc17.up.railway.app · Swagger: [/docs](https://rag-document-chatbot-production-1ae8cc17.up.railway.app/docs) · Health: [/api/health](https://rag-document-chatbot-production-1ae8cc17.up.railway.app/api/health) |
| **Repository** | https://github.com/kaunainfatma02/rag-document-chatbot |
| **Production LLM** | Google Gemini via its OpenAI-compatible API (`gemini-3.1-flash-lite` + `gemini-embedding-001`, 1536-d), free tier. OpenAI is supported by changing env vars only. |

---

## Features

- **Dashboard:** document, index, question and storage counters, recent uploads, processing-status breakdown, live system health.
- **Upload:** drag-and-drop, several PDFs at once (3 in parallel), per-file progress bars, type/size/content validation, duplicate detection by SHA-256 hash, live status (Uploaded → Processing → Indexed / Failed).
- **Processing:** PyMuPDF extraction, text cleaning, blank-page handling, page-aware chunking (900 tokens, 120 overlap), batched embeddings with retries, reuse of existing embeddings for identical text.
- **RAG chat:** streaming answers (SSE), inline citation chips, a **Sources** panel (file – page, similarity, excerpt), click a source to **open the PDF at that page**, optional per-document filter, conversation history, suggested questions, clear conversation.
- **Honest "I don't know":** if nothing relevant is retrieved, the reply is exactly *"I couldn't find sufficient information in the uploaded documents to answer this question."*, and the LLM is never called. Invented citation markers are removed.
- **Document management:** search, details with chunk list, reprocess failed documents, delete (removes the PDF from Storage, plus the row, chunks and embeddings via cascade), open the original PDF.
- **Polished UI:** Linear/Notion-inspired light theme, dark mode, responsive down to 360 px, skeleton loaders, empty states, toasts.
- **Production hygiene:** env-only secrets, private storage with signed URLs, RLS lock-down, CORS allow-list, rate limiting, structured errors, request logging, OpenAPI docs, Dockerfile, CI.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4, lucide-react, sonner → **Vercel** |
| Backend | Python 3.12, FastAPI, Pydantic v2, psycopg 3 (pool), PyMuPDF, tiktoken, OpenAI SDK → **Railway** (Docker) |
| Database | **Supabase PostgreSQL + pgvector** (HNSW cosine index), pg_trgm |
| Files | **Supabase Storage** (private bucket, signed URLs) |
| AI | OpenAI `text-embedding-3-small` (1536-d) + `gpt-4o-mini`; Gemini supported via its OpenAI-compatible API |
| Tooling | pytest, GitHub Actions (pgvector service container), Docker |

## How the RAG pipeline works

```
PDF upload → validate + SHA-256 dedupe → Supabase Storage
          → PyMuPDF per-page extraction → clean → page-aware chunks (900 tok / 120 overlap)
          → OpenAI embeddings (batched, retried, cached by content hash) → pgvector (document_chunks)

Question → embedding → match_document_chunks(): cosine similarity, top-K=5, threshold 0.25,
           only status='indexed', optional document filter
         → none above threshold?  → fixed fallback sentence (no LLM call)
         → context of [S1..Sn] passages (doc + page), ≤ 6,000 tokens
         → LLM with a strict "context only, cite [S#], else fallback" prompt
         → citation validator (drop unknown markers; sources come only from retrieved rows)
         → answer + sources (file name, page, similarity, snippet)
```

Details, diagrams and design trade-offs are in [`docs/architecture.md`](docs/architecture.md).

## Project structure

```
rag-document-chatbot/
├── frontend/                 Next.js app (Vercel)
│   ├── app/                  routes: / (dashboard), /documents, /documents/[id], /upload, /chat, /settings
│   ├── components/           layout (sidebar shell), ui primitives, documents, chat (message, sources, filter)
│   ├── hooks/                useChat (SSE streaming), useDocuments (status polling), useTheme
│   ├── lib/  services/  types/
│   └── package.json
├── backend/                  FastAPI app (Railway)
│   ├── app/
│   │   ├── api/              documents, chat, system routers
│   │   ├── core/             config, DI container, exceptions, rate limiter, logging
│   │   ├── database/         psycopg pool + repositories (all SQL)
│   │   ├── models/  schemas/ domain dataclasses, Pydantic API models
│   │   ├── services/         DocumentService, ChatService, SupabaseStorage
│   │   ├── rag/              extraction, chunking, tokenizer, embeddings, llm, prompt, pipeline
│   │   └── main.py
│   ├── tests/                pytest suite (real Postgres + pgvector)
│   ├── requirements.txt  Dockerfile  railway.json  .env.example
├── database/
│   ├── migrations/           001 schema · 002 functions · 003 RLS · 004 storage bucket
│   ├── schema.sql  functions.sql  setup_all.sql (one-shot Supabase setup)
├── docs/                     architecture, API, deployment, testing, test results, sample questions, demo checklist
├── sample_documents/         3 sample PDFs + generator (facts on known pages)
├── .github/workflows/ci.yml
└── README.md
```

## Quick start (local)

Prerequisites: Python 3.12+, Node 20+, a Postgres with pgvector (or your Supabase project), a Supabase Storage bucket, and an OpenAI key.

```bash
# 1. Database (local option)
docker run -d -p 5433:5432 -e POSTGRES_HOST_AUTH_METHOD=trust pgvector/pgvector:pg16
psql postgresql://postgres@localhost:5433/postgres -f database/schema.sql -f database/functions.sql

# 2. Backend
cd backend && python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # set DATABASE_URL, SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, OPENAI_API_KEY
uvicorn app.main:app --reload --port 8000     # Swagger at http://localhost:8000/docs

# 3. Frontend
cd ../frontend && npm install
cp .env.example .env.local      # NEXT_PUBLIC_API_URL=http://localhost:8000
npm run dev                     # http://localhost:3000
```

If a credential is missing, the backend still starts. `GET /api/health` shows which component is `not_configured`, and the endpoints that depend on it return `503` with an explanation.

## Deployment

Step-by-step instructions for **GitHub, Supabase (SQL + bucket), Railway and Vercel**, the CORS wiring and a production smoke test are in [`docs/deployment.md`](docs/deployment.md).

## Configuration

All configuration comes from environment variables; see [`backend/.env.example`](backend/.env.example) and [`frontend/.env.example`](frontend/.env.example). Main settings:

| Variable | Default | Purpose |
|---|---|---|
| `CHUNK_SIZE_TOKENS` / `CHUNK_OVERLAP_TOKENS` | 900 / 120 | chunking |
| `RETRIEVAL_TOP_K` | 5 | passages retrieved (per-request override 1–20) |
| `SIMILARITY_THRESHOLD` | 0.25 | minimum cosine similarity; below → fallback |
| `MAX_CONTEXT_TOKENS` | 6000 | context-window budget |
| `MAX_UPLOAD_SIZE_MB` / `MAX_PDF_PAGES` | 20 / 500 | upload limits |
| `LLM_MODEL` / `EMBEDDING_MODEL` | gpt-4o-mini / text-embedding-3-small | models |
| `RATE_LIMIT_CHAT_PER_MINUTE` / `..._UPLOAD_...` | 20 / 30 | per-IP limits |

## API

| Method | Endpoint | |
|---|---|---|
| POST | `/api/documents/upload` | upload a PDF (multipart `file`) → 201 / 409 / 413 / 415 |
| GET | `/api/documents` | list, `?search=&status=` |
| GET | `/api/documents/{id}` | details + chunks |
| GET | `/api/documents/{id}/status` | processing status |
| GET | `/api/documents/{id}/file-url` | signed URL for the original PDF |
| POST | `/api/documents/{id}/reprocess` | re-index → 202 |
| DELETE | `/api/documents/{id}` | delete PDF, row, chunks, embeddings |
| POST | `/api/chat` | grounded answer + sources |
| POST | `/api/chat/stream` | same, as Server-Sent Events |
| GET | `/api/chat/conversations` | conversation list |
| GET / DELETE | `/api/chat/history` | messages of a conversation / clear one or all |
| GET | `/api/stats` | dashboard counters |
| GET | `/api/health` | liveness + dependency checks |

Full request/response reference: [`docs/api_documentation.md`](docs/api_documentation.md), or Swagger at `/docs`.

## Testing

```bash
cd backend
TEST_DATABASE_URL=postgresql://postgres@localhost:5433/postgres pytest -v
```

There are **54 tests** (53 run, plus 1 live-OpenAI test that runs when `OPENAI_API_KEY` is set). They cover all 16 required cases against a **real PostgreSQL + pgvector** database, with the schema built from the migration files. OpenAI and Supabase Storage are replaced by deterministic test doubles in `tests/fakes.py`. The requirement-to-test matrix and the captured results are in [`docs/testing.md`](docs/testing.md) and [`docs/test_results.txt`](docs/test_results.txt).

## Security

- Secrets exist only as backend environment variables. The frontend gets only the public API URL.
- The Storage bucket is **private**. PDFs open through signed URLs that expire after 1 hour.
- RLS is enabled on every table, with no policies and privileges revoked from `anon`/`authenticated`. A leaked anon key exposes nothing.
- Uploads are checked by extension, MIME type, magic bytes, a real parse, an encryption check, size and page limits, and a sanitised file name. Oversized streams are never fully read into memory.
- CORS uses an explicit allow-list (plus an optional regex for Vercel previews). There is a per-IP rate limit on chat and upload. All SQL is parameterised.
- The prompt tells the model to ignore instructions inside document text, which guards against prompt injection from uploaded PDFs.

## Limitations and possible extensions

- There is no authentication (none was required), so every user of a deployment shares one library. Next step: Supabase Auth plus `user_id` columns and RLS policies.
- Indexing runs in-process (FastAPI background tasks) on a single instance. For scale, add a job queue and a Redis rate limiter.
- No OCR: image-only PDFs fail with an explicit message.

## Documentation index

- [Architecture](docs/architecture.md)
- [API reference](docs/api_documentation.md)
- [Deployment guide](docs/deployment.md) (GitHub, Supabase, Railway, Vercel)
- [Testing](docs/testing.md) · [Test results](docs/test_results.txt)
- [Sample questions and expected results](docs/sample_questions.md)
- [Demo video checklist](docs/demo_video_checklist.md)
