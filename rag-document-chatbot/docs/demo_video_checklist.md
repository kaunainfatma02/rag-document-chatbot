# Demonstration Video Checklist (target 5–7 minutes)

**Before recording:** deploy, confirm `/api/health` is green, and delete existing documents and conversations so the run starts clean. Have the three files from `sample_documents/` ready. Record at 1080p with the browser zoomed to 100–110%.

## 1. Intro (≈30 s)
- [ ] App name, one-line purpose, and the stack (Next.js/Vercel, FastAPI/Railway, Supabase Postgres + pgvector + Storage, OpenAI).
- [ ] Show the **Vercel URL** in the address bar.

## 2. Architecture (≈45 s)
- [ ] Show the diagram in `docs/architecture.md`.
- [ ] Explain that it is genuine RAG: embed the question → pgvector cosine search → context → LLM → validated citations.

## 3. Upload and processing (≈1 min)
- [ ] Upload Documents → drop all three PDFs. Show the progress bars and the status moving Uploaded → Processing → Indexed.
- [ ] Try uploading a `.txt` or renamed file and show the rejection toast.
- [ ] Re-upload `Placement_Assignment.pdf` and show the duplicate warning (hash based).
- [ ] Supabase dashboard: show the PDFs in the **Storage** bucket and the `document_chunks` rows with the `embedding` and `page_number` columns.

## 4. Document management (≈45 s)
- [ ] My Documents: search by name, check status, page and chunk counts.
- [ ] Open a document's detail page and show the chunk list with page numbers. Click **Open PDF**.

## 5. Chat: the core (≈2 min)
- [ ] Click the suggested question *"What are the eligibility criteria mentioned in the document?"*. Show the streaming answer, the inline citation chips, and **Sources** listing `Placement_Assignment.pdf – Page 4` and `Eligibility_Guidelines.pdf – Page 2`.
- [ ] **Click a source** → the PDF opens at that page.
- [ ] Expand a source to show the retrieved excerpt and similarity.
- [ ] Ask the security-rules question → the answer cites **Page 3** of Remote_Work_Policy (the blank page 2 is preserved).
- [ ] Ask *"Who won the 1998 FIFA World Cup?"* → the exact fallback sentence, no sources.
- [ ] Use the document filter (only Remote_Work_Policy) and ask about the stipend → fallback.
- [ ] Show conversation history in the left panel, then clear the conversation.

## 6. Reliability (≈45 s)
- [ ] Delete a document. Show that the row disappears and, in Supabase, its chunks and storage file are gone.
- [ ] (Optional) Show a failed document (e.g. an image-only PDF) and the **Retry** (reprocess) button.
- [ ] Swagger at `https://<railway>/docs` and `GET /api/health`.

## 7. Code and tests (≈1 min)
- [ ] Walk through the repo structure, then `backend/app/rag/pipeline.py` (`finalize_answer`, the citation validation) and `database/migrations/002_functions.sql` (`match_document_chunks`).
- [ ] Run `pytest -v` (or show the GitHub Actions run) → all passing.

## 8. Wrap-up (≈15 s)
- [ ] Dark mode toggle and mobile view (browser devtools).
- [ ] Repo link, Vercel URL and Railway URL.
