"""Postgres connection pool (psycopg 3) with pgvector type registration."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.core.exceptions import ServiceNotConfigured

logger = logging.getLogger(__name__)


class Database:
    def __init__(self, dsn: str, min_size: int = 1, max_size: int = 10) -> None:
        if not dsn:
            raise ServiceNotConfigured("DATABASE_URL is not set")
        self._pool = ConnectionPool(
            conninfo=dsn,
            min_size=min_size,
            max_size=max_size,
            open=False,
            # prepare_threshold=None keeps us compatible with Supabase's
            # transaction-mode pooler (port 6543), which can't hold prepared statements.
            kwargs={"row_factory": dict_row, "prepare_threshold": None, "autocommit": False},
            configure=self._configure,
            check=ConnectionPool.check_connection,
        )

    @staticmethod
    def _configure(conn: psycopg.Connection) -> None:
        register_vector(conn)
        conn.commit()

    def open(self) -> None:
        self._pool.open(wait=True, timeout=30)
        logger.info("Database pool opened")

    def close(self) -> None:
        self._pool.close()

    @contextmanager
    def connection(self) -> Iterator[psycopg.Connection]:
        """Yield a connection inside a transaction (commit on success, rollback on error)."""
        with self._pool.connection() as conn:
            yield conn

    def ping(self) -> bool:
        with self.connection() as conn:
            conn.execute("select 1")
        return True
