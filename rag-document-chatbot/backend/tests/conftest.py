"""Shared fixtures.

Requires a Postgres with the pgvector extension. Point TEST_DATABASE_URL at it, e.g.
  docker run -d -p 5433:5432 -e POSTGRES_HOST_AUTH_METHOD=trust pgvector/pgvector:pg16
  export TEST_DATABASE_URL=postgresql://postgres@localhost:5433/postgres
The schema is rebuilt from database/migrations/*.sql at the start of the session.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import psycopg
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "sample_documents"))

from app.core.config import Settings  # noqa: E402
from app.core.container import Container  # noqa: E402
from app.database.connection import Database  # noqa: E402
from app.main import create_app  # noqa: E402
from app.rag.tokenizer import get_tokenizer  # noqa: E402
from tests.fakes import ExtractiveLLM, HashingEmbedder, InMemoryStorage  # noqa: E402

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql://postgres@localhost:5433/documind_test")
MIGRATIONS = sorted((ROOT / "database" / "migrations").glob("00[123]_*.sql"))  # 004 is Supabase-only
SAMPLES = ROOT / "sample_documents"


@pytest.fixture(scope="session", autouse=True)
def _schema():
    try:
        conn = psycopg.connect(TEST_DB, autocommit=True)
    except psycopg.OperationalError as exc:
        pytest.exit(f"Test database not reachable at {TEST_DB}: {exc}", returncode=2)
    with conn:
        conn.execute("drop schema if exists public cascade; create schema public;")
        conn.execute("drop extension if exists vector cascade; drop extension if exists pg_trgm cascade;")
        for f in MIGRATIONS:
            conn.execute(f.read_text())
    yield


@pytest.fixture(scope="session")
def sample_pdfs(tmp_path_factory) -> dict[str, bytes]:
    from generate_samples import main as generate

    out = tmp_path_factory.mktemp("samples")
    generate(out)
    return {p.name: p.read_bytes() for p in out.glob("*.pdf")}


@pytest.fixture
def settings() -> Settings:
    return Settings(
        _env_file=None,
        environment="test",
        database_url=TEST_DB,
        similarity_threshold=0.2,
        retrieval_top_k=5,
        chunk_size_tokens=900,
        chunk_overlap_tokens=120,
        max_upload_size_mb=2,
        rate_limit_chat_per_minute=1000,
        rate_limit_upload_per_minute=1000,
        log_level="WARNING",
    )


@pytest.fixture(scope="session")
def database():
    db = Database(TEST_DB, 1, 4)
    db.open()
    yield db
    db.close()


@pytest.fixture
def container(settings, database) -> Container:
    with database.connection() as conn:
        conn.execute("truncate documents, document_chunks, conversations, messages cascade")
    return Container(
        settings=settings,
        db=database,
        storage=InMemoryStorage(),
        embedder=HashingEmbedder(dimensions=settings.embedding_dimensions),
        llm=ExtractiveLLM(),
        tokenizer=get_tokenizer(),
    )


class _NoCloseDb:
    """Lets each TestClient lifespan run without closing the shared session pool."""

    def __init__(self, db):
        self._db = db

    def __getattr__(self, item):
        return getattr(self._db, item)

    def open(self):
        pass

    def close(self):
        pass


@pytest.fixture
def client(container) -> TestClient:
    container.db = _NoCloseDb(container.db)
    app = create_app(container=container)
    with TestClient(app) as tc:
        yield tc


def upload(client: TestClient, name: str, data: bytes, content_type: str = "application/pdf"):
    return client.post("/api/documents/upload", files={"file": (name, data, content_type)})


def wait_status(client: TestClient, doc_id: str, want: set[str], timeout: float = 15.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = client.get(f"/api/documents/{doc_id}/status").json()
        if body["status"] in want:
            return body
        time.sleep(0.1)
    raise AssertionError(f"document {doc_id} never reached {want}; last={body}")


@pytest.fixture
def indexed(client, sample_pdfs) -> dict[str, str]:
    """Upload and index all three sample PDFs. Returns {file_name: document_id}."""
    ids = {}
    for name, data in sample_pdfs.items():
        r = upload(client, name, data)
        assert r.status_code == 201, r.text
        ids[name] = r.json()["id"]
    for doc_id in ids.values():
        assert wait_status(client, doc_id, {"indexed", "failed"})["status"] == "indexed"
    return ids
