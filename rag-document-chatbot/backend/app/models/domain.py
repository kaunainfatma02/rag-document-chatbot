"""Domain models shared by the RAG pipeline, services and repositories."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any
from uuid import UUID


class DocumentStatus(StrEnum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    INDEXED = "indexed"
    FAILED = "failed"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


@dataclass(slots=True)
class Document:
    id: UUID
    file_name: str
    file_path: str
    file_size: int
    file_hash: str
    status: DocumentStatus
    total_pages: int
    total_chunks: int
    error_message: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(slots=True, frozen=True)
class PageText:
    """Cleaned text of one PDF page (1-based page number)."""

    page_number: int
    text: str


@dataclass(slots=True)
class TextChunk:
    """A chunk ready to be embedded. Never spans more than one page."""

    document_id: UUID
    document_name: str
    chunk_index: int
    page_number: int
    content: str
    token_count: int
    content_hash: str = ""
    embedding: list[float] | None = None


@dataclass(slots=True, frozen=True)
class RetrievedChunk:
    id: UUID
    document_id: UUID
    file_name: str
    chunk_index: int
    page_number: int
    content: str
    similarity: float


@dataclass(slots=True)
class Source:
    """A citation returned to the client."""

    ref: int
    document_id: str
    file_name: str
    page_number: int
    chunk_index: int
    similarity: float
    snippet: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "ref": self.ref,
            "document_id": self.document_id,
            "file_name": self.file_name,
            "page_number": self.page_number,
            "chunk_index": self.chunk_index,
            "similarity": round(self.similarity, 4),
            "snippet": self.snippet,
        }


@dataclass(slots=True)
class RagAnswer:
    content: str
    sources: list[Source] = field(default_factory=list)
    found: bool = True
    retrieved: int = 0
