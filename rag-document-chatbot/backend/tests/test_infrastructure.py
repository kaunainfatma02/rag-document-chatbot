"""Supabase Storage client wire format, rate limiting, CORS, missing-credential behaviour."""

from __future__ import annotations

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.container import Container, Unconfigured
from app.core.exceptions import NotFound, ServiceNotConfigured
from app.main import create_app
from app.services.storage import SupabaseStorage


def _storage_with(handler) -> SupabaseStorage:
    s = SupabaseStorage("https://proj.supabase.co", "eyJhbGciOiJIUzI1NiJ9.service", "documents")
    s._client = httpx.Client(transport=httpx.MockTransport(handler), headers=s._client.headers)
    return s


def test_supabase_storage_requests():
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        if req.url.path.startswith("/storage/v1/object/sign/"):
            return httpx.Response(200, json={"signedURL": "/object/sign/documents/abc/My%20File.pdf?token=xyz"})
        if req.method == "GET":
            return httpx.Response(200, content=b"%PDF-1.7 bytes")
        return httpx.Response(200, json={"Key": "documents/abc/My File.pdf"})

    st = _storage_with(handler)
    st.upload("abc/My File.pdf", b"%PDF-1.7")
    assert st.download("abc/My File.pdf") == b"%PDF-1.7 bytes"
    url = st.signed_url("abc/My File.pdf", 600)
    st.delete("abc/My File.pdf")

    up, down, sign, delete = seen
    assert up.method == "POST" and up.url.path == "/storage/v1/object/documents/abc/My File.pdf"
    assert up.headers["authorization"].startswith("Bearer eyJ") and up.headers["apikey"]
    assert up.headers["content-type"] == "application/pdf" and up.headers["x-upsert"] == "false"
    assert json.loads(sign.content) == {"expiresIn": 600}
    assert url == "https://proj.supabase.co/storage/v1/object/sign/documents/abc/My%20File.pdf?token=xyz"
    assert delete.method == "DELETE" and json.loads(delete.content) == {"prefixes": ["abc/My File.pdf"]}


def test_supabase_storage_errors():
    st = _storage_with(lambda req: httpx.Response(404, json={"error": "not_found"}))
    with pytest.raises(NotFound):
        st.download("missing.pdf")
    st.delete("missing.pdf")  # idempotent: no error


def test_rate_limit_returns_429(client, container):
    container.settings.rate_limit_chat_per_minute = 2
    container.rate_limiter.reset()
    for _ in range(2):
        assert client.post("/api/chat", json={"question": "anything"}).status_code == 200
    r = client.post("/api/chat", json={"question": "anything"})
    assert r.status_code == 429 and "Retry-After" in r.headers


def test_cors_allows_only_configured_origin(client):
    ok = client.options("/api/health", headers={"Origin": "http://localhost:3000",
                                                "Access-Control-Request-Method": "GET"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:3000"
    bad = client.options("/api/health", headers={"Origin": "https://evil.example",
                                                 "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in bad.headers


def test_missing_credentials_degrade_gracefully():
    """No env configured: app still boots, health says what's missing, endpoints return 503."""
    s = Settings(_env_file=None, database_url="", supabase_url="", openai_api_key="", log_level="WARNING")
    c = Container.from_settings(s)
    assert all(isinstance(x, Unconfigured) for x in (c.db, c.storage, c.embedder, c.llm))
    with TestClient(create_app(container=c)) as tc:
        h = tc.get("/api/health").json()
        assert h["status"] == "degraded"
        assert h["checks"]["database"] == "not_configured" and h["checks"]["llm"] == "not_configured"
        r = tc.get("/api/documents")
        assert r.status_code == 503 and r.json()["error"] == "service_not_configured"
    with pytest.raises(ServiceNotConfigured):
        c.embedder.embed(["x"])
