"""Upload, validation, duplicates, deletion, reprocessing, health (cases 1, 2, 3, 14, 15, 16)."""

from __future__ import annotations

import hashlib

import pymupdf

from tests.conftest import upload, wait_status


# 1. Successful PDF upload ---------------------------------------------------------------
def test_successful_pdf_upload(client, container, sample_pdfs):
    data = sample_pdfs["Placement_Assignment.pdf"]
    r = upload(client, "Placement_Assignment.pdf", data)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["file_name"] == "Placement_Assignment.pdf"
    assert body["file_size"] == len(data)
    assert body["file_hash"] == hashlib.sha256(data).hexdigest()
    assert body["status"] in {"uploaded", "processing", "indexed"}

    # Original bytes stored in (fake) Supabase Storage under <doc_id>/<name>
    stored_path = f"{body['id']}/Placement_Assignment.pdf"
    assert container.storage.objects[stored_path] == data

    final = wait_status(client, body["id"], {"indexed", "failed"})
    assert final["status"] == "indexed"
    assert final["total_pages"] == 5 and final["total_chunks"] >= 5

    listed = client.get("/api/documents").json()
    assert listed["total"] == 1 and listed["items"][0]["id"] == body["id"]


def test_multiple_uploads_and_search_by_name(client, indexed):
    r = client.get("/api/documents", params={"search": "eligib"}).json()
    assert [d["file_name"] for d in r["items"]] == ["Eligibility_Guidelines.pdf"]
    r = client.get("/api/documents", params={"status": "indexed"}).json()
    assert r["total"] == 3


# 2. Invalid file upload -----------------------------------------------------------------
def test_rejects_non_pdf_extension(client):
    r = upload(client, "notes.txt", b"hello", "text/plain")
    assert r.status_code == 415
    assert r.json()["error"] == "unsupported_file_type"


def test_rejects_fake_pdf_content(client):
    r = upload(client, "malware.pdf", b"MZ\x90\x00 this is an exe renamed to pdf")
    assert r.status_code == 415
    assert "not a PDF" in r.json()["message"]


def test_rejects_corrupt_pdf(client):
    r = upload(client, "broken.pdf", b"%PDF-1.7\n garbage garbage")
    assert r.status_code == 415


def test_rejects_oversized_pdf(client, settings):
    big = b"%PDF-1.7\n" + b"0" * (settings.max_upload_size_bytes + 10)
    r = upload(client, "huge.pdf", big)
    assert r.status_code == 413
    assert r.json()["error"] == "file_too_large"


def test_rejects_empty_file(client):
    assert upload(client, "empty.pdf", b"").status_code == 415


def test_missing_file_field_is_validation_error(client):
    r = client.post("/api/documents/upload")
    assert r.status_code == 422


# 3. Duplicate PDF upload ----------------------------------------------------------------
def test_duplicate_upload_rejected_by_hash(client, container, sample_pdfs):
    data = sample_pdfs["Eligibility_Guidelines.pdf"]
    first = upload(client, "Eligibility_Guidelines.pdf", data)
    assert first.status_code == 201
    calls_after_first = len(container.embedder.calls)

    # Same bytes, different file name -> still a duplicate
    dup = upload(client, "renamed_copy.pdf", data)
    assert dup.status_code == 409
    body = dup.json()
    assert body["error"] == "duplicate_document"
    assert body["details"]["existing_document_id"] == first.json()["id"]
    assert client.get("/api/documents").json()["total"] == 1
    assert len(container.embedder.calls) == calls_after_first  # nothing re-processed
    assert len(container.storage.objects) == 1                  # nothing re-stored


