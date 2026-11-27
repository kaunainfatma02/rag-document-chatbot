"""/api/documents endpoints."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, UploadFile, status

from app.api.deps import get_container, rate_limit
from app.core.container import Container
from app.core.exceptions import FileTooLarge
from app.models.domain import DocumentStatus
from app.schemas.api import (
    ChunkPreview,
    DocumentDetail,
    DocumentList,
    DocumentOut,
    DocumentStatusOut,
    ErrorResponse,
    FileUrlOut,
    MessageOut,
)

router = APIRouter(prefix="/api/documents", tags=["documents"])

_errors = {
    400: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    413: {"model": ErrorResponse},
    415: {"model": ErrorResponse},
    429: {"model": ErrorResponse},
}


@router.post(
    "/upload",
    response_model=DocumentOut,
    status_code=status.HTTP_201_CREATED,
    responses=_errors,
    dependencies=[Depends(rate_limit("upload"))],
    summary="Upload a PDF and start indexing it in the background",
)
def upload_document(
    background: BackgroundTasks,
    file: UploadFile = File(..., description="PDF file"),
    c: Container = Depends(get_container),
) -> DocumentOut:
    limit = c.settings.max_upload_size_bytes
    data = file.file.read(limit + 1)  # read at most limit+1 bytes: never buffer an oversized upload
    if len(data) > limit:
        raise FileTooLarge(f"File exceeds the {c.settings.max_upload_size_mb} MB limit",
                           details={"max_bytes": limit})
    doc = c.documents.upload(file.filename or "", file.content_type, data)
    background.add_task(c.documents.process, doc.id)
    return DocumentOut.of(doc)


@router.get("", response_model=DocumentList, summary="List documents (search by name, filter by status)")
def list_documents(
    search: str | None = Query(None, max_length=200),
    status_filter: DocumentStatus | None = Query(None, alias="status"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    c: Container = Depends(get_container),
) -> DocumentList:
    items, total = c.documents.list(search=search, status=status_filter, limit=limit, offset=offset)
    return DocumentList(items=[DocumentOut.of(d) for d in items], total=total, limit=limit, offset=offset)


@router.get("/{document_id}", response_model=DocumentDetail, responses=_errors,
            summary="Document details, including its indexed chunks")
def get_document(
    document_id: UUID,
    include_chunks: bool = Query(True),
    c: Container = Depends(get_container),
) -> DocumentDetail:
    doc = c.documents.get(document_id)
    chunks = [ChunkPreview(**row) for row in c.documents.chunk_preview(document_id)] if include_chunks else []
    return DocumentDetail(**DocumentOut.of(doc).model_dump(), chunks=chunks)


@router.get("/{document_id}/status", response_model=DocumentStatusOut, responses=_errors,
            summary="Lightweight processing-status poll")
def document_status(document_id: UUID, c: Container = Depends(get_container)) -> DocumentStatusOut:
    d = c.documents.get(document_id)
    return DocumentStatusOut(id=d.id, status=d.status, total_pages=d.total_pages, total_chunks=d.total_chunks,
                             error_message=d.error_message, updated_at=d.updated_at)


@router.get("/{document_id}/file-url", response_model=FileUrlOut, responses=_errors,
            summary="Short-lived signed URL to open the original PDF")
def document_file_url(document_id: UUID, c: Container = Depends(get_container)) -> FileUrlOut:
    url, expires = c.documents.signed_url(document_id)
    return FileUrlOut(url=url, expires_in=expires)


@router.post("/{document_id}/reprocess", response_model=DocumentOut, status_code=status.HTTP_202_ACCEPTED,
             responses=_errors, summary="Re-run extraction, chunking and embedding")
def reprocess_document(
    document_id: UUID, background: BackgroundTasks, c: Container = Depends(get_container)
) -> DocumentOut:
    doc = c.documents.prepare_reprocess(document_id)
    background.add_task(c.documents.process, document_id)
    return DocumentOut.of(doc)


@router.delete("/{document_id}", response_model=MessageOut, responses=_errors,
               summary="Delete a document, its chunks/embeddings, and its stored PDF")
def delete_document(document_id: UUID, c: Container = Depends(get_container)) -> MessageOut:
    c.documents.delete(document_id)
    return MessageOut(detail="Document deleted")
