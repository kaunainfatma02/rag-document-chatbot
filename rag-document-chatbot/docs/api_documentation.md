# API Documentation

Interactive docs are generated from the code:

* **Swagger UI:** `https://<railway-backend>/docs`
* **ReDoc:** `https://<railway-backend>/redoc`
* **OpenAPI JSON:** `https://<railway-backend>/openapi.json`

Base path: `/api`. All bodies are JSON unless noted otherwise. Errors share one envelope:

```json
{ "error": "duplicate_document", "message": "'X.pdf' with identical content was already uploaded",
  "details": { "existing_document_id": "…", "status": "indexed" } }
```

| Status | `error` codes |
|---|---|
| 400 | `invalid_request` |
| 404 | `not_found` |
| 409 | `duplicate_document`, `conflict` (e.g. reprocess while processing) |
| 413 | `file_too_large` |
| 415 | `unsupported_file_type` (wrong extension, not a PDF, corrupt, encrypted, too many pages) |
| 422 | `validation_error` (`details.errors[]` with field + message) |
| 429 | `rate_limited` (+ `Retry-After` header) |
| 502 | `upstream_error` (OpenAI / Storage failure after retries) |
| 503 | `service_not_configured` (missing credential) |

---

## Documents

### `POST /api/documents/upload`
`multipart/form-data` with field `file` (one PDF per request; the UI uploads several in parallel).
Returns **201** with the document (status `uploaded`). Indexing then starts in the background.

```bash
curl -F "file=@Placement_Assignment.pdf;type=application/pdf" $API/api/documents/upload
```
```json
{ "id": "4a0c…", "file_name": "Placement_Assignment.pdf", "file_size": 5112, "file_hash": "9f2…",
  "status": "uploaded", "total_pages": 0, "total_chunks": 0, "error_message": null,
  "created_at": "2026-11-28T03:12:10Z", "updated_at": "2026-11-28T03:12:10Z" }
```
Errors: 409 duplicate, 413 too large, 415 invalid file, 422 missing field, 429.

### `GET /api/documents?search=&status=&limit=50&offset=0`
`{ "items": [Document], "total": 3, "limit": 50, "offset": 0 }`. `search` is a case-insensitive substring match on the file name. `status` is one of `uploaded|processing|indexed|failed`.

### `GET /api/documents/{id}?include_chunks=true`
The document plus `chunks: [{id, chunk_index, page_number, token_count, content}]`.

### `GET /api/documents/{id}/status`
A lightweight poll: `{ id, status, total_pages, total_chunks, error_message, updated_at }`.

### `GET /api/documents/{id}/file-url`
`{ "url": "https://<project>.supabase.co/storage/v1/object/sign/documents/…?token=…", "expires_in": 3600 }`. Append `#page=N` to open a given page in the browser's PDF viewer.

### `POST /api/documents/{id}/reprocess`
**202**. Re-runs extraction, chunking and embedding (embeddings are reused when the text is unchanged). Returns 409 if the document is already processing.

### `DELETE /api/documents/{id}`
**200** `{ "detail": "Document deleted" }`. Deletes the PDF from Storage, then the row. Chunks and embeddings are removed by `ON DELETE CASCADE`.

---

## Chat

### `POST /api/chat`
```json
{ "question": "What are the eligibility criteria?",
  "conversation_id": null,
  "document_ids": null,
  "top_k": 5 }
```
| Field | Rules |
|---|---|
| `question` | 1–2000 chars, not blank |
| `conversation_id` | optional; omitted → a new conversation is created (404 if unknown) |
| `document_ids` | optional, ≤ 50; restricts retrieval to these documents |
| `top_k` | optional, 1–20; default `RETRIEVAL_TOP_K` |

Response:
```json
{
  "conversation_id": "c1…",
  "user_message": { "id": "…", "role": "user", "content": "What are the eligibility criteria?", "sources": [], … },
  "message": {
    "id": "…", "role": "assistant",
    "content": "Candidates must have a bachelor's degree in Computer Science or a related discipline [S1]. A minimum CGPA of 7.0 on a 10-point scale is required [S1]. Applicants must belong to the 2025 or 2026 graduating batch [S2].",
    "sources": [
      { "ref": 1, "document_id": "…", "file_name": "Placement_Assignment.pdf", "page_number": 4,
        "chunk_index": 3, "similarity": 0.6123, "snippet": "Eligibility Criteria Candidates must have…" },
      { "ref": 2, "document_id": "…", "file_name": "Eligibility_Guidelines.pdf", "page_number": 2,
        "chunk_index": 1, "similarity": 0.5410, "snippet": "Academic Eligibility Applicants must…" }
    ],
    "created_at": "…"
  },
  "found": true,
  "retrieved_chunks": 5
}
```
`[S<ref>]` markers in `content` map to `sources[].ref`. When nothing relevant is found, `content` is exactly *"I couldn't find sufficient information in the uploaded documents to answer this question."*, `sources` is `[]` and `found` is `false`.

### `POST /api/chat/stream`
Takes the same body as above and responds with `text/event-stream`:
```
event: meta   data: {"conversation_id": "…", "user_message": {…}}
event: token  data: {"text": "Candidates must"}
event: token  data: {"text": " have a bachelor's…"}
event: done   data: {"message": {…validated content + sources…}, "found": true, "retrieved_chunks": 5}
event: error  data: {"message": "…"}            (only on failure)
```

### `GET /api/chat/conversations`
`[{ id, title, created_at, updated_at, message_count }]`, newest first.

### `GET /api/chat/history?conversation_id=`
`{ conversation, messages: [ChatMessage] }`. Without an id it returns the most recent conversation.

### `DELETE /api/chat/history?conversation_id=`
Deletes one conversation, or **all** history when no id is given. Returns `{ "deleted_conversations": n }`.

---

## System

### `GET /api/health`
Always 200 (so Railway's healthcheck reflects liveness). The body reports readiness:
```json
{ "status": "ok", "version": "1.0.0", "environment": "production",
  "checks": { "database": "ok", "storage": "ok", "embeddings": "configured", "llm": "configured", "tokenizer": "tiktoken" },
  "config": { "llm_model": "gpt-4o-mini", "embedding_model": "text-embedding-3-small", "embedding_dimensions": 1536,
              "chunk_size_tokens": 900, "chunk_overlap_tokens": 120, "retrieval_top_k": 5,
              "similarity_threshold": 0.25, "max_context_tokens": 6000, "max_upload_size_mb": 20 } }
```
`status: "degraded"` means one or more `checks` are `error` or `not_configured`.

### `GET /api/stats`
Dashboard counters: `total_documents, indexed_documents, processing_documents, failed_documents, total_chunks, total_questions, total_conversations, storage_bytes, recent_documents[5]`.
