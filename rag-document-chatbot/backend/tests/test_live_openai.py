"""Live end-to-end checks against the real OpenAI API.

Skipped unless OPENAI_API_KEY is set:
  OPENAI_API_KEY=sk-... pytest tests/test_live_openai.py -v
Uses the real embedder + LLM with the real Postgres/pgvector test database
(Storage stays in-memory so no Supabase project is needed).
"""

from __future__ import annotations

import os

import pytest

from app.core.config import FALLBACK_ANSWER
from app.rag.embeddings import OpenAIEmbedder
from app.rag.llm import OpenAIChatModel
from tests.conftest import upload, wait_status

pytestmark = pytest.mark.skipif(not os.environ.get("OPENAI_API_KEY"), reason="OPENAI_API_KEY not set")


@pytest.fixture
def live(container, settings):
    key = os.environ["OPENAI_API_KEY"]
    container.settings.similarity_threshold = 0.30
    container.embedder = OpenAIEmbedder(api_key=key, model=settings.embedding_model,
                                        dimensions=settings.embedding_dimensions)
    container.llm = OpenAIChatModel(api_key=key, model=os.environ.get("LLM_MODEL", "gpt-4o-mini"))
    container.__post_init__()  # rebuild services with the live clients
    return container


def test_live_rag_round_trip(live, client, sample_pdfs):
    for name, data in sample_pdfs.items():
        doc = upload(client, name, data).json()
        assert wait_status(client, doc["id"], {"indexed", "failed"}, timeout=120)["status"] == "indexed"

    r = client.post("/api/chat", json={"question": "What are the eligibility criteria mentioned in the document?"})
    msg = r.json()["message"]
    assert "Computer Science" in msg["content"]
    assert ("Placement_Assignment.pdf", 4) in {(s["file_name"], s["page_number"]) for s in msg["sources"]}

    r = client.post("/api/chat", json={"question": "Who won the 1998 FIFA World Cup?"})
    assert r.json()["message"]["content"] == FALLBACK_ANSWER
    assert r.json()["message"]["sources"] == []
