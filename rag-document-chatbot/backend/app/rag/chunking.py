"""Page-aware, token-bounded chunking with overlap.

Design choice: a chunk never crosses a page boundary. That costs a few extra
(smaller) chunks on short pages, but guarantees every chunk maps to exactly one
page number, so citations like "Report.pdf - Page 4" are always precise.

Within a page, text is split on natural boundaries (paragraph -> sentence ->
words) and packed greedily up to `chunk_size` tokens. Consecutive chunks of the
same page share up to `overlap` tokens of trailing sentences so facts that
straddle a boundary remain retrievable.
"""

from __future__ import annotations

import hashlib
import re
from uuid import UUID

from app.models.domain import PageText, TextChunk
from app.rag.tokenizer import Tokenizer

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?;:])\s+(?=[\"'(\[A-Z0-9•-])")


def _split_units(text: str, tokenizer: Tokenizer, max_tokens: int) -> list[tuple[str, int, int]]:
    """Break text into sentence-level (unit, token_count, paragraph_index) pieces <= max_tokens.

    Sentence granularity keeps overlap meaningful: the trailing sentences of one
    chunk can be carried into the next even when paragraphs are long.
    """
    units: list[tuple[str, int, int]] = []
    for p_idx, para in enumerate(text.split("\n\n")):
        para = para.strip()
        if not para:
            continue
        for sentence in _SENTENCE_SPLIT.split(para):
            sentence = sentence.strip()
            if not sentence:
                continue
            sn = tokenizer.count(sentence)
            if sn <= max_tokens:
                units.append((sentence, sn, p_idx))
                continue
            # A single enormous "sentence" (tables, run-on text): hard-split on words.
            buf: list[str] = []
            for word in sentence.split():
                candidate = " ".join([*buf, word])
                if buf and tokenizer.count(candidate) > max_tokens:
                    piece = " ".join(buf)
                    units.append((piece, tokenizer.count(piece), p_idx))
                    buf = [word]
                else:
                    buf.append(word)
            if buf:
                piece = " ".join(buf)
                units.append((piece, tokenizer.count(piece), p_idx))
    return units


def _join(window: list[tuple[str, int, int]]) -> str:
    out: list[str] = []
    prev_para = None
    for text, _, para in window:
        if out:
            out.append("\n" if para != prev_para else " ")
        out.append(text)
        prev_para = para
    return "".join(out).strip()


def content_hash(model: str, content: str) -> str:
    return hashlib.sha256(f"{model}\n{content}".encode("utf-8")).hexdigest()


def chunk_pages(
    pages: list[PageText],
    *,
    document_id: UUID,
    document_name: str,
    tokenizer: Tokenizer,
    chunk_size: int = 900,
    overlap: int = 120,
    embedding_model: str = "text-embedding-3-small",
) -> list[TextChunk]:
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")

    chunks: list[TextChunk] = []
    for page in pages:
        units = _split_units(page.text, tokenizer, chunk_size)
        window: list[tuple[str, int, int]] = []
        window_tokens = 0
        has_new_content = False  # avoid emitting a chunk that is only overlap

        def emit() -> None:
            text = _join(window)
            if not text:
                return
            chunks.append(
                TextChunk(
                    document_id=document_id,
                    document_name=document_name,
                    chunk_index=len(chunks),
                    page_number=page.page_number,
                    content=text,
                    token_count=tokenizer.count(text),
                    content_hash=content_hash(embedding_model, text),
                )
            )

        for unit, n, para in units:
            if window and window_tokens + n > chunk_size:
                emit()
                # Carry trailing units forward as overlap (bounded by `overlap` tokens).
                carry: list[tuple[str, int, int]] = []
                carry_tokens = 0
                for item in reversed(window):
                    if carry_tokens + item[1] > overlap:
                        break
                    carry.insert(0, item)
                    carry_tokens += item[1]
                # Make sure overlap + next unit fits in a chunk.
                while carry and carry_tokens + n > chunk_size:
                    carry_tokens -= carry.pop(0)[1]
                window, window_tokens = carry, carry_tokens
                has_new_content = False
            window.append((unit, n, para))
            window_tokens += n
            has_new_content = True
        if window and has_new_content:
            emit()
    return chunks
