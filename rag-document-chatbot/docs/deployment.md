# Deployment Guide

Deployment order: **GitHub → Supabase → Railway (backend) → Vercel (frontend) → back to Railway for CORS**. It takes about 30 minutes.

You will need accounts on GitHub, Supabase, Railway and Vercel, plus an OpenAI API key (or a Gemini key; see the last section).

---

## 1. GitHub repository

```bash
cd rag-document-chatbot
git init -b main
git add .
git commit -m "DocuMind AI: RAG document chatbot (FastAPI + Next.js + Supabase pgvector)"
# Create an empty repo on github.com (no README), then:
git remote add origin https://github.com/<you>/rag-document-chatbot.git
git push -u origin main
```

`.gitignore` already excludes `.env`, `node_modules`, `.next` and `__pycache__`. Before pushing, run `git status` and make sure no `.env` file is listed.

The included GitHub Actions workflow (`.github/workflows/ci.yml`) runs the backend test suite against a `pgvector/pgvector:pg16` service container and builds the frontend on every push.

---

## 2. Supabase (database + storage)

1. **Create a project** at <https://supabase.com/dashboard> → *New project*. Choose a region close to your Railway region and save the **database password**.
2. **Run the schema.** Go to *SQL Editor* → *New query*, paste the full contents of [`database/setup_all.sql`](../database/setup_all.sql) and click *Run*. This script:
   * enables `vector` and `pg_trgm`
   * creates `documents`, `document_chunks`, `conversations`, `messages` with constraints, cascades and indexes (including the HNSW vector index)
   * creates `match_document_chunks()` and `get_dashboard_stats()`
   * enables RLS and revokes `anon`/`authenticated` access
   * creates the **private** `documents` storage bucket (20 MB limit, `application/pdf` only)

   You can also run the files one by one: `database/migrations/001…004`. The script is idempotent, so re-running it is safe.
3. **Verify** in *Table Editor* that the four tables are there and show "RLS enabled", and in *Storage* that a private bucket named `documents` exists.
4. **Collect credentials:**
   * **`DATABASE_URL`:** click *Connect* (top bar) → *Session pooler* and copy the URI, which looks like
     `postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres`.
     Append `?sslmode=require`. Use the *pooler*: the direct connection is IPv6-only, and Railway's outbound traffic is IPv4. The transaction pooler (port 6543) also works, because the backend disables prepared statements.
   * **`SUPABASE_URL`:** `https://<ref>.supabase.co` (*Project Settings → Data API*).
   * **`SUPABASE_SERVICE_ROLE_KEY`:** *Project Settings → API Keys*. Use the legacy `service_role` key or a new `sb_secret_…` key. **This key goes on the backend only. Never put it in the frontend.**

---

## 3. Railway (FastAPI backend)

1. <https://railway.com/new> → *Deploy from GitHub repo* → select your repository.
2. Open the service → **Settings**:
   * **Root Directory:** `backend`
   * **Config-as-code / Railway config file:** `/backend/railway.json` (builder = Dockerfile, healthcheck `/api/health`). If you skip this, Railway still finds the `Dockerfile` in `backend/`.
3. **Variables** tab. Add these; `backend/.env.example` documents every option:

   | Variable | Value |
   |---|---|
   | `ENVIRONMENT` | `production` |
   | `DATABASE_URL` | Session-pooler URI from step 2.4 |
   | `SUPABASE_URL` | `https://<ref>.supabase.co` |
   | `SUPABASE_SERVICE_ROLE_KEY` | service role / secret key |
   | `SUPABASE_STORAGE_BUCKET` | `documents` |
   | `OPENAI_API_KEY` | `sk-…` |
   | `LLM_MODEL` | `gpt-4o-mini` |
   | `EMBEDDING_MODEL` | `text-embedding-3-small` |
   | `EMBEDDING_DIMENSIONS` | `1536` |
   | `CORS_ORIGINS` | `http://localhost:3000` for now; updated in step 5 |

   Optional tuning: `RETRIEVAL_TOP_K`, `SIMILARITY_THRESHOLD`, `CHUNK_SIZE_TOKENS`, `CHUNK_OVERLAP_TOKENS`, `MAX_UPLOAD_SIZE_MB`, `RATE_LIMIT_*`.
4. **Settings → Networking → Generate Domain**. You get something like `https://documind-api-production.up.railway.app`.
5. Deploy, then verify:
   ```bash
   curl https://<railway-domain>/api/health
   ```
   You should see `"status":"ok"` with `database: ok`, `storage: ok`, `embeddings: configured`, `llm: configured`, `tokenizer: tiktoken`. A check that says `not_configured` or `error` tells you which variable to fix. Swagger is at `https://<railway-domain>/docs`.

