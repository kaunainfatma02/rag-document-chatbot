"""Domain exceptions. The API layer maps these to HTTP responses."""

from __future__ import annotations

from typing import Any


class AppError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = details or {}


class ValidationFailed(AppError):
    status_code = 400
    code = "invalid_request"


class FileTooLarge(AppError):
    status_code = 413
    code = "file_too_large"


class UnsupportedFile(AppError):
    status_code = 415
    code = "unsupported_file_type"


class NotFound(AppError):
    status_code = 404
    code = "not_found"


class Conflict(AppError):
    status_code = 409
    code = "conflict"


class DuplicateDocument(Conflict):
    code = "duplicate_document"


class RateLimited(AppError):
    status_code = 429
    code = "rate_limited"


class ExternalServiceError(AppError):
    status_code = 502
    code = "upstream_error"


class ServiceNotConfigured(AppError):
    status_code = 503
    code = "service_not_configured"


class ExtractionError(AppError):
    """Raised when a PDF cannot be opened or contains no extractable text."""

    status_code = 422
    code = "extraction_failed"
