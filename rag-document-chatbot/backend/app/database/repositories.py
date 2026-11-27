"""SQL repositories. All SQL lives here; services never build queries."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import numpy as np
from psycopg import Connection
from psycopg.types.json import Jsonb

from app.models.domain import Document, DocumentStatus, RetrievedChunk, TextChunk

_DOC_COLUMNS = (
    "id, file_name, file_path, file_size, file_hash, status, total_pages, "
    "total_chunks, error_message, created_at, updated_at"
)


def _vec_to_list(v: Any) -> list[float]:
    """pgvector returns numpy arrays (or Vector objects depending on version)."""
    if hasattr(v, "to_list"):
        return [float(x) for x in v.to_list()]
    return [float(x) for x in np.asarray(v).tolist()]


def _to_document(row: dict[str, Any]) -> Document:
    return Document(
        id=row["id"],
        file_name=row["file_name"],
        file_path=row["file_path"],
        file_size=row["file_size"],
        file_hash=row["file_hash"].strip(),
        status=DocumentStatus(row["status"]),
        total_pages=row["total_pages"],
        total_chunks=row["total_chunks"],
        error_message=row["error_message"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


class DocumentRepository:
    def create(
        self, conn: Connection, *, id: UUID, file_name: str, file_path: str, file_size: int, file_hash: str
    ) -> Document:
        row = conn.execute(
            f"""insert into documents (id, file_name, file_path, file_size, file_hash, status)
                values (%s, %s, %s, %s, %s, 'uploaded')
                returning {_DOC_COLUMNS}""",
            (id, file_name, file_path, file_size, file_hash),
        ).fetchone()
        return _to_document(row)

    def get(self, conn: Connection, document_id: UUID) -> Document | None:
        row = conn.execute(f"select {_DOC_COLUMNS} from documents where id = %s", (document_id,)).fetchone()
        return _to_document(row) if row else None

    def get_by_hash(self, conn: Connection, file_hash: str) -> Document | None:
        row = conn.execute(
            f"select {_DOC_COLUMNS} from documents where file_hash = %s", (file_hash,)
        ).fetchone()
        return _to_document(row) if row else None

    def list(
        self,
        conn: Connection,
        *,
        search: str | None = None,
        status: DocumentStatus | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[Document], int]:
        where, params = ["true"], []
        if search:
            where.append("file_name ilike %s")
            escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            params.append(f"%{escaped}%")
        if status:
            where.append("status = %s")
            params.append(status.value)
        clause = " and ".join(where)
        total = conn.execute(f"select count(*) as n from documents where {clause}", params).fetchone()["n"]
        rows = conn.execute(
            f"select {_DOC_COLUMNS} from documents where {clause} "
            f"order by created_at desc limit %s offset %s",
            [*params, limit, offset],
        ).fetchall()
        return [_to_document(r) for r in rows], total

    def update_status(
        self,
        conn: Connection,
        document_id: UUID,
        status: DocumentStatus,
        *,
        error_message: str | None = None,
        total_pages: int | None = None,
        total_chunks: int | None = None,
    ) -> None:
        conn.execute(
            """update documents
                  set status = %s,
                      error_message = %s,
                      total_pages = coalesce(%s, total_pages),
                      total_chunks = coalesce(%s, total_chunks)
                where id = %s""",
            (status.value, error_message, total_pages, total_chunks, document_id),
        )

    def claim_for_processing(self, conn: Connection, document_id: UUID) -> bool:
        """Atomically move a document into 'processing'. False if it's already processing."""
        row = conn.execute(
            """update documents set status = 'processing', error_message = null
                where id = %s and status <> 'processing'
                returning id""",
            (document_id,),
        ).fetchone()
        return row is not None

    def fail_stale_processing(self, conn: Connection, older_than_minutes: int = 15) -> int:
        """Documents stuck in 'processing' (e.g. server restarted mid-job) become 'failed'."""
        cur = conn.execute(
            """update documents
                  set status = 'failed',
                      error_message = 'Processing was interrupted (server restart). Please reprocess.'
                where status in ('processing', 'uploaded')
                  and updated_at < now() - make_interval(mins => %s)""",
            (older_than_minutes,),
        )
        return cur.rowcount

    def delete(self, conn: Connection, document_id: UUID) -> bool:
        # document_chunks rows (and their embeddings) are removed by ON DELETE CASCADE.
        cur = conn.execute("delete from documents where id = %s", (document_id,))
        return cur.rowcount > 0

    def stats(self, conn: Connection) -> dict[str, int]:
        return dict(conn.execute("select * from get_dashboard_stats()").fetchone())


