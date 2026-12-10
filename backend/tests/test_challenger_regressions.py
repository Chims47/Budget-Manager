"""Adversarial challenger regression tests for boundary, parser, auth, and DB edge cases."""

from __future__ import annotations

import concurrent.futures
import time

import pytest
from fastapi.testclient import TestClient

from app.auth import reset_rate_limiter
from app.services.parser import parse_amount_to_cents, parse_expense_inputs

# ---------------------------------------------------------------------------
# Reproducible Bug #1: 30-digit numbers trigger decimal.InvalidOperation -> 500
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "huge_value",
    [
        "123456789012345678901234567890.12",
        "123456789012345678901234567890",
        123456789012345678901234567890,
    ],
)
def test_parser_30_digit_amount_raises_value_error_not_invalid_operation(
    huge_value: str | int,
) -> None:
    with pytest.raises(ValueError):
        parse_amount_to_cents(huge_value)


def test_api_30_digit_amount_returns_422_not_500(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    r_str = client.post(
        "/api/v1/expenses/capture",
        json={"amount": "123456789012345678901234567890.12", "merchant": "Test"},
        headers=auth_headers,
    )
    assert r_str.status_code == 422
    assert r_str.json()["error"]["code"] == "VALIDATION_ERROR"

    r_int = client.post(
        "/api/v1/expenses/capture",
        json={"amount": 123456789012345678901234567890, "merchant": "Test"},
        headers=auth_headers,
    )
    assert r_int.status_code == 422
    assert r_int.json()["error"]["code"] == "VALIDATION_ERROR"

    r_sms = client.post(
        "/api/v1/expenses/capture",
        json={
            "source": "sms",
            "raw_text": "Spent $123456789012345678901234567890.12 at Store",
        },
        headers=auth_headers,
    )
    assert r_sms.status_code == 422
    assert r_sms.json()["error"]["code"] == "UNPARSEABLE_AMOUNT"

    r_budget = client.put(
        "/api/v1/budgets/2026-12",
        json={"currency": "USD", "limit_amount": "123456789012345678901234567890.12"},
        headers=auth_headers,
    )
    assert r_budget.status_code == 422
    assert r_budget.json()["error"]["code"] == "VALIDATION_ERROR"


def test_patch_30_digit_amount_returns_422_not_500(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    created = client.post(
        "/api/v1/expenses/capture",
        json={"amount": "12.50", "merchant": "Cafe"},
        headers=auth_headers,
    )
    assert created.status_code == 201
    expense_id = created.json()["expense"]["id"]

    patched = client.patch(
        f"/api/v1/expenses/{expense_id}",
        json={"amount": "123456789012345678901234567890.12"},
        headers=auth_headers,
    )
    assert patched.status_code == 422
    assert patched.json()["error"]["code"] == "VALIDATION_ERROR"


# ---------------------------------------------------------------------------
# Reproducible Bug #2: Boundary months 0000-01 and 9999-12 return 500
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_month", ["0000-01", "9999-12"])
def test_extreme_month_bounds_do_not_500(
    client: TestClient, auth_headers: dict[str, str], bad_month: str
) -> None:
    r_list = client.get(f"/api/v1/expenses?month={bad_month}", headers=auth_headers)
    assert r_list.status_code in (200, 422), r_list.text

    r_summary = client.get(
        f"/api/v1/expenses/summary?month={bad_month}", headers=auth_headers
    )
    assert r_summary.status_code in (200, 422), r_summary.text


# ---------------------------------------------------------------------------
# Reproducible Bug #3: "@ Merchant" and non-ASCII Unicode merchants in SMS
# ---------------------------------------------------------------------------


def test_sms_at_symbol_extracts_merchant() -> None:
    parsed = parse_expense_inputs(raw_text="Spent $18.50 @ Blue Bottle")
    assert parsed.amount_cents == 1850
    assert parsed.merchant == "Blue Bottle"
    assert parsed.parse_status == "parsed"


@pytest.mark.parametrize(
    ("raw_text", "expected_merchant", "expected_currency", "expected_cents"),
    [
        ("Charged €24.90 at Café René", "Café René", "EUR", 2490),
        ("Spent ¥1200 JPY at 東京カフェ", "東京カフェ", "JPY", 120000),
        ("Spent $12.50 at ☕ Bean & Leaf", "☕ Bean & Leaf", "USD", 1250),
    ],
)
def test_sms_unicode_and_emoji_merchants_after_at(
    raw_text: str,
    expected_merchant: str,
    expected_currency: str,
    expected_cents: int,
) -> None:
    parsed = parse_expense_inputs(raw_text=raw_text)
    assert parsed.amount_cents == expected_cents
    assert parsed.currency == expected_currency
    assert parsed.merchant == expected_merchant
    assert parsed.parse_status == "parsed"


# ---------------------------------------------------------------------------
# Verified Boundary, Concurrency, Auth & Error-Contract Probes
# ---------------------------------------------------------------------------


def test_non_finite_json_and_oversized_raw_text_never_leak(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    for raw_body in (
        b'{"amount": 1e309, "merchant": "Test"}',
        b'{"amount": NaN, "merchant": "Test"}',
        b'{"amount": Infinity, "merchant": "Test"}',
        b'{"amount": -Infinity, "merchant": "Test"}',
    ):
        resp = client.post(
            "/api/v1/expenses/capture",
            content=raw_body,
            headers={**auth_headers, "Content-Type": "application/json"},
        )
        assert resp.status_code == 422
        assert resp.json()["error"]["code"] == "VALIDATION_ERROR"

    secret_proof = "SENSITIVE_SMS_PROOF_998877 " * 100
    over_resp = client.post(
        "/api/v1/expenses/capture",
        json={"source": "sms", "raw_text": secret_proof},
        headers=auth_headers,
    )
    assert over_resp.status_code == 422
    assert "SENSITIVE_SMS_PROOF_998877" not in over_resp.text
    assert auth_headers["Authorization"].split(" ", 1)[1] not in over_resp.text


def test_parser_redos_resistance_within_budget() -> None:
    adversarial_texts = [
        "at " + ("a " * 990) + "?",
        "paid " * 399,
        "1,234" * 400,
        "available " * 200 + "$10.00",
    ]
    for text in adversarial_texts:
        t0 = time.perf_counter()
        try:
            parse_expense_inputs(raw_text=text[:2000])
        except Exception:
            pass
        assert (time.perf_counter() - t0) < 0.25


def test_spoofed_xff_does_not_bypass_auth_rate_limit(client: TestClient) -> None:
    reset_rate_limiter()
    statuses = []
    for idx in range(21):
        resp = client.get(
            "/api/v1/expenses",
            headers={
                "Authorization": "Bearer wrong-token",
                "X-Forwarded-For": f"198.51.100.{idx}",
            },
        )
        statuses.append(resp.status_code)
    assert statuses[:20] == [401] * 20
    assert statuses[20] == 429


def test_concurrent_10_thread_idempotency(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    def post_once(_: int):
        return client.post(
            "/api/v1/expenses/capture",
            json={
                "source": "apple_pay",
                "amount": "19.95",
                "currency": "USD",
                "merchant": "Concurrent Cafe",
                "idempotency_key": "challenger-race-10",
            },
            headers=auth_headers,
        )

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
        responses = list(pool.map(post_once, range(10)))

    codes = sorted(r.status_code for r in responses)
    assert codes == [200] * 9 + [201]
    ids = {r.json()["expense"]["id"] for r in responses}
    assert len(ids) == 1
