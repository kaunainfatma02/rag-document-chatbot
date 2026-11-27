"""Pydantic request/response models (these drive the OpenAPI / Swagger docs)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.domain import Document, DocumentStatus


class ErrorResponse(BaseModel):
    error: str = Field(examples=["duplicate_document"])
    message: str
    details: dict = Field(default_factory=dict)


# ----------------------------------------------------------------- documents
class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    file_name: str
    file_size: int
    file_hash: str
    status: DocumentStatus
    total_pages: int
    total_chunks: int
    error_message: str | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, doc: Document) -> "DocumentOut":
        return cls.model_validate(doc)


class DocumentList(BaseModel):
    items: list[DocumentOut]
    total: int
    limit: int
    offset: int


class DocumentStatusOut(BaseModel):
    id: UUID
    status: DocumentStatus
    total_pages: int
    total_chunks: int
    error_message: str | None
    updated_at: datetime


class ChunkPreview(BaseModel):
    id: UUID
    chunk_index: int
    page_number: int
    token_count: int
    content: str


class DocumentDetail(DocumentOut):
    chunks: list[ChunkPreview] = Field(default_factory=list)


class FileUrlOut(BaseModel):
    url: str
    expires_in: int


class MessageOut(BaseModel):
    detail: str


# ---------------------------------------------------------------------- chat
class SourceOut(BaseModel):
    ref: int = Field(description="Matches the [S<ref>] marker in the answer text")
    document_id: UUID
    file_name: str
    page_number: int
    chunk_index: int
    similarity: float
    snippet: str


class ChatMessageOut(BaseModel):
    id: UUID
    conversation_id: UUID
    role: Literal["user", "assistant"]
    content: str
    sources: list[SourceOut] = Field(default_factory=list)
    created_at: datetime


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000, examples=["What are the eligibility criteria?"])
    conversation_id: UUID | None = None
    document_ids: list[UUID] | None = Field(
        default=None, max_length=50, description="Restrict retrieval to these documents"
    )
    top_k: int | None = Field(default=None, ge=1, le=20)

    @field_validator("question")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("question must not be blank")
        return v


class ChatResponse(BaseModel):
    conversation_id: UUID
    user_message: ChatMessageOut
    message: ChatMessageOut
    found: bool = Field(description="False when the documents did not contain an answer")
    retrieved_chunks: int


class ConversationOut(BaseModel):
    id: UUID
    title: str
    created_at: datetime
    updated_at: datetime
    message_count: int = 0


class HistoryOut(BaseModel):
    conversation: ConversationOut | None
    messages: list[ChatMessageOut]


class ClearHistoryOut(BaseModel):
    deleted_conversations: int


# ---------------------------------------------------------------- stats/health
class StatsOut(BaseModel):
    total_documents: int
    indexed_documents: int
    processing_documents: int
    failed_documents: int
    total_chunks: int
    total_questions: int
    total_conversations: int
    storage_bytes: int
    recent_documents: list[DocumentOut]


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    version: str
    environment: str
    checks: dict[str, str]
    config: dict[str, str | int | float]