# 14. Document deletion ------------------------------------------------------------------
def test_delete_removes_row_chunks_and_storage(client, container, indexed):
    doc_id = indexed["Placement_Assignment.pdf"]
    path = f"{doc_id}/Placement_Assignment.pdf"
    assert path in container.storage.objects
    with container.db.connection() as conn:
        n = conn.execute("select count(*) n from document_chunks where document_id=%s", (doc_id,)).fetchone()["n"]
    assert n > 0

    r = client.delete(f"/api/documents/{doc_id}")
    assert r.status_code == 200

    assert client.get(f"/api/documents/{doc_id}").status_code == 404
    assert path not in container.storage.objects
    with container.db.connection() as conn:
        n = conn.execute("select count(*) n from document_chunks where document_id=%s", (doc_id,)).fetchone()["n"]
    assert n == 0  # chunks + embeddings removed via ON DELETE CASCADE

    # Deleted content is no longer retrievable
    answer = client.post("/api/chat", json={"question": "What CGPA is required for eligibility?"}).json()
    assert all(s["file_name"] != "Placement_Assignment.pdf" for s in answer["message"]["sources"])


def test_delete_unknown_document_404(client):
    r = client.delete("/api/documents/00000000-0000-0000-0000-000000000000")
    assert r.status_code == 404


# 15. Failed document reprocessing -------------------------------------------------------
def test_failed_document_can_be_reprocessed(client, container, sample_pdfs):
    container.embedder.fail_next = 1  # embedding API outage during first attempt
    r = upload(client, "Eligibility_Guidelines.pdf", sample_pdfs["Eligibility_Guidelines.pdf"])
    doc_id = r.json()["id"]
    failed = wait_status(client, doc_id, {"indexed", "failed"})
    assert failed["status"] == "failed"
    assert "simulated outage" in failed["error_message"]
    assert failed["total_chunks"] == 0

    r = client.post(f"/api/documents/{doc_id}/reprocess")
    assert r.status_code == 202
    ok = wait_status(client, doc_id, {"indexed", "failed"})
    assert ok["status"] == "indexed"
    assert ok["error_message"] is None
    assert ok["total_chunks"] >= 3


def test_image_only_pdf_fails_with_clear_error(client):
    doc = pymupdf.open()
    page = doc.new_page()
    page.draw_rect(pymupdf.Rect(50, 50, 300, 300), color=(0, 0, 0), fill=(0.5, 0.5, 0.5))
    data = doc.tobytes()
    r = upload(client, "scanned.pdf", data)
    assert r.status_code == 201
    final = wait_status(client, r.json()["id"], {"indexed", "failed"})
    assert final["status"] == "failed"
    assert "No extractable text" in final["error_message"]


def test_reprocess_indexed_document_is_idempotent(client, indexed):
    doc_id = indexed["Remote_Work_Policy.pdf"]
    before = client.get(f"/api/documents/{doc_id}").json()
    assert client.post(f"/api/documents/{doc_id}/reprocess").status_code == 202
    after = wait_status(client, doc_id, {"indexed", "failed"})
    assert after["status"] == "indexed" and after["total_chunks"] == before["total_chunks"]


# 16. Backend health check ---------------------------------------------------------------
def test_health_check(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["checks"]["database"] == "ok"
    assert body["checks"]["storage"] == "ok"
    assert body["config"]["embedding_dimensions"] == 1536
    assert body["config"]["retrieval_top_k"] == 5


def test_document_detail_and_signed_url(client, indexed):
    doc_id = indexed["Placement_Assignment.pdf"]
    detail = client.get(f"/api/documents/{doc_id}").json()
    assert detail["total_chunks"] == len(detail["chunks"])
    assert {c["page_number"] for c in detail["chunks"]} == {1, 2, 3, 4, 5}
    url = client.get(f"/api/documents/{doc_id}/file-url").json()
    assert url["url"].startswith("https://") and url["expires_in"] == 3600


def test_stats(client, indexed):
    client.post("/api/chat", json={"question": "What is the stipend?"})
    s = client.get("/api/stats").json()
    assert s["total_documents"] == 3 and s["indexed_documents"] == 3
    assert s["total_questions"] == 1 and s["total_chunks"] > 0
    assert s["storage_bytes"] > 0 and len(s["recent_documents"]) == 3
