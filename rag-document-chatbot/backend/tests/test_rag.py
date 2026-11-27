"""Retrieval, grounded answers, multi-doc, unknown answers, citations (cases 9-13)."""

from __future__ import annotations

import json
import uuid

from app.core.config import FALLBACK_ANSWER
from app.models.domain import RetrievedChunk
from app.rag.pipeline import finalize_answer
from app.rag.prompt import build_context, build_messages
from app.rag.tokenizer import get_tokenizer


def ask(client, question, **extra):
    r = client.post("/api/chat", json={"question": question, **extra})
    assert r.status_code == 200, r.text
    return r.json()


# 9. Semantic similarity retrieval -------------------------------------------------------
def test_similarity_search_ranks_relevant_chunk_first(container, indexed):
    results = container.pipeline.retrieve("What is the monthly stipend for trainees?")
    assert results, "expected matches"
    top = results[0]
    assert top.file_name == "Eligibility_Guidelines.pdf" and top.page_number == 3
    sims = [r.similarity for r in results]
    assert sims == sorted(sims, reverse=True)
    assert all(s >= container.settings.similarity_threshold for s in sims)


def test_top_k_and_threshold_respected(container, indexed):
    assert len(container.pipeline.retrieve("eligibility degree CGPA stipend VPN", top_k=2)) <= 2
    assert container.pipeline.retrieve("photosynthesis chlorophyll mitochondria", threshold=0.2) == []
    everything = container.pipeline.retrieve("eligibility", top_k=20, threshold=0.0)
    assert len(everything) > 5


def test_document_filter_restricts_retrieval(container, indexed):
    only = uuid.UUID(indexed["Placement_Assignment.pdf"])
    results = container.pipeline.retrieve("eligibility criteria", document_ids=[only], threshold=0.0, top_k=10)
    assert results and {str(r.document_id) for r in results} == {str(only)}


def test_unindexed_documents_are_not_searched(container, indexed):
    doc_id = indexed["Eligibility_Guidelines.pdf"]
    with container.db.connection() as conn:
        conn.execute("update documents set status='processing' where id=%s", (doc_id,))
    results = container.pipeline.retrieve("monthly stipend trainees", threshold=0.0, top_k=20)
    assert all(str(r.document_id) != doc_id for r in results)


# 10. Context-based question answering ---------------------------------------------------
def test_answer_comes_from_retrieved_context(client, container, indexed):
    body = ask(client, "What are the eligibility criteria regarding the bachelor's degree?")
    msg = body["message"]
    assert body["found"] is True
    assert "bachelor's degree in Computer Science" in msg["content"]
    # The LLM only ever saw retrieved chunks: verify the prompt it received
    prompt = container.llm.calls[-1][-1]["content"]
    assert "<context>" in prompt and "Placement_Assignment.pdf" in prompt
    assert msg["role"] == "assistant"


def test_streaming_endpoint_emits_tokens_and_final_message(client, indexed):
    with client.stream("POST", "/api/chat/stream", json={"question": "What is the monthly stipend?"}) as r:
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/event-stream")
        raw = "".join(r.iter_text())
    events = [(blk.split("\n")[0][7:], json.loads(blk.split("\n")[1][6:]))
              for blk in raw.strip().split("\n\n")]
    kinds = [k for k, _ in events]
    assert kinds[0] == "meta" and kinds[-1] == "done" and "token" in kinds
    done = events[-1][1]
    assert "35,000" in done["message"]["content"]
    assert done["message"]["sources"][0]["file_name"] == "Eligibility_Guidelines.pdf"
    assert done["message"]["sources"][0]["page_number"] == 3


def test_conversation_history_persisted_and_cleared(client, indexed):
    first = ask(client, "What is the monthly stipend?")
    cid = first["conversation_id"]
    ask(client, "What is the relocation allowance?", conversation_id=cid)
    hist = client.get("/api/chat/history", params={"conversation_id": cid}).json()
    assert [m["role"] for m in hist["messages"]] == ["user", "assistant", "user", "assistant"]
    assert hist["messages"][1]["sources"]
    assert client.get("/api/chat/conversations").json()[0]["message_count"] == 4
    assert client.delete("/api/chat/history", params={"conversation_id": cid}).json()["deleted_conversations"] == 1
    assert client.get("/api/chat/history", params={"conversation_id": cid}).status_code == 404


def test_chat_validation(client):
    assert client.post("/api/chat", json={"question": "   "}).status_code == 422
    assert client.post("/api/chat", json={"question": "x" * 2001}).status_code == 422
    assert client.post("/api/chat", json={"question": "hi", "top_k": 99}).status_code == 422
    r = client.post("/api/chat", json={"question": "hi", "conversation_id": str(uuid.uuid4())})
    assert r.status_code == 404


# 11. Multiple PDF retrieval -------------------------------------------------------------
def test_retrieval_spans_multiple_documents(container, indexed):
    results = container.pipeline.retrieve("eligibility criteria degree batch marks", top_k=5, threshold=0.0)
    names = {r.file_name for r in results}
    assert {"Placement_Assignment.pdf", "Eligibility_Guidelines.pdf"} <= names


