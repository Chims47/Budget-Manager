"""Tests for health endpoint, bearer authentication, rate limiting, CORS, and error hygiene."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


def test_health_ok_unauthenticated(client: TestClient) -> None:
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "db": "ok"}


def test_health_degraded_when_db_unavailable(monkeypatch: pytest.MonkeyPatch) -> None:
    def _broken_conn(*args: object, **kwargs: object) -> object:
        raise RuntimeError("DB unreachable")

    monkeypatch.setattr("app.routes.health.get_conn", _broken_conn)
    with TestClient(create_app()) as client:
        resp = client.get("/api/v1/health")
    assert resp.status_code == 503
    assert resp.json() == {"status": "degraded", "db": "error"}


def test_auth_rejects_missing_malformed_and_wrong_tokens(client: TestClient) -> None:
    for headers in (
        {},
        {"Authorization": "Basic dXNlcjpwYXNz"},
        {"Authorization": "Bearer "},
        {"Authorization": "Bearer wrong-token"},
    ):
        resp = client.get("/api/v1/expenses", headers=headers)
        assert resp.status_code == 401
        assert resp.headers.get("WWW-Authenticate") == "Bearer"
        body = resp.json()
        assert body["error"]["code"] == "UNAUTHORIZED"
        assert "details" in body["error"]


def test_auth_fails_closed_when_token_unset(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CAPTURE_BEARER_TOKEN", "")
    resp = client.get("/api/v1/expenses", headers={"Authorization": "Bearer anything"})
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


def test_auth_failure_rate_limit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("RATE_LIMIT_AUTH_FAIL_PER_MIN", "3")
    bad_headers = {"Authorization": "Bearer invalid-token"}

    for _ in range(3):
        resp = client.get("/api/v1/expenses", headers=bad_headers)
        assert resp.status_code == 401

    blocked = client.get("/api/v1/expenses", headers=bad_headers)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"


def test_capture_rate_limit(
    client: TestClient,
    auth_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RATE_LIMIT_CAPTURE_PER_MIN", "3")
    payload = {
        "source": "shortcut_manual",
        "amount": "5.00",
        "currency": "USD",
        "merchant": "Cafe",
    }

    for _ in range(3):
        resp = client.post("/api/v1/expenses/capture", json=payload, headers=auth_headers)
        assert resp.status_code == 201

    blocked = client.post("/api/v1/expenses/capture", json=payload, headers=auth_headers)
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"


def test_error_responses_never_leak_raw_text_or_auth(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    secret_raw = "SENSITIVE_SMS_CARD_9999_SECRET_TEXT"
    resp = client.post(
        "/api/v1/expenses/capture",
        json={
            "source": "invalid_source",
            "raw_text": secret_raw,
        },
        headers=auth_headers,
    )
    assert resp.status_code == 422
    text = resp.text
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
    assert secret_raw not in text
    assert auth_headers["Authorization"] not in text


def test_cors_allows_configured_origin_only(client: TestClient) -> None:
    allowed = client.options(
        "/api/v1/expenses",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"

    disallowed = client.options(
        "/api/v1/expenses",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "GET",
        },
    )
    assert disallowed.headers.get("access-control-allow-origin") is None
