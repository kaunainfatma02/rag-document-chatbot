"""/api/health and /api/stats."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Response

from app import __version__
from app.api.deps import get_container
from app.core.container import Container, Unconfigured
from app.models.domain import DocumentStatus
from app.schemas.api import DocumentOut, HealthOut, StatsOut

router = APIRouter(prefix="/api", tags=["system"])
logger = logging.getLogger(__name__)


@router.get("/health", response_model=HealthOut, summary="Liveness + dependency checks")
def health(response: Response, c: Container = Depends(get_container)) -> HealthOut:
    checks: dict[str, str] = {}
    try:
        c.db.ping()
        checks["database"] = "ok"
    except Exception as exc:
        logger.warning("Health: database check failed: %s", exc)
        checks["database"] = "not_configured" if isinstance(c.db, Unconfigured) else "error"
    if isinstance(c.storage, Unconfigured):
        checks["storage"] = "not_configured"
    else:
        checks["storage"] = "ok" if c.storage.health() else "error"
    checks["embeddings"] = "not_configured" if isinstance(c.embedder, Unconfigured) else "configured"
    checks["llm"] = "not_configured" if isinstance(c.llm, Unconfigured) else "configured"
    checks["tokenizer"] = c.tokenizer.backend

    healthy = checks["database"] == "ok" and checks["storage"] == "ok" and \
        checks["embeddings"] == "configured" and checks["llm"] == "configured"
    # Always 200 so Railway's healthcheck reflects process liveness; body carries readiness.
    s = c.settings
    return HealthOut(
        status="ok" if healthy else "degraded",
        version=__version__,
        environment=s.environment,
        checks=checks,
        config={
            "llm_provider": s.llm_provider,
            "llm_model": s.llm_model,
            "embedding_model": s.embedding_model,
            "embedding_dimensions": s.embedding_dimensions,
            "chunk_size_tokens": s.chunk_size_tokens,
            "chunk_overlap_tokens": s.chunk_overlap_tokens,
            "retrieval_top_k": s.retrieval_top_k,
            "similarity_threshold": s.similarity_threshold,
            "max_context_tokens": s.max_context_tokens,
            "max_upload_size_mb": s.max_upload_size_mb,
        },
    )


@router.get("/stats", response_model=StatsOut, summary="Dashboard counters")
def stats(c: Container = Depends(get_container)) -> StatsOut:
    data = c.documents.stats()
    data["recent_documents"] = [DocumentOut.of(d) for d in data["recent_documents"]]
    return StatsOut(**data)


__all__ = ["router", "DocumentStatus"]