class ChunkRepository:
    def replace_for_document(self, conn: Connection, document_id: UUID, chunks: list[TextChunk]) -> int:
        conn.execute("delete from document_chunks where document_id = %s", (document_id,))
        if not chunks:
            return 0
        with conn.cursor() as cur:
            cur.executemany(
                """insert into document_chunks
                     (document_id, chunk_index, page_number, content, token_count, content_hash, embedding)
                   values (%s, %s, %s, %s, %s, %s, %s)""",
                [
                    (
                        document_id,
                        c.chunk_index,
                        c.page_number,
                        c.content,
                        c.token_count,
                        c.content_hash,
                        np.asarray(c.embedding, dtype=np.float32),
                    )
                    for c in chunks
                ],
            )
        return len(chunks)

    def find_embeddings_by_hash(self, conn: Connection, hashes: list[str]) -> dict[str, list[float]]:
        """Reuse embeddings already stored for identical (model, text) pairs."""
        if not hashes:
            return {}
        rows = conn.execute(
            """select distinct on (content_hash) content_hash, embedding
                 from document_chunks where content_hash = any(%s)""",
            (hashes,),
        ).fetchall()
        return {r["content_hash"].strip(): _vec_to_list(r["embedding"]) for r in rows}

    def count_for_document(self, conn: Connection, document_id: UUID) -> int:
        return conn.execute(
            "select count(*) as n from document_chunks where document_id = %s", (document_id,)
        ).fetchone()["n"]

    def list_for_document(self, conn: Connection, document_id: UUID) -> list[dict[str, Any]]:
        return conn.execute(
            """select id, chunk_index, page_number, token_count, content
                 from document_chunks where document_id = %s order by chunk_index""",
            (document_id,),
        ).fetchall()

    def match(
        self,
        conn: Connection,
        query_embedding: list[float],
        *,
        top_k: int,
        threshold: float,
        document_ids: list[UUID] | None,
    ) -> list[RetrievedChunk]:
        # Larger ef_search improves HNSW recall when the document filter is selective.
        conn.execute("set local hnsw.ef_search = 100")
        rows = conn.execute(
            "select * from match_document_chunks(%s, %s, %s, %s)",
            (np.asarray(query_embedding, dtype=np.float32), top_k, threshold, document_ids or None),
        ).fetchall()
        return [
            RetrievedChunk(
                id=r["id"],
                document_id=r["document_id"],
                file_name=r["file_name"],
                chunk_index=r["chunk_index"],
                page_number=r["page_number"],
                content=r["content"],
                similarity=float(r["similarity"]),
            )
            for r in rows
        ]


class ConversationRepository:
    def create(self, conn: Connection, title: str) -> dict[str, Any]:
        return conn.execute(
            "insert into conversations (title) values (%s) returning id, title, created_at, updated_at",
            (title[:200] or "New conversation",),
        ).fetchone()

    def get(self, conn: Connection, conversation_id: UUID) -> dict[str, Any] | None:
        return conn.execute(
            "select id, title, created_at, updated_at from conversations where id = %s", (conversation_id,)
        ).fetchone()

    def latest(self, conn: Connection) -> dict[str, Any] | None:
        return conn.execute(
            "select id, title, created_at, updated_at from conversations order by updated_at desc limit 1"
        ).fetchone()

    def touch(self, conn: Connection, conversation_id: UUID) -> None:
        conn.execute("update conversations set updated_at = now() where id = %s", (conversation_id,))

    def list(self, conn: Connection, limit: int = 50) -> list[dict[str, Any]]:
        return conn.execute(
            """select c.id, c.title, c.created_at, c.updated_at, count(m.id) as message_count
                 from conversations c left join messages m on m.conversation_id = c.id
                group by c.id order by c.updated_at desc limit %s""",
            (limit,),
        ).fetchall()

    def delete(self, conn: Connection, conversation_id: UUID) -> bool:
        return conn.execute("delete from conversations where id = %s", (conversation_id,)).rowcount > 0

    def delete_all(self, conn: Connection) -> int:
        return conn.execute("delete from conversations").rowcount


class MessageRepository:
    def add(
        self, conn: Connection, conversation_id: UUID, role: str, content: str, sources: list[dict] | None = None
    ) -> dict[str, Any]:
        return conn.execute(
            """insert into messages (conversation_id, role, content, sources)
               values (%s, %s, %s, %s)
               returning id, conversation_id, role, content, sources, created_at""",
            (conversation_id, role, content, Jsonb(sources or [])),
        ).fetchone()

    def list(self, conn: Connection, conversation_id: UUID, limit: int = 500) -> list[dict[str, Any]]:
        return conn.execute(
            """select id, conversation_id, role, content, sources, created_at
                 from messages where conversation_id = %s order by created_at, id limit %s""",
            (conversation_id, limit),
        ).fetchall()

    def recent(self, conn: Connection, conversation_id: UUID, limit: int) -> list[dict[str, Any]]:
        rows = conn.execute(
            """select role, content from messages where conversation_id = %s
                order by created_at desc limit %s""",
            (conversation_id, limit),
        ).fetchall()
        return list(reversed(rows))
