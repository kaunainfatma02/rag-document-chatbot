"""Extraction, page numbers, chunking, embeddings, vector storage (cases 4-8)."""

from __future__ import annotations

import re
import uuid

import numpy as np
import pytest

from app.core.exceptions import ExtractionError
from app.database.repositories import _vec_to_list
from app.rag.chunking import chunk_pages
from app.rag.extraction import clean_text, extract_pages
from app.rag.tokenizer import get_tokenizer
from generate_samples import build
from tests.conftest import upload, wait_status


# 4. PDF text extraction -----------------------------------------------------------------
def test_extracts_text_from_every_page(sample_pdfs):
    pages, total = extract_pages(sample_pdfs["Placement_Assignment.pdf"])
    assert total == 5
    assert len(pages) == 5
    assert "bachelor's degree in Computer Science" in pages[3].text
    assert "Saturday, 28 November 2026" in pages[1].text


def test_extraction_error_on_garbage():
    with pytest.raises(ExtractionError):
        extract_pages(b"%PDF-1.4 not really a pdf")


def test_clean_text_rejoins_hyphenation_and_reflows():
    raw = "Candi-\ndates must have\na degree.\n\n\n\nSecond   paragraph\x00 here."
    assert clean_text(raw) == "Candidates must have a degree.\n\nSecond paragraph here."


# 5. Page-number preservation ------------------------------------------------------------
def test_page_numbers_preserved_with_blank_page(sample_pdfs):
    pages, total = extract_pages(sample_pdfs["Remote_Work_Policy.pdf"])
    assert total == 3
    assert [p.page_number for p in pages] == [1, 3]  # blank page 2 skipped, numbering intact
    assert "VPN" in pages[1].text


def test_chunks_in_db_keep_page_numbers(client, container, indexed):
    doc_id = indexed["Remote_Work_Policy.pdf"]
    with container.db.connection() as conn:
        rows = conn.execute(
            "select page_number, content from document_chunks where document_id=%s order by chunk_index",
            (doc_id,),
        ).fetchall()
    by_page = {r["page_number"]: r["content"] for r in rows}
    assert set(by_page) == {1, 3}
    assert "USD 500" in by_page[1]
    assert "full-disk encryption" in by_page[3]


# 6. Chunk generation --------------------------------------------------------------------
def test_chunk_size_overlap_and_metadata(tmp_path):
    tok = get_tokenizer()
    sentences = [
        f"Section {i} explains rule number {i} of the handbook, covering approvals, budgets and reporting duties."
        for i in range(1, 260)
    ]
    path = build("Long.pdf", [("Handbook", [" ".join(sentences[i : i + 8]) for i in range(0, len(sentences), 8)])],
                 tmp_path)
    pages, _ = extract_pages(path.read_bytes())
    doc_id = uuid.uuid4()
    chunks = chunk_pages(pages, document_id=doc_id, document_name="Long.pdf", tokenizer=tok,
                         chunk_size=300, overlap=60)
    assert len(chunks) > 3
    for i, c in enumerate(chunks):
        assert c.chunk_index == i
        assert c.document_id == doc_id and c.document_name == "Long.pdf"
        assert c.page_number >= 1
        assert c.token_count <= 300 * 1.05
        assert len(c.content_hash) == 64
    # Overlap: consecutive chunks on the same page share text
    same_page = [(a, b) for a, b in zip(chunks, chunks[1:]) if a.page_number == b.page_number]
    assert same_page, "expected multi-chunk pages"
    for a, b in same_page:
        tail = re.split(r"(?<=[.!?])\s+", a.content)[-1]
        assert tail in b.content, "last sentence of a chunk should be carried into the next"
    # Every original sentence survives chunking
    joined = "\n".join(c.content for c in chunks)
    for s in sentences:
        assert s in joined.replace("\n", " ")


def test_chunks_never_span_pages(sample_pdfs):
    pages, _ = extract_pages(sample_pdfs["Placement_Assignment.pdf"])
    chunks = chunk_pages(pages, document_id=uuid.uuid4(), document_name="P.pdf", tokenizer=get_tokenizer())
    for c in chunks:
        page_text = " ".join(next(p.text for p in pages if p.page_number == c.page_number).split())
        for line in c.content.split("\n"):
            assert " ".join(line.split()) in page_text


def test_overlap_must_be_smaller_than_size(sample_pdfs):
    pages, _ = extract_pages(sample_pdfs["Placement_Assignment.pdf"])
    with pytest.raises(ValueError):
        chunk_pages(pages, document_id=uuid.uuid4(), document_name="x", tokenizer=get_tokenizer(),
                    chunk_size=100, overlap=100)


