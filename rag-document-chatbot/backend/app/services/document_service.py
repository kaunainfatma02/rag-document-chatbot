"""Document lifecycle: upload -> storage -> extract -> chunk -> embed -> pgvector."""

from __future__ import annotations

import hashlib
import logging
import re
import time
import unicodedata
import uuid
from uuid import UUID

from psycopg import errors as pg_errors

from app.core.config import Settings
from app.core.exceptions import (
    AppError,
    Conflict,
    DuplicateDocument,
    FileTooLarge,
    NotFound,
    UnsupportedFile,
)
from app.database.connection import Database
from app.database.repositories import ChunkRepository, DocumentRepository
from app.models.domain import Document, DocumentStatus, TextChunk
from app.rag.chunking import chunk_pages
from app.rag.embeddings import Embedder
from app.rag.extraction import extract_pages, validate_pdf
from app.rag.tokenizer import Tokenizer
from app.services.storage import StorageBackend

logger = logging.getLogger(__name__)

ALLOWED_CONTENT_TYPES = {"application/pdf", "application/x-pdf", "application/octet-stream", ""}


def sanitize_filename(name: str) -> str:
    """Keep a human-readable, storage-safe name (no paths, no control chars)."""
    name = unicodedata.normalize("NFKC", name or "").replace("\\", "/").split("/")[-1]
    name = re.sub(r"[^\w.\- ()]+", "_", name).strip(" ._") or "document"
    stem, _, ext = name.rpartition(".")
    if not stem:
        stem, ext = name, "pdf"
    return f"{stem[:200]}.{ext.lower()}"


