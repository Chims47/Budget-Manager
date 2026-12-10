"""Pytest fixtures for Budget-Manager backend tests."""

from __future__ import annotations

import os
from collections.abc import Iterator
from urllib.parse import urlsplit

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.auth import reset_rate_limiter
from app.db.connection import close_pool
from app.db.migrate import run_migrations
from app.main import create_app

TEST_BEARER_TOKEN = "test-personal-capture-token-9876543210"
DEFAULT_TEST_DB_URL = "postgresql://postgres:postgres@localhost:5432/budget_manager_test"


def _resolve_test_db_url() -> str:
    return (
        os.environ.get("DATABASE_URL")
        or os.environ.get("NEON_DATABASE_URL")
        or DEFAULT_TEST_DB_URL
    )


def _db_name_from_dsn(dsn: str) -> str:
    return urlsplit(dsn).path.lstrip("/").lower()


@pytest.fixture(scope="session", autouse=True)
def _configure_test_environment() -> Iterator[str]:
    dsn = _resolve_test_db_url()
    os.environ["DATABASE_URL"] = dsn
    os.environ.setdefault("CAPTURE_BEARER_TOKEN", TEST_BEARER_TOKEN)
    os.environ.setdefault("DEFAULT_CURRENCY", "USD")
    os.environ.setdefault("DEFAULT_TIMEZONE", "UTC")
    os.environ.setdefault("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")

    run_migrations(dsn)
    yield dsn
    close_pool()


@pytest.fixture(autouse=True)
def _isolate_test_state(_configure_test_environment: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", _configure_test_environment)
    monkeypatch.setenv("CAPTURE_BEARER_TOKEN", TEST_BEARER_TOKEN)
    monkeypatch.setenv("DEFAULT_CURRENCY", "USD")
    monkeypatch.setenv("DEFAULT_TIMEZONE", "UTC")
    reset_rate_limiter()

    if _db_name_from_dsn(_configure_test_environment) == "budget_manager_test":
        with psycopg.connect(_configure_test_environment) as conn:
            conn.execute("TRUNCATE TABLE expenses, monthly_budgets, category_budgets")
            conn.commit()


@pytest.fixture()
def client() -> Iterator[TestClient]:
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture()
def auth_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {TEST_BEARER_TOKEN}"}
