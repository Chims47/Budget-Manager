"""Automated payload tests for all 3 Apple iPhone Shortcuts workflows."""

from __future__ import annotations

from fastapi.testclient import TestClient


def test_workflow_a_apple_pay_wallet_automation(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    payload = {
        "source": "apple_pay",
        "amount": "$14.75",
        "currency": "USD",
        "merchant": "Blue Bottle Coffee",
        "card_name": "Apple Card",
        "occurred_at": "2026-12-10T09:30:15-05:00",
        "idempotency_key": "ap-550e8400-e29b-41d4-a716-446655440000",
        # Future iOS Shortcut metadata fields should be ignored cleanly
        "shortcut_version": "2.0",
    }
    resp = client.post("/api/v1/expenses/capture", json=payload, headers=auth_headers)
    assert resp.status_code == 201
    data = resp.json()
    assert data["deduplicated"] is False
    exp = data["expense"]
    assert exp["source"] == "apple_pay"
    assert exp["amount_cents"] == 1475
    assert exp["amount"] == "14.75"
    assert exp["currency"] == "USD"
    assert exp["merchant"] == "Blue Bottle Coffee"
    assert exp["card_name"] == "Apple Card"
    assert exp["parse_status"] == "structured"
    assert exp["occurred_at"].startswith("2026-12-10T14:30:15")


def test_workflow_b_sms_automation_with_blank_shortcut_variables(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    # Apple Shortcuts frequently sends "" for unset optional variables
    payload = {
        "source": "sms",
        "amount": "",
        "currency": "   ",
        "merchant": "",
        "card_name": "",
        "raw_text": (
            "Chase Alert: You spent $32.40 at Trader Joe's on card 4321. "
            "Available balance: $910.00."
        ),
        "notes": "  ",
        "occurred_at": "2026-12-10T18:05:00Z",
        "idempotency_key": "",
    }
    resp = client.post("/api/v1/expenses/capture", json=payload, headers=auth_headers)
    assert resp.status_code == 201
    exp = resp.json()["expense"]
    assert exp["source"] == "sms"
    assert exp["amount_cents"] == 3240
    assert exp["currency"] == "USD"
    assert exp["merchant"] == "Trader Joe's"
    assert exp["card_name"] is None
    assert exp["notes"] is None
    assert exp["idempotency_key"] is None
    assert exp["parse_status"] == "parsed"

    # A second SMS with blank idempotency_key must NOT collide on UNIQUE(idempotency_key)
    second_resp = client.post("/api/v1/expenses/capture", json=payload, headers=auth_headers)
    assert second_resp.status_code == 201
    assert second_resp.json()["deduplicated"] is False
    assert second_resp.json()["expense"]["id"] != exp["id"]


def test_workflow_c_manual_quick_entry_shortcut_and_retry(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    payload = {
        "source": "shortcut_manual",
        "amount": "23.5",
        "currency": "USD",
        "merchant": "Ramen Nagi",
        "category": "Food",
        "idempotency_key": "manual-7c9e6679-7425-40de-944b-e07fc1f90ae7",
    }
    first = client.post("/api/v1/expenses/capture", json=payload, headers=auth_headers)
    assert first.status_code == 201
    assert first.json()["deduplicated"] is False
    assert first.json()["expense"]["amount_cents"] == 2350
    assert first.json()["expense"]["amount"] == "23.50"
    assert first.json()["expense"]["category"] == "food"

    # Network retry from Shortcuts with same idempotency_key deduplicates cleanly
    retry = client.post("/api/v1/expenses/capture", json=payload, headers=auth_headers)
    assert retry.status_code == 200
    assert retry.json()["deduplicated"] is True
    assert retry.json()["expense"]["id"] == first.json()["expense"]["id"]


def test_workflow_d_tng_ewallet_screenshot_ocr_and_retry(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    ocr_text = (
        "Payment Successful\n"
        "-RM 15.80\n"
        "Merchant\n"
        "ZUS COFFEE - SUBANG JAYA\n"
        "Payment Method\n"
        "Touch 'n Go eWallet\n"
        "eWallet Balance: RM 245.60"
    )
    payload = {
        "source": "tng_ewallet",
        "raw_text": ocr_text,
        "occurred_at": "2026-12-10T14:22:10+08:00",
        "idempotency_key": "tng-9f8e7d6c-5b4a-4321-8765-abcdef123456",
    }
    first = client.post("/api/v1/expenses/capture", json=payload, headers=auth_headers)
    assert first.status_code == 201
    exp = first.json()["expense"]
    assert exp["source"] == "tng_ewallet"
    assert exp["amount_cents"] == 1580
    assert exp["amount"] == "15.80"
    assert exp["currency"] == "MYR"
    assert exp["merchant"] == "ZUS COFFEE - SUBANG JAYA"
    assert exp["raw_text"] == ocr_text
    assert exp["parse_status"] == "parsed"

    # Idempotent retry deduplicates cleanly
    retry = client.post("/api/v1/expenses/capture", json=payload, headers=auth_headers)
    assert retry.status_code == 200
    assert retry.json()["deduplicated"] is True
    assert retry.json()["expense"]["id"] == exp["id"]