class DocumentService:
    def __init__(
        self,
        *,
        db: Database,
        storage: StorageBackend,
        embedder: Embedder,
        tokenizer: Tokenizer,
        settings: Settings,
    ) -> None:
        self.db = db
        self.storage = storage
        self.embedder = embedder
        self.tokenizer = tokenizer
        self.settings = settings
        self.documents = DocumentRepository()
        self.chunks = ChunkRepository()

    # ------------------------------------------------------------------ upload
    def validate_upload(self, file_name: str, content_type: str | None, data: bytes) -> None:
        if not file_name or not file_name.lower().endswith(".pdf"):
            raise UnsupportedFile("Only .pdf files are accepted")
        if (content_type or "").split(";")[0].strip().lower() not in ALLOWED_CONTENT_TYPES:
            raise UnsupportedFile(f"Unsupported content type: {content_type}")
        if len(data) == 0:
            raise UnsupportedFile("File is empty")
        if len(data) > self.settings.max_upload_size_bytes:
            raise FileTooLarge(
                f"File exceeds the {self.settings.max_upload_size_mb} MB limit",
                details={"max_bytes": self.settings.max_upload_size_bytes},
            )
        validate_pdf(data, self.settings.max_pdf_pages)

    def upload(self, file_name: str, content_type: str | None, data: bytes) -> Document:
        self.validate_upload(file_name, content_type, data)
        file_hash = hashlib.sha256(data).hexdigest()

        with self.db.connection() as conn:
            existing = self.documents.get_by_hash(conn, file_hash)
        if existing:
            raise DuplicateDocument(
                f"'{existing.file_name}' with identical content was already uploaded",
                details={"existing_document_id": str(existing.id), "status": existing.status.value},
            )

        doc_id = uuid.uuid4()
        safe_name = sanitize_filename(file_name)
        path = f"{doc_id}/{safe_name}"
        self.storage.upload(path, data, "application/pdf")
        try:
            with self.db.connection() as conn:
                doc = self.documents.create(
                    conn, id=doc_id, file_name=safe_name, file_path=path, file_size=len(data), file_hash=file_hash
                )
        except pg_errors.UniqueViolation as exc:
            # Lost a race with a concurrent upload of the same file.
            self._safe_storage_delete(path)
            raise DuplicateDocument("A document with identical content was uploaded concurrently") from exc
        except Exception:
            self._safe_storage_delete(path)
            raise
        logger.info("Uploaded %s (%s, %d bytes)", safe_name, doc_id, len(data))
        return doc

    # -------------------------------------------------------------- processing
    def process(self, document_id: UUID) -> None:
        """Full indexing pipeline. Safe to run in a background thread; never raises."""
        started = time.perf_counter()
        with self.db.connection() as conn:
            doc = self.documents.get(conn, document_id)
            if doc is None:
                logger.warning("process(): document %s no longer exists", document_id)
                return
            if not self.documents.claim_for_processing(conn, document_id):
                logger.info("process(): document %s already processing", document_id)
                return
        try:
            data = self.storage.download(doc.file_path)
            pages, total_pages = extract_pages(data, self.settings.max_pdf_pages)
            chunks = chunk_pages(
                pages,
                document_id=doc.id,
                document_name=doc.file_name,
                tokenizer=self.tokenizer,
                chunk_size=self.settings.chunk_size_tokens,
                overlap=self.settings.chunk_overlap_tokens,
                embedding_model=self.embedder.model,
            )
            reused = self._embed_chunks(chunks)
            with self.db.connection() as conn:
                if self.documents.get(conn, document_id) is None:
                    logger.info("Document %s deleted during processing; discarding results", document_id)
                    return
                count = self.chunks.replace_for_document(conn, document_id, chunks)
                self.documents.update_status(
                    conn, document_id, DocumentStatus.INDEXED, total_pages=total_pages, total_chunks=count
                )
            logger.info(
                "Indexed %s: %d pages (%d with text), %d chunks (%d embeddings reused) in %.1fs",
                doc.file_name, total_pages, len(pages), count, reused, time.perf_counter() - started,
            )
        except Exception as exc:
            message = exc.message if isinstance(exc, AppError) else f"Unexpected error: {exc.__class__.__name__}"
            logger.exception("Processing failed for %s: %s", document_id, message)
            try:
                with self.db.connection() as conn:
                    self.documents.update_status(conn, document_id, DocumentStatus.FAILED, error_message=message[:1000])
            except Exception:
                logger.exception("Could not mark %s as failed", document_id)

    def _embed_chunks(self, chunks: list[TextChunk]) -> int:
        """Embed chunks, reusing stored vectors for identical (model, text) and de-duplicating in-batch."""
        if not chunks:
            return 0
        hashes = list({c.content_hash for c in chunks})
        with self.db.connection() as conn:
            cache = self.chunks.find_embeddings_by_hash(conn, hashes)
        reused = sum(1 for c in chunks if c.content_hash in cache)
        pending: dict[str, str] = {}
        for c in chunks:
            if c.content_hash not in cache and c.content_hash not in pending:
                pending[c.content_hash] = c.content
        if pending:
            keys = list(pending.keys())
            vectors = self.embedder.embed([pending[k] for k in keys])
            cache.update(zip(keys, vectors, strict=True))
        for c in chunks:
            c.embedding = cache[c.content_hash]
        return reused

    # ----------------------------------------------------------------- queries
    def get(self, document_id: UUID) -> Document:
        with self.db.connection() as conn:
            doc = self.documents.get(conn, document_id)
        if doc is None:
            raise NotFound("Document not found")
        return doc

    def list(self, *, search: str | None, status: DocumentStatus | None, limit: int, offset: int):
        with self.db.connection() as conn:
            return self.documents.list(conn, search=search, status=status, limit=limit, offset=offset)

    def chunk_preview(self, document_id: UUID) -> list[dict]:
        with self.db.connection() as conn:
            return self.chunks.list_for_document(conn, document_id)

    def signed_url(self, document_id: UUID) -> tuple[str, int]:
        doc = self.get(document_id)
        expires = self.settings.signed_url_expires_seconds
        return self.storage.signed_url(doc.file_path, expires), expires

    def stats(self) -> dict:
        with self.db.connection() as conn:
            stats = self.documents.stats(conn)
            recent, _ = self.documents.list(conn, limit=5)
        return {**stats, "recent_documents": recent}

    # --------------------------------------------------------- reprocess/delete
    def prepare_reprocess(self, document_id: UUID) -> Document:
        doc = self.get(document_id)
        if doc.status == DocumentStatus.PROCESSING:
            raise Conflict("Document is already being processed")
        with self.db.connection() as conn:
            self.documents.update_status(conn, document_id, DocumentStatus.UPLOADED, error_message=None)
        return self.get(document_id)

    def delete(self, document_id: UUID) -> None:
        doc = self.get(document_id)
        # Storage first: if it fails we keep the DB row, so nothing is left orphaned silently.
        self.storage.delete(doc.file_path)
        with self.db.connection() as conn:
            self.documents.delete(conn, document_id)  # chunks + embeddings cascade
        logger.info("Deleted document %s (%s)", doc.file_name, document_id)

    def recover_interrupted(self) -> int:
        with self.db.connection() as conn:
            n = self.documents.fail_stale_processing(conn)
        if n:
            logger.warning("Marked %d interrupted document(s) as failed", n)
        return n

    def _safe_storage_delete(self, path: str) -> None:
        try:
            self.storage.delete(path)
        except Exception:
            logger.exception("Cleanup of storage object %s failed", path)
