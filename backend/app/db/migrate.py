"""Idempotent SQL migration runner protected by a PostgreSQL advisory lock."""

from __future__ import annotations

import logging
from pathlib import Path

import psycopg

from app.config import enforce_sslmode, load_settings

logger = logging.getLogger(__name__)

ADVISORY_LOCK_ID = 78421091
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def _apply_migrations_on_conn(conn: psycopg.Connection) -> list[str]:
    applied_now: list[str] = []

    conn.execute("SELECT pg_advisory_lock(%s)", (ADVISORY_LOCK_ID,))
    if not conn.autocommit:
        conn.commit()
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
              version TEXT PRIMARY KEY,
              applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        if not conn.autocommit:
            conn.commit()

        rows = conn.execute("SELECT version FROM schema_migrations").fetchall()
        if not conn.autocommit:
            conn.commit()
        already_applied = {row[0] for row in rows}

        sql_files = sorted(MIGRATIONS_DIR.glob("*.sql"))
        for sql_path in sql_files:
            version = sql_path.name
            if version in already_applied:
                continue

            sql_text = sql_path.read_text(encoding="utf-8")
            with conn.transaction():
                conn.execute(sql_text)
                conn.execute(
                    "INSERT INTO schema_migrations (version) VALUES (%s) "
                    "ON CONFLICT (version) DO NOTHING",
                    (version,),
                )
            if not conn.autocommit:
                conn.commit()
            applied_now.append(version)
            logger.info("Applied migration %s", version)

        return applied_now
    finally:
        if not conn.autocommit:
            try:
                conn.rollback()
            except Exception:
                pass
        try:
            conn.execute("SELECT pg_advisory_unlock(%s)", (ADVISORY_LOCK_ID,))
            if not conn.autocommit:
                conn.commit()
        except Exception:
            logger.warning("Failed to release advisory lock %s cleanly", ADVISORY_LOCK_ID)


def run_migrations(dsn_or_conn: str | psycopg.Connection | None = None) -> list[str]:
    """Run all pending ``.sql`` migrations in sorted filename order.

    Acquires PostgreSQL advisory lock ``78421091`` on the active connection and
    always releases it in ``finally``. Returns the list of newly applied filenames.
    """
    if isinstance(dsn_or_conn, psycopg.Connection):
        return _apply_migrations_on_conn(dsn_or_conn)

    raw_dsn = dsn_or_conn if dsn_or_conn is not None else load_settings().database_url
    dsn = enforce_sslmode(raw_dsn)
    if not dsn:
        raise RuntimeError("DATABASE_URL is not configured.")

    with psycopg.connect(dsn, prepare_threshold=None, connect_timeout=10) as conn:
        return _apply_migrations_on_conn(conn)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    applied = run_migrations()
    if applied:
        print(f"Applied migrations: {', '.join(applied)}")
    else:
        print("Database schema is up to date (0 migrations applied).")


if __name__ == "__main__":
    main()
