"""Test doubles for the *external* services only (OpenAI, Supabase Storage).

Everything else in the tests is real: PyMuPDF extraction, chunking, the
Postgres + pgvector database, the match_document_chunks() SQL function, the
FastAPI app, prompt building and citation validation.

The doubles are deterministic so assertions are stable and the suite runs
without API keys or network. `test_live_openai.py` exercises the real OpenAI
client when OPENAI_API_KEY is set.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Iterator

from app.core.config import FALLBACK_ANSWER
from app.core.exceptions import ExternalServiceError, NotFound

_WORD = re.compile(r"[a-z0-9]+")
STOPWORDS = set(
    "a an the of to in on for and or is are was were be been by with as at from that this these those it its "
    "what which who whom how when where why do does did can could should would may might must not no any all "
    "there their they them we you your our i me my mentioned document documents say says about tell please".split()
)


def terms(text: str) -> list[str]:
    out = []
    for w in _WORD.findall(text.lower()):
        if w in STOPWORDS or len(w) < 2:
            continue
        if len(w) > 4 and w.endswith("s"):
            w = w[:-1]  # crude singularisation: "criteria"/"criterion" aside, good enough
        out.append(w)
    return out


class HashingEmbedder:
    """Bag-of-words feature hashing into a unit vector of the configured dimension.

    Cosine similarity between two texts is then proportional to their term overlap,
    which gives realistic retrieval behaviour (relevant chunk ranks first, unrelated
    questions fall below the threshold) without calling a paid API.
    """

    def __init__(self, model: str = "text-embedding-3-small", dimensions: int = 1536) -> None:
        self.model = model
        self.dimensions = dimensions
        self.calls: list[int] = []      # batch sizes, to assert batching / caching
        self.fail_next = 0              # simulate transient-then-fatal API failure

    def embed(self, texts: list[str]) -> list[list[float]]:
        if self.fail_next > 0:
            self.fail_next -= 1
            raise ExternalServiceError("Embedding request failed after 4 attempts: simulated outage")
        self.calls.append(len(texts))
        vectors = []
        for text in texts:
            v = [0.0] * self.dimensions
            for t in terms(text):
                h = int(hashlib.md5(t.encode()).hexdigest(), 16)
                v[h % self.dimensions] += 1.0 if (h >> 64) & 1 else -1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            if norm == 1.0 and not any(v):
                v[0] = 1.0
            vectors.append([x / norm for x in v])
        return vectors


_SOURCE_RE = re.compile(r'<source id="S(\d+)" document="([^"]+)" page="(\d+)">\n(.*?)\n</source>', re.S)


class ExtractiveLLM:
    """Stands in for the chat model. Behaves like an obedient RAG model:
    picks the context sentence with the highest term overlap with the question and
    cites it; answers with the fallback sentence when nothing overlaps enough.
    """

    def __init__(self, model: str = "fake-llm", min_overlap: int = 2, extra_text: str = "") -> None:
        self.model = model
        self.min_overlap = min_overlap
        self.extra_text = extra_text   # e.g. a hallucinated "[S9]" to test citation validation
        self.calls: list[list[dict[str, str]]] = []

    def _answer(self, messages: list[dict[str, str]]) -> str:
        self.calls.append(messages)
        user = messages[-1]["content"]
        question = user.rsplit("Question:", 1)[-1]
        q_terms = set(terms(question))
        best: tuple[int, int, str] | None = None
        for sid, _doc, _page, content in _SOURCE_RE.findall(user):
            for sentence in re.split(r"(?<=[.!?])\s+", content.replace("\n", " ")):
                score = len(q_terms & set(terms(sentence)))
                if best is None or score > best[0]:
                    best = (score, int(sid), sentence.strip())
        if best is None or best[0] < self.min_overlap:
            return FALLBACK_ANSWER
        return f"{best[2]} [S{best[1]}]{self.extra_text}"

    def complete(self, messages: list[dict[str, str]]) -> str:
        return self._answer(messages)

    def stream(self, messages: list[dict[str, str]]) -> Iterator[str]:
        text = self._answer(messages)
        for i in range(0, len(text), 12):
            yield text[i : i + 12]


class InMemoryStorage:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}
        self.fail_download = False

    def upload(self, path: str, data: bytes, content_type: str = "application/pdf") -> None:
        if path in self.objects:
            raise ExternalServiceError("Storage upload failed (409)")
        self.objects[path] = data

    def download(self, path: str) -> bytes:
        if self.fail_download:
            raise ExternalServiceError("Storage download failed (503)")
        if path not in self.objects:
            raise NotFound(f"Storage object not found: {path}")
        return self.objects[path]

    def delete(self, path: str) -> None:
        self.objects.pop(path, None)

    def signed_url(self, path: str, expires_in: int) -> str:
        return f"https://storage.test/sign/{path}?token=t&expires={expires_in}"

    def health(self) -> bool:
        return True
