"""Application settings, loaded from environment variables (or a local .env file)."""

from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

FALLBACK_ANSWER = (
    "I couldn't find sufficient information in the uploaded documents to answer this question."
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- App -----------------------------------------------------------
    app_name: str = "DocuMind AI"
    environment: Literal["development", "production", "test"] = "development"
    log_level: str = "INFO"

    # --- CORS ----------------------------------------------------------
    # Comma-separated list of allowed origins, e.g.
    # "https://documind.vercel.app,http://localhost:3000"
    cors_origins: str = "http://localhost:3000"
    # Optional regex, e.g. r"https://documind-.*\.vercel\.app" for preview deploys
    cors_origin_regex: str | None = None

    # --- Database (Supabase Postgres) ----------------------------------
    database_url: str = Field(default="", description="Postgres connection string (Supabase pooler)")
    db_pool_min_size: int = 1
    db_pool_max_size: int = 10

    # --- Supabase Storage ----------------------------------------------
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "documents"
    signed_url_expires_seconds: int = 3600

    # --- LLM / embeddings ----------------------------------------------
    llm_provider: Literal["openai", "gemini"] = "openai"
    openai_api_key: str = ""
    gemini_api_key: str = ""
    llm_model: str = "gpt-4o-mini"
    llm_temperature: float = 0.1
    llm_max_output_tokens: int = 800
    embedding_model: str = "text-embedding-3-small"
    embedding_dimensions: int = 1536
    embedding_batch_size: int = 64
    api_max_retries: int = 4
    api_timeout_seconds: float = 60.0

    # --- Upload / processing -------------------------------------------
    max_upload_size_mb: int = 20
    max_pdf_pages: int = 500

    # --- Chunking --------------------------------------------------------
    chunk_size_tokens: int = 900
    chunk_overlap_tokens: int = 120

    # --- Retrieval -------------------------------------------------------
    retrieval_top_k: int = 5
    similarity_threshold: float = 0.25
    max_context_tokens: int = 6000
    chat_history_turns: int = 3

    # --- Rate limiting (requests per minute per client IP) --------------
    rate_limit_chat_per_minute: int = 20
    rate_limit_upload_per_minute: int = 30

    @field_validator("similarity_threshold")
    @classmethod
    def _threshold_range(cls, v: float) -> float:
        if not 0.0 <= v <= 1.0:
            raise ValueError("SIMILARITY_THRESHOLD must be between 0 and 1")
        return v

    @model_validator(mode="after")
    def _chunking_sane(self) -> "Settings":
        if self.chunk_overlap_tokens >= self.chunk_size_tokens:
            raise ValueError("CHUNK_OVERLAP_TOKENS must be smaller than CHUNK_SIZE_TOKENS")
        if self.retrieval_top_k < 1:
            raise ValueError("RETRIEVAL_TOP_K must be >= 1")
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip().rstrip("/") for o in self.cors_origins.split(",") if o.strip()]

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def llm_api_key(self) -> str:
        return self.gemini_api_key if self.llm_provider == "gemini" else self.openai_api_key

    @property
    def llm_base_url(self) -> str | None:
        # Gemini exposes an OpenAI-compatible endpoint, so one client covers both providers.
        if self.llm_provider == "gemini":
            return "https://generativelanguage.googleapis.com/v1beta/openai/"
        return None


@lru_cache
def get_settings() -> Settings:
    return Settings()