# 7. Embedding generation ----------------------------------------------------------------
def test_embeddings_generated_in_batches_with_correct_dimension(client, container, settings, sample_pdfs):
    container.settings.embedding_batch_size = 2
    r = upload(client, "Placement_Assignment.pdf", sample_pdfs["Placement_Assignment.pdf"])
    final = wait_status(client, r.json()["id"], {"indexed", "failed"})
    assert final["status"] == "indexed"
    # One embed() call for the whole document (the real OpenAIEmbedder splits it into
    # EMBEDDING_BATCH_SIZE requests internally - see test_openai_embedder_batches).
    assert container.embedder.calls == [final["total_chunks"]]
    with container.db.connection() as conn:
        dims = conn.execute(
            "select distinct vector_dims(embedding) d from document_chunks"
        ).fetchall()
    assert [d["d"] for d in dims] == [1536]


def test_identical_content_reuses_embeddings(client, container, sample_pdfs, tmp_path):
    from generate_samples import DOCS

    upload(client, "Eligibility_Guidelines.pdf", sample_pdfs["Eligibility_Guidelines.pdf"])
    calls_before = list(container.embedder.calls)
    # Same text, different PDF metadata -> different file hash, identical chunks
    copy = build("Eligibility_Copy.pdf", DOCS["Eligibility_Guidelines.pdf"], tmp_path).read_bytes()
    assert copy != sample_pdfs["Eligibility_Guidelines.pdf"]
    r = upload(client, "Eligibility_Copy.pdf", copy)
    assert r.status_code == 201
    assert wait_status(client, r.json()["id"], {"indexed", "failed"})["status"] == "indexed"
    assert container.embedder.calls == calls_before  # no new embedding API calls


def test_openai_embedder_batches(monkeypatch):
    """The real OpenAIEmbedder (HTTP layer stubbed) splits inputs into batches and checks dimensions."""
    from types import SimpleNamespace

    from app.rag.embeddings import OpenAIEmbedder

    emb = OpenAIEmbedder(api_key="sk-test", dimensions=4, batch_size=3)
    seen = []

    def create(model, input, dimensions):
        seen.append(len(input))
        return SimpleNamespace(data=[SimpleNamespace(index=i, embedding=[0.1] * dimensions)
                                     for i in reversed(range(len(input)))])

    monkeypatch.setattr(emb._client.embeddings, "create", create)
    out = emb.embed([f"t{i}" for i in range(7)])
    assert seen == [3, 3, 1] and len(out) == 7 and all(len(v) == 4 for v in out)


def test_openai_embedder_retries_transient_errors(monkeypatch):
    import httpx
    import openai

    from app.rag import embeddings as mod
    from app.rag.embeddings import OpenAIEmbedder
    from types import SimpleNamespace

    monkeypatch.setattr(mod.time, "sleep", lambda s: None)
    emb = OpenAIEmbedder(api_key="sk-test", dimensions=2, batch_size=10, max_retries=3)
    attempts = {"n": 0}
    req = httpx.Request("POST", "https://api.openai.com/v1/embeddings")

    def create(model, input, dimensions):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise openai.RateLimitError("slow down", response=httpx.Response(429, request=req), body=None)
        return SimpleNamespace(data=[SimpleNamespace(index=0, embedding=[1.0, 0.0])])

    monkeypatch.setattr(emb._client.embeddings, "create", create)
    assert emb.embed(["x"]) == [[1.0, 0.0]] and attempts["n"] == 3


# 8. Vector storage ----------------------------------------------------------------------
def test_vectors_stored_in_pgvector_and_match_embedder(client, container, indexed):
    doc_id = indexed["Eligibility_Guidelines.pdf"]
    with container.db.connection() as conn:
        rows = conn.execute(
            """select c.content, c.embedding, pg_typeof(c.embedding)::text t, d.file_name
                 from document_chunks c join documents d on d.id=c.document_id
                where c.document_id=%s order by chunk_index""",
            (doc_id,),
        ).fetchall()
    assert rows and all(r["t"] == "vector" for r in rows)
    expected = container.embedder.embed([rows[0]["content"]])[0]
    assert np.allclose(np.asarray(_vec_to_list(rows[0]["embedding"])), expected, atol=1e-6)
    assert rows[0]["file_name"] == "Eligibility_Guidelines.pdf"
