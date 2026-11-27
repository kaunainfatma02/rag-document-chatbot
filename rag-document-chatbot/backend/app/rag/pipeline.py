"""The RAG pipeline: embed question -> pgvector search -> context -> LLM -> cited answer."""

from __future__ import annotations

import logging
import re
from collections.abc import Iterator
from dataclasses import dataclass
from uuid import UUID

from app.core.config import FALLBACK_ANSWER, Settings
from app.database.connection import Database
from app.database.repositories import ChunkRepository
from app.models.domain import RagAnswer, RetrievedChunk, Source
from app.rag.embeddings import Embedder
from app.rag.llm import ChatModel
from app.rag.prompt import BuiltContext, build_context, build_messages
from app.rag.tokenizer import Tokenizer

logger = logging.getLogger(__name__)

_CITATION = re.compile(r"\[\s*S(\d+)\s*\]")
_CITATION_GROUP = re.compile(r"\[\s*S\d+(?:\s*,\s*S?\d+)+\s*\]")
_FALLBACK_KEY = "couldn't find sufficient information"


@dataclass(slots=True)
class PreparedQuery:
    question: str
    retrieved: list[RetrievedChunk]
    context: BuiltContext | None
    messages: list[dict[str, str]] | None


def _normalise_groups(text: str) -> str:
    """Turn "[S1, S2]" / "[S1,2]" into "[S1][S2]" so every marker is parsed."""
    def repl(m: re.Match[str]) -> str:
        nums = re.findall(r"\d+", m.group(0))
        return "".join(f"[S{n}]" for n in nums)
    return _CITATION_GROUP.sub(repl, text)


def is_fallback(text: str) -> bool:
    return _FALLBACK_KEY in text.lower().replace("’", "'")


def finalize_answer(raw: str, context: BuiltContext) -> RagAnswer:
    """Validate citations against the chunks actually given to the model.

    * Markers that reference a non-existent source are stripped (no invented references).
    * Sources are built only from retrieved chunks, never from text the model wrote.
    * A fallback answer carries no sources.
    """
    text = _normalise_groups(raw.strip())
    valid = {i + 1: c for i, c in enumerate(context.chunks)}

    cited: list[int] = []
    def check(m: re.Match[str]) -> str:
        n = int(m.group(1))
        if n in valid:
            if n not in cited:
                cited.append(n)
            return f"[S{n}]"
        return ""  # drop hallucinated marker
    text = _CITATION.sub(check, text)
    text = re.sub(r"[ \t]+([.,;:])", r"\1", text).strip()

    if not text or (is_fallback(text) and not cited):
        return RagAnswer(content=FALLBACK_ANSWER, sources=[], found=False, retrieved=len(context.chunks))

    if not cited:
        # Model answered without markers: attribute to the passages it was given (all genuinely
        # retrieved), so the user can still verify. We never fabricate a source.
        cited = list(valid.keys())

    sources: list[Source] = []
    seen: set[tuple[str, int]] = set()
    for n in cited:
        c = valid[n]
        key = (str(c.document_id), c.page_number)
        if key in seen:
            # Same page cited via another chunk: keep the marker resolvable by pointing at first ref.
            first = next(s for s in sources if (s.document_id, s.page_number) == key)
            text = text.replace(f"[S{n}]", f"[S{first.ref}]")
            continue
        seen.add(key)
        snippet = re.sub(r"\s+", " ", c.content).strip()
        sources.append(
            Source(
                ref=n,
                document_id=str(c.document_id),
                file_name=c.file_name,
                page_number=c.page_number,
                chunk_index=c.chunk_index,
                similarity=c.similarity,
                snippet=snippet[:280] + ("…" if len(snippet) > 280 else ""),
            )
        )
    # Collapse duplicate adjacent markers produced by the remapping above.
    text = re.sub(r"(\[S\d+\])(?:\1)+", r"\1", text)
    return RagAnswer(content=text, sources=sources, found=True, retrieved=len(context.chunks))


class RagPipeline:
    def __init__(
        self,
        *,
        db: Database,
        embedder: Embedder,
        llm: ChatModel,
        tokenizer: Tokenizer,
        settings: Settings,
        chunks: ChunkRepository | None = None,
    ) -> None:
        self.db = db
        self.embedder = embedder
        self.llm = llm
        self.tokenizer = tokenizer
        self.settings = settings
        self.chunks = chunks or ChunkRepository()

    def retrieve(
        self,
        question: str,
        *,
        top_k: int | None = None,
        threshold: float | None = None,
        document_ids: list[UUID] | None = None,
    ) -> list[RetrievedChunk]:
        query_vector = self.embedder.embed([question])[0]
        with self.db.connection() as conn:
            results = self.chunks.match(
                conn,
                query_vector,
                top_k=top_k or self.settings.retrieval_top_k,
                threshold=self.settings.similarity_threshold if threshold is None else threshold,
                document_ids=document_ids,
            )
        logger.info(
            "Retrieved %d chunks (top similarity %.3f) for question of %d chars",
            len(results), results[0].similarity if results else 0.0, len(question),
        )
        return results

    def prepare(
        self,
        question: str,
        *,
        top_k: int | None = None,
        document_ids: list[UUID] | None = None,
        history: list[dict[str, str]] | None = None,
    ) -> PreparedQuery:
        retrieved = self.retrieve(question, top_k=top_k, document_ids=document_ids)
        if not retrieved:
            return PreparedQuery(question, [], None, None)
        context = build_context(retrieved, self.tokenizer, self.settings.max_context_tokens)
        return PreparedQuery(question, retrieved, context, build_messages(question, context, history))

    def answer(self, question: str, **kwargs) -> RagAnswer:
        prepared = self.prepare(question, **kwargs)
        if prepared.context is None:
            # Nothing passed the similarity threshold: don't even ask the LLM.
            return RagAnswer(content=FALLBACK_ANSWER, sources=[], found=False, retrieved=0)
        raw = self.llm.complete(prepared.messages)
        return finalize_answer(raw, prepared.context)

    def stream_answer(self, prepared: PreparedQuery) -> Iterator[str]:
        if prepared.context is None:
            yield FALLBACK_ANSWER
            return
        yield from self.llm.stream(prepared.messages)