> The Dockerfile bakes the tiktoken BPE file into the image, runs as a non-root user, and starts one uvicorn worker on `$PORT` with `--proxy-headers` (needed for per-client rate limiting behind Railway's proxy).

---

## 4. Vercel (Next.js frontend)

1. <https://vercel.com/new> → import the same GitHub repository.
2. **Root Directory:** `frontend`. The framework preset (Next.js) is detected automatically.
3. **Environment Variables:**

   | Variable | Value |
   |---|---|
   | `NEXT_PUBLIC_API_URL` | `https://<railway-domain>` (no trailing slash) |
   | `NEXT_PUBLIC_MAX_UPLOAD_MB` | `20` (optional; keep it equal to the backend's `MAX_UPLOAD_SIZE_MB`) |

   `NEXT_PUBLIC_*` values are embedded in the browser bundle, so only the public backend URL goes here. No secrets.
4. Deploy. You get something like `https://documind-ai.vercel.app`.

---

## 5. Connect them (CORS)

Back in **Railway → Variables**, set:

```
CORS_ORIGINS=https://documind-ai.vercel.app,http://localhost:3000
# optional, to allow Vercel preview deployments:
CORS_ORIGIN_REGEX=https://documind-ai-[a-z0-9-]+-<your-team>\.vercel\.app
```

Railway redeploys automatically. Only the listed origins receive CORS headers.

---

## 6. Production smoke test

Use the files in `sample_documents/`.

1. Open the Vercel URL and check that the **Dashboard** loads and the *System* card shows everything green.
2. **Upload Documents:** drop all three sample PDFs. Progress bars should reach 100% and each file should go Uploaded → Processing → Indexed.
3. In **Supabase → Storage → documents**, three folders should contain the PDFs. In **Table Editor → document_chunks**, rows should have embeddings.
4. Upload `Placement_Assignment.pdf` again. You should get the *Already uploaded* warning (409).
5. **Chat:** ask *"What are the eligibility criteria mentioned in the document?"*. The answer should cite `Placement_Assignment.pdf – Page 4` and `Eligibility_Guidelines.pdf – Page 2`. Click a source and the PDF should open at that page.
6. Ask *"Who won the 1998 FIFA World Cup?"*. You should get the exact fallback sentence with no sources.
7. Delete a document, then check that its chunks and its file in Storage are gone.

The full list of questions and expected answers is in [`sample_questions.md`](sample_questions.md).

---

## 7. Local development

```bash
# Database: any Postgres with pgvector, e.g.
docker run -d --name pgv -p 5433:5432 -e POSTGRES_HOST_AUTH_METHOD=trust pgvector/pgvector:pg16
psql postgresql://postgres@localhost:5433/postgres -f database/schema.sql -f database/functions.sql
# (Storage still uses your Supabase project.)

# Backend
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env      # fill in values
uvicorn app.main:app --reload --port 8000

# Frontend
cd ../frontend
npm install
cp .env.example .env.local   # NEXT_PUBLIC_API_URL=http://localhost:8000
npm run dev                  # http://localhost:3000

# Tests
cd ../backend
TEST_DATABASE_URL=postgresql://postgres@localhost:5433/postgres pytest -v
```

---

## Using Gemini instead of OpenAI

The backend talks to Gemini through Google's OpenAI-compatible endpoint:

```
LLM_PROVIDER=gemini
GEMINI_API_KEY=...
LLM_MODEL=gemini-2.5-flash
EMBEDDING_MODEL=gemini-embedding-001
EMBEDDING_DIMENSIONS=1536      # gemini-embedding-001 supports reduced output dimensions
```

Embeddings from different models are not comparable. If you switch the embedding model after indexing, reprocess every document. The cached `content_hash` includes the model name, so old vectors are never reused for the new model.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Browser shows "Cannot reach the DocuMind API" | Check that `NEXT_PUBLIC_API_URL` is correct (redeploy Vercel after changing it), and that `CORS_ORIGINS` includes the exact Vercel origin (scheme included, no trailing slash). |
| `/api/health` → `database: error` | Use the **Session pooler** URI and add `?sslmode=require`. Check the password and URL-encode special characters. |
| `storage: error` | Check that the bucket `documents` exists and that you used the service-role/secret key, not the anon key. |
| Documents stay `failed` with "No extractable text" | The PDF is scanned images. OCR is not supported. |
| Too many "couldn't find" answers | Lower `SIMILARITY_THRESHOLD` (e.g. 0.2) or raise `RETRIEVAL_TOP_K`. |
| `failed` after a redeploy | Processing was interrupted by the restart. Click **Retry**. |
