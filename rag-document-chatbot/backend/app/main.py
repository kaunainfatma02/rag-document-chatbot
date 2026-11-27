"""DocuMind AI - FastAPI application entrypoint."""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.api import chat, documents, system
from app.core.config import Settings, get_settings
from app.core.container import Container
from app.core.exceptions import AppError
from app.core.logging import configure_logging

logger = logging.getLogger("documind")


def create_app(container: Container | None = None, settings: Settings | None = None) -> FastAPI:
    settings = settings or (container.settings if container else get_settings())
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        c = container or Container.from_settings(settings)
        app.state.container = c
        try:
            c.db.open()
            c.documents.recover_interrupted()
        except Exception as exc:
            logger.error("Database unavailable at startup: %s", exc)
        logger.info("%s v%s started (%s)", settings.app_name, __version__, settings.environment)
        yield
        try:
            c.db.close()
        except Exception:
            pass

    app = FastAPI(
        title="DocuMind AI API",
        description=(
            "Retrieval-Augmented Generation over your PDF documents. Upload PDFs, which are extracted, "
            "chunked per page, embedded and stored in Supabase pgvector; then ask questions and get answers "
            "grounded in the retrieved chunks, with document and page citations."
        ),
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_origin_regex=settings.cors_origin_regex,
        allow_credentials=False,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )

    @app.middleware("http")
    async def request_logging(request: Request, call_next):
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex[:12]
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        if request.url.path != "/api/health":
            logger.info("%s %s -> %d (%.0f ms) [%s]", request.method, request.url.path,
                        response.status_code, (time.perf_counter() - start) * 1000, request_id)
        return response

    @app.exception_handler(AppError)
    async def app_error_handler(_: Request, exc: AppError):
        headers = {}
        if "retry_after_seconds" in exc.details:
            headers["Retry-After"] = str(exc.details["retry_after_seconds"])
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": exc.code, "message": exc.message, "details": exc.details},
            headers=headers,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_handler(_: Request, exc: RequestValidationError):
        errors = [
            {"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={"error": "validation_error", "message": "Request validation failed", "details": {"errors": errors}},
        )

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception):
        logger.exception("Unhandled error: %s", exc)
        return JSONResponse(status_code=500, content={"error": "internal_error",
                                                      "message": "Internal server error", "details": {}})

    app.include_router(system.router)
    app.include_router(documents.router)
    app.include_router(chat.router)

    @app.get("/", include_in_schema=False)
    def root():
        return {"name": "DocuMind AI API", "version": __version__, "docs": "/docs", "health": "/api/health"}

    return app


app = create_app()
