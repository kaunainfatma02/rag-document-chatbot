from __future__ import annotations

from fastapi import Request

from app.core.container import Container
from app.core.rate_limit import client_ip


def get_container(request: Request) -> Container:
    return request.app.state.container


def rate_limit(bucket: str):
    """Dependency factory: enforce the per-IP limit configured for `bucket`."""

    def _dep(request: Request) -> None:
        c: Container = request.app.state.container
        limit = {
            "chat": c.settings.rate_limit_chat_per_minute,
            "upload": c.settings.rate_limit_upload_per_minute,
        }[bucket]
        c.rate_limiter.check(bucket, client_ip(request), limit)

    return _dep
