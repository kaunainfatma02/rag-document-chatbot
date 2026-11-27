"""Dependency container: builds the concrete services from Settings.

Tests construct a Container with alternative embedder/LLM/storage
implementations; production uses `Container.from_settings`.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from app.core.config import Settings
from app.core.exceptions import ServiceNotConfigured
from app.core.rate_limit import RateLimiter
from app.database.connection import Database
from app.rag.embeddings import Embedder, OpenAIEmbedder
from app.rag.llm import ChatModel, OpenAIChatModel
from app.rag.pipeline import RagPipeline
from app.rag.tokenizer import Tokenizer, get_tokenizer
from app.services.chat_service import ChatService
from app.services.document_service import DocumentService
from app.services.storage import StorageBackend, SupabaseStorage

logger = logging.getLogger(__name__)


@dataclass
class Container:
    settings: Settings
    db: Database
    storage: StorageBackend
    embedder: Embedder
    llm: ChatModel
    tokenizer: Tokenizer = field(default_factory=get_tokenizer)
    rate_limiter: RateLimiter = field(default_factory=RateLimiter)

    def __post_init__(self) -> None:
        self.documents = DocumentService(
            db=self.db, storage=self.storage, embedder=self.embedder, tokenizer=self.tokenizer, settings=self.settings
        )
        self.pipeline = RagPipeline(
            db=self.db, embedder=self.embedder, llm=self.llm, tokenizer=self.tokenizer, settings=self.settings
        )
        self.chat = ChatService(db=self.db, pipeline=self.pipeline, settings=self.settings)

    @classmethod
    def from_settings(cls, s: Settings) -> "Container":
        """Build real clients. A missing credential doesn't crash startup: that component is
        replaced by a stub that answers every call with HTTP 503 and is reported by /api/health."""

        def build(name: str, factory):
            try:
                return factory()
            except ServiceNotConfigured as exc:
                logger.error("%s not configured: %s", name, exc.message)
                return Unconfigured(name, exc.message)

        db = build("database", lambda: Database(s.database_url, s.db_pool_min_size, s.db_pool_max_size))
        storage = build("storage", lambda: SupabaseStorage(
            s.supabase_url, s.supabase_service_role_key, s.supabase_storage_bucket, timeout=s.api_timeout_seconds))
        common = dict(api_key=s.llm_api_key, max_retries=s.api_max_retries, timeout=s.api_timeout_seconds,
                      base_url=s.llm_base_url)
        embedder = build("embeddings", lambda: OpenAIEmbedder(
            model=s.embedding_model, dimensions=s.embedding_dimensions, batch_size=s.embedding_batch_size, **common))
        llm = build("llm", lambda: OpenAIChatModel(
            model=s.llm_model, temperature=s.llm_temperature, max_output_tokens=s.llm_max_output_tokens, **common))
        if isinstance(embedder, Unconfigured):
            embedder.model, embedder.dimensions = s.embedding_model, s.embedding_dimensions
        if isinstance(llm, Unconfigured):
            llm.model = s.llm_model
        return cls(settings=s, db=db, storage=storage, embedder=embedder, llm=llm)


class Unconfigured:
    """Placeholder for a component whose credentials are missing."""

    def __init__(self, name: str, reason: str) -> None:
        self.name = name
        self.reason = reason

    def __getattr__(self, item: str):
        if item.startswith("__"):
            raise AttributeError(item)

        def _fail(*_a, **_k):
            raise ServiceNotConfigured(f"{self.name} is not configured: {self.reason}")

        return _fail
