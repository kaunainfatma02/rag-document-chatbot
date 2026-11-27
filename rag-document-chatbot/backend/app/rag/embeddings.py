"""Embedding generation (OpenAI text-embedding-3-small by default).

* Batches inputs (EMBEDDING_BATCH_SIZE per request).
* Retries transient failures (429 / 5xx / timeouts / connection) with exponential backoff.
* Verifies the returned vector dimension matches the pgvector column.
"""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from typing import Protocol, TypeVar

import openai

from app.core.exceptions import ExternalServiceError, ServiceNotConfigured

logger = logging.getLogger(__name__)
T = TypeVar("T")

_TRANSIENT = (
    openai.RateLimitError,
    openai.APITimeoutError,
    openai.APIConnectionError,
    openai.InternalServerError,
)


class Embedder(Protocol):
    model: str
    dimensions: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def with_retries(fn: Callable[[], T], *, attempts: int, what: str, base_delay: float = 1.0) -> T:
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except _TRANSIENT as exc:
            if attempt == attempts:
                raise ExternalServiceError(f"{what} failed after {attempts} attempts: {exc}") from exc
            delay = base_delay * (2 ** (attempt - 1)) + random.uniform(0, 0.5)
            logger.warning("%s transient error (%s); retry %d/%d in %.1fs",
                           what, exc.__class__.__name__, attempt, attempts - 1, delay)
            time.sleep(delay)
        except openai.AuthenticationError as exc:
            raise ServiceNotConfigured(f"{what}: invalid API key") from exc
        except openai.APIStatusError as exc:  # non-retryable 4xx
            raise ExternalServiceError(f"{what} rejected: {exc.status_code} {exc.message}") from exc
    raise AssertionError("unreachable")


class OpenAIEmbedder:
    def __init__(
        self,
        api_key: str,
        model: str = "text-embedding-3-small",
        dimensions: int = 1536,
        batch_size: int = 64,
        max_retries: int = 4,
        timeout: float = 60.0,
        base_url: str | None = None,
    ) -> None:
        if not api_key:
            raise ServiceNotConfigured("An embedding API key (OPENAI_API_KEY / GEMINI_API_KEY) is not set")
        self.model = model
        self.dimensions = dimensions
        self.batch_size = max(1, min(batch_size, 2048))
        self.max_retries = max(1, max_retries)
        # SDK-level retries disabled: we own the retry policy so it's logged and testable.
        self._client = openai.OpenAI(api_key=api_key, base_url=base_url, timeout=timeout, max_retries=0)

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = [t.replace("\n", " ") for t in texts[start : start + self.batch_size]]
            resp = with_retries(
                lambda: self._client.embeddings.create(model=self.model, input=batch, dimensions=self.dimensions),
                attempts=self.max_retries,
                what="Embedding request",
            )
            items = list(resp.data or [])
            if len(items) != len(batch):
                raise ExternalServiceError(f"Embedding API returned {len(items)} vectors for {len(batch)} inputs")
            # OpenAI returns `index`; some OpenAI-compatible providers (e.g. Gemini) leave it null
            # and return items in input order.
            if all(getattr(d, "index", None) is not None for d in items):
                items.sort(key=lambda d: d.index)
            for item in items:
                vectors.append(self._fit_dimensions(list(item.embedding)))
        return vectors

    def _fit_dimensions(self, vec: list[float]) -> list[float]:
        """Ensure the vector matches the pgvector column size.

        Matryoshka-trained models (text-embedding-3-*, gemini-embedding-001) can be safely
        truncated and re-normalised if a provider ignores the `dimensions` parameter.
        """
        if len(vec) == self.dimensions:
            return vec
        if len(vec) < self.dimensions:
            raise ExternalServiceError(
                f"Embedding dimension mismatch: got {len(vec)}, expected {self.dimensions}"
            )
        cut = vec[: self.dimensions]
        norm = sum(x * x for x in cut) ** 0.5 or 1.0
        return [x / norm for x in cut]
"""Embedding generation (OpenAI text-embedding-3-small by default).

* Batches inputs (EMBEDDING_BATCH_SIZE per request).
* Retries transient failures (429 / 5xx / timeouts / connection) with exponential backoff.
* Verifies the returned vector dimension matches the pgvector column.
"""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable
from typing import Protocol, TypeVar

import openai

from app.core.exceptions import ExternalServiceError, ServiceNotConfigured

logger = logging.getLogger(__name__)
T = TypeVar("T")

_TRANSIENT = (
    openai.RateLimitError,
    openai.APITimeoutError,
    openai.APIConnectionError,
    openai.InternalServerError,
)


class Embedder(Protocol):
    model: str
    dimensions: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


def with_retries(fn: Callable[[], T], *, attempts: int, what: str, base_delay: float = 1.0) -> T:
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except _TRANSIENT as exc:
            if attempt == attempts:
                raise ExternalServiceError(f"{what} failed after {attempts} attempts: {exc}") from exc
            delay = base_delay * (2 ** (attempt - 1)) + random.uniform(0, 0.5)
            logger.warning("%s transient error (%s); retry %d/%d in %.1fs",
                           what, exc.__class__.__name__, attempt, attempts - 1, delay)
            time.sleep(delay)
        except openai.AuthenticationError as exc:
            raise ServiceNotConfigured(f"{what}: invalid API key") from exc
        except openai.APIStatusError as exc:  # non-retryable 4xx
            raise ExternalServiceError(f"{what} rejected: {exc.status_code} {exc.message}") from exc
    raise AssertionError("unreachable")


class OpenAIEmbedder:
    def __init__(
        self,
        api_key: str,
        model: str = "text-embedding-3-small",
        dimensions: int = 1536,
        batch_size: int = 64,
        max_retries: int = 4,
        timeout: float = 60.0,
        base_url: str | None = None,
    ) -> None:
        if not api_key:
            raise ServiceNotConfigured("An embedding API key (OPENAI_API_KEY / GEMINI_API_KEY) is not set")
        self.model = model
        self.dimensions = dimensions
        self.batch_size = max(1, min(batch_size, 2048))
        self.max_retries = max(1, max_retries)
        # SDK-level retries disabled: we own the retry policy so it's logged and testable.
        self._client = openai.OpenAI(api_key=api_key, base_url=base_url, timeout=timeout, max_retries=0)

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), self.batch_size):
            batch = [t.replace("\n", " ") for t in texts[start : start + self.batch_size]]
            resp = with_retries(
                lambda: self._client.embeddings.create(model=self.model, input=batch, dimensions=self.dimensions),
                attempts=self.max_retries,
                what="Embedding request",
            )
            ordered = sorted(resp.data, key=lambda d: d.index)
            for item in ordered:
                if len(item.embedding) != self.dimensions:
                    raise ExternalServiceError(
                        f"Embedding dimension mismatch: got {len(item.embedding)}, expected {self.dimensions}"
                    )
                vectors.append(list(item.embedding))
        return vectors
