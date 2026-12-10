"""PostgreSQL / Neon connection pool management using psycopg_pool."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg_pool import ConnectionPool

from app.config import enforce_sslmode, load_settings

_pool_lock = threading.Lock()
_pool: ConnectionPool | None = None
_pool_dsn: str | None = None


def _resolve_dsn(dsn: str | None = None) -> str:
    raw = dsn if dsn is not None else load_settings().database_url
    normalized = enforce_sslmode(raw)
    if not normalized:
        raise RuntimeError("DATABASE_URL is not configured.")
    return normalized


def get_pool(dsn: str | None = None) -> ConnectionPool:
    """Return the shared ConnectionPool, initializing it lazily if needed.

    Uses ``prepare_threshold=None`` (required for Neon PgBouncer transaction pooler),
    ``connect_timeout=10``, and ``check=ConnectionPool.check_connection`` to recover
    cleanly from scale-to-zero or idle disconnects.
    """
    global _pool, _pool_dsn
    resolved = _resolve_dsn(dsn)

    with _pool_lock:
        if _pool is not None and _pool_dsn == resolved:
            return _pool

        if _pool is not None:
            _pool.close()
            _pool = None
            _pool_dsn = None

        _pool = ConnectionPool(
            conninfo=resolved,
            min_size=1,
            max_size=10,
            open=True,
            check=ConnectionPool.check_connection,
            kwargs={"prepare_threshold": None, "connect_timeout": 10},
        )
        _pool_dsn = resolved
        return _pool


def close_pool() -> None:
    """Close the shared ConnectionPool if it is open."""
    global _pool, _pool_dsn
    with _pool_lock:
        if _pool is not None:
            _pool.close()
            _pool = None
            _pool_dsn = None


@contextmanager
def get_conn(dsn: str | None = None) -> Iterator[psycopg.Connection]:
    """Yield a checked psycopg connection from the pool."""
    pool = get_pool(dsn)
    with pool.connection() as conn:
        yield conn