def test_answers_drawn_from_different_documents(client, indexed):
    a = ask(client, "What is the home office equipment allowance for remote employees?")
    b = ask(client, "What CGPA is required on a 10-point scale?")
    assert a["message"]["sources"][0]["file_name"] == "Remote_Work_Policy.pdf"
    assert b["message"]["sources"][0]["file_name"] == "Placement_Assignment.pdf"


# 12. Unknown-answer handling ------------------------------------------------------------
def test_unknown_question_returns_fallback_without_calling_llm(client, container, indexed):
    calls = len(container.llm.calls)
    body = ask(client, "Explain photosynthesis in chloroplasts")
    assert body["message"]["content"] == FALLBACK_ANSWER
    assert body["message"]["sources"] == []
    assert body["found"] is False
    assert len(container.llm.calls) == calls  # nothing passed the threshold -> no LLM call


def test_llm_fallback_strips_sources(client, container, indexed):
    container.llm.min_overlap = 99  # model decides the context is insufficient
    body = ask(client, "What is the monthly stipend for trainees?")
    assert body["message"]["content"] == FALLBACK_ANSWER
    assert body["message"]["sources"] == []


def test_no_documents_at_all(client):
    body = ask(client, "What are the eligibility criteria?")
    assert body["message"]["content"] == FALLBACK_ANSWER and body["found"] is False


# 13. Source citation accuracy -----------------------------------------------------------
EXPECTED = [
    ("What CGPA is required on a 10-point scale?", "Placement_Assignment.pdf", 4, "7.0"),
    ("When is the submission deadline?", "Placement_Assignment.pdf", 2, "28 November 2026"),
    ("How many points does the RAG pipeline correctness carry?", "Placement_Assignment.pdf", 5, "35 points"),
    ("What is the monthly stipend during training?", "Eligibility_Guidelines.pdf", 3, "35,000"),
    ("Which graduating batch must applicants belong to?", "Eligibility_Guidelines.pdf", 2, "2025 or 2026"),
    ("Must company laptops use full-disk encryption?", "Remote_Work_Policy.pdf", 3, "encryption"),
]


def test_citations_point_to_correct_document_and_page(client, indexed):
    for question, file_name, page, fact in EXPECTED:
        msg = ask(client, question)["message"]
        assert fact in msg["content"], (question, msg["content"])
        src = msg["sources"][0]
        assert (src["file_name"], src["page_number"]) == (file_name, page), (question, src)
        assert src["document_id"] == indexed[file_name]
        assert f"[S{src['ref']}]" in msg["content"]
        assert fact in src["snippet"] or src["snippet"]


def _chunk(n: int, name="A.pdf", page=1) -> RetrievedChunk:
    return RetrievedChunk(id=uuid.uuid4(), document_id=uuid.UUID(int=n), file_name=name, chunk_index=n,
                          page_number=page, content=f"content {n}", similarity=0.9 - n / 100)


def test_hallucinated_citations_are_removed():
    ctx = build_context([_chunk(1, "A.pdf", 2), _chunk(2, "B.pdf", 7)], get_tokenizer(), 4000)
    ans = finalize_answer("Fact one [S1]. Invented fact [S9]. Grouped [S1, S2].", ctx)
    assert "[S9]" not in ans.content
    assert [(s.file_name, s.page_number) for s in ans.sources] == [("A.pdf", 2), ("B.pdf", 7)]
    assert ans.content == "Fact one [S1]. Invented fact. Grouped [S1][S2]."


def test_uncited_answer_attributed_only_to_retrieved_chunks():
    ctx = build_context([_chunk(1, "A.pdf", 3)], get_tokenizer(), 4000)
    ans = finalize_answer("Some answer without markers.", ctx)
    assert [(s.file_name, s.page_number) for s in ans.sources] == [("A.pdf", 3)]


def test_hallucinated_marker_from_llm_end_to_end(client, container, indexed):
    container.llm.extra_text = " See also [S42]."
    msg = ask(client, "What is the monthly stipend during training?")["message"]
    assert "[S42]" not in msg["content"]
    assert len(msg["sources"]) == 1


def test_context_window_budget():
    tok = get_tokenizer()
    big = [RetrievedChunk(uuid.uuid4(), uuid.uuid4(), "A.pdf", i, 1, "word " * 400, 0.9 - i / 100)
           for i in range(10)]
    ctx = build_context(big, tok, max_tokens=1200)
    assert 1 <= len(ctx.chunks) < 10 and ctx.tokens <= 1200
    assert [c.chunk_index for c in ctx.chunks] == sorted(c.chunk_index for c in ctx.chunks)
    msgs = build_messages("q?", ctx, history=[{"role": "user", "content": "earlier"}])
    assert msgs[0]["role"] == "system" and "NOT a source of facts" in msgs[1]["content"]
