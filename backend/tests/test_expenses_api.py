"""Integration tests for expenses and budgets REST API against PostgreSQL."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from fastapi.testclient import TestClient


def test_capture_structured_and_currency_formatted_amount(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    resp = client.post(
        "/api/v1/expenses/capture",
        json={
            "source": "web_manual",
            "amount": "CA$1,234.56",
            "amount_cents": 123456,
            "currency": "cad",
            "merchant": "  Air Canada  ",
            "category": "Travel",
            "occurred_at": "2026-12-10T10:15:00Z",
        },
        headers=auth_headers,
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["deduplicated"] is False
    exp = body["expense"]
    assert exp["amount_cents"] == 123456
    assert exp["amount"] == "1234.56"
    assert exp["currency"] == "CAD"
    assert exp["merchant"] == "Air Canada"
    assert exp["category"] == "travel"
    assert exp["parse_status"] == "structured"


def test_capture_rejects_mismatched_amount_and_amount_cents(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    resp = client.post(
        "/api/v1/expenses/capture",
        json={
            "source": "web_manual",
            "amount": "18.50",
            "amount_cents": 1900,
            "merchant": "Starbucks",
        },
        headers=auth_headers,
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "VALIDATION_ERROR"


def test_capture_sms_preserves_raw_text_and_handles_unparseable(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    sms_text = "Your card ending in 1234 was charged $18.50 at Starbucks. Bal: $1,200.00."
    resp = client.post(
        "/api/v1/expenses/capture",
        json={"source": "sms", "raw_text": sms_text},
        headers=auth_headers,
    )
    assert resp.status_code == 201
    exp = resp.json()["expense"]
    assert exp["amount_cents"] == 1850
    assert exp["merchant"] == "Starbucks"
    assert exp["raw_text"] == sms_text
    assert exp["parse_status"] == "parsed"

    # Unparseable SMS -> 422 UNPARSEABLE_AMOUNT without leaking raw_text
    bad_sms = "Secret bank alert with no charge amount Bal: $500.00"
    bad_resp = client.post(
        "/api/v1/expenses/capture",
        json={"source": "sms", "raw_text": bad_sms},
        headers=auth_headers,
    )
    assert bad_resp.status_code == 422
    assert bad_resp.json()["error"]["code"] == "UNPARSEABLE_AMOUNT"
    assert bad_sms not in bad_resp.text


def test_idempotency_header_precedence_and_concurrent_race(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    headers = {**auth_headers, "Idempotency-Key": "hdr-key-001"}
    payload = {
        "source": "apple_pay",
        "amount": "$9.75",
        "currency": "USD",
        "merchant": "Peet's Coffee",
        "idempotency_key": "body-key-ignored",
    }

    first = client.post("/api/v1/expenses/capture", json=payload, headers=headers)
    assert first.status_code == 201
    assert first.json()["deduplicated"] is False
    assert first.json()["expense"]["idempotency_key"] == "hdr-key-001"

    second = client.post("/api/v1/expenses/capture", json=payload, headers=headers)
    assert second.status_code == 200
    assert second.json()["deduplicated"] is True
    assert second.json()["expense"]["id"] == first.json()["expense"]["id"]

    # Concurrent idempotency race against real PostgreSQL
    race_payload = {
        "source": "shortcut_manual",
        "amount": "12.00",
        "currency": "USD",
        "merchant": "Concurrent Cafe",
        "idempotency_key": "race-key-999",
    }

    def _send() -> tuple[int, bool, str]:
        r = client.post("/api/v1/expenses/capture", json=race_payload, headers=auth_headers)
        data = r.json()
        return r.status_code, data["deduplicated"], data["expense"]["id"]

    with ThreadPoolExecutor(max_workers=5) as pool:
        results = list(pool.map(lambda _: _send(), range(5)))

    statuses = sorted(r[0] for r in results)
    assert statuses == [200, 200, 200, 200, 201]
    assert sum(1 for r in results if not r[1]) == 1
    assert len({r[2] for r in results}) == 1


def test_list_filters_ilike_escaping_and_timezone_boundaries(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    # 2026-12-01T02:00:00Z == 2026-11-30T21:00:00-05:00 in America/New_York
    entries = [
        {
            "source": "apple_pay",
            "amount": "15.00",
            "currency": "USD",
            "merchant": "Late Night 100% Burger",
            "category": "food",
            "occurred_at": "2026-12-01T02:00:00Z",
        },
        {
            "source": "sms",
            "raw_text": "Charged $25.00 at Coffee_House",
            "category": "coffee",
            "occurred_at": "2026-12-10T15:00:00Z",
        },
        {
            "source": "web_manual",
            "amount": "30.00",
            "currency": "CAD",
            "merchant": "Metro Grocery",
            "category": "groceries",
            "occurred_at": "2026-12-12T12:00:00Z",
        },
    ]
    for item in entries:
        r = client.post("/api/v1/expenses/capture", json=item, headers=auth_headers)
        assert r.status_code == 201

    # UTC 2026-12 includes all 3
    utc_dec = client.get("/api/v1/expenses?month=2026-12&tz=UTC", headers=auth_headers)
    assert utc_dec.status_code == 200
    assert utc_dec.json()["total"] == 3

    # America/New_York 2026-11 includes the 02:00Z item; 2026-12 has only 2 items
    ny_nov = client.get(
        "/api/v1/expenses?month=2026-11&tz=America/New_York", headers=auth_headers
    )
    assert ny_nov.status_code == 200
    assert ny_nov.json()["total"] == 1
    assert ny_nov.json()["items"][0]["merchant"] == "Late Night 100% Burger"

    ny_dec = client.get(
        "/api/v1/expenses?month=2026-12&tz=America/New_York", headers=auth_headers
    )
    assert ny_dec.status_code == 200
    assert ny_dec.json()["total"] == 2

    # ILIKE escaping: searching literal "%" only matches "100%" merchant, not all rows
    pct_search = client.get("/api/v1/expenses?q=%25", headers=auth_headers)
    assert pct_search.status_code == 200
    assert pct_search.json()["total"] == 1
    assert pct_search.json()["items"][0]["merchant"] == "Late Night 100% Burger"

    # ILIKE escaping: searching literal "_" only matches "Coffee_House"
    underscore_search = client.get("/api/v1/expenses?q=_", headers=auth_headers)
    assert underscore_search.status_code == 200
    assert underscore_search.json()["total"] == 1
    assert underscore_search.json()["items"][0]["merchant"] == "Coffee_House"

    # Invalid tz -> 422 VALIDATION_ERROR
    bad_tz = client.get("/api/v1/expenses?tz=Mars/Olympus_Mons", headers=auth_headers)
    assert bad_tz.status_code == 422
    assert bad_tz.json()["error"]["code"] == "VALIDATION_ERROR"


def test_budgets_and_summary_math_and_patch_delete(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    # Set USD and EUR budgets (EUR has 0 expenses in 2026-12)
    b_usd = client.put(
        "/api/v1/budgets/2026-12",
        json={"currency": "usd", "limit_amount": "100.00"},
        headers=auth_headers,
    )
    assert b_usd.status_code == 200
    assert b_usd.json() == {
        "month": "2026-12",
        "currency": "USD",
        "limit_cents": 10000,
        "limit_amount": "100.00",
    }

    b_eur = client.put(
        "/api/v1/budgets/2026-12",
        json={"currency": "EUR", "limit_cents": 0},
        headers=auth_headers,
    )
    assert b_eur.status_code == 200
    assert b_eur.json()["limit_cents"] == 0

    # Mismatched budget limit -> 422
    bad_budget = client.put(
        "/api/v1/budgets/2026-12",
        json={"currency": "USD", "limit_amount": "50.00", "limit_cents": 4000},
        headers=auth_headers,
    )
    assert bad_budget.status_code == 422

    # Capture an ambiguous SMS -> needs_review
    ambig = client.post(
        "/api/v1/expenses/capture",
        json={
            "source": "sms",
            "raw_text": "Card 1234 charged $45.50.",
            "occurred_at": "2026-12-05T12:00:00Z",
        },
        headers=auth_headers,
    )
    assert ambig.status_code == 201
    ambig_exp = ambig.json()["expense"]
    assert ambig_exp["parse_status"] == "needs_review"

    # Capture CAD expense with no budget row
    cad_exp = client.post(
        "/api/v1/expenses/capture",
        json={
            "source": "web_manual",
            "amount": "20.00",
            "currency": "CAD",
            "merchant": "Tim Hortons",
            "category": "food",
            "occurred_at": "2026-12-06T12:00:00Z",
        },
        headers=auth_headers,
    )
    assert cad_exp.status_code == 201

    summary = client.get("/api/v1/expenses/summary?month=2026-12&tz=UTC", headers=auth_headers)
    assert summary.status_code == 200
    s = summary.json()
    assert s["month"] == "2026-12"
    assert s["needs_review_count"] == 1

    by_curr = {row["currency"]: row for row in s["totals_by_currency"]}
    assert set(by_curr.keys()) == {"CAD", "EUR", "USD"}
    assert by_curr["USD"]["total_cents"] == 4550
    assert by_curr["USD"]["budget_cents"] == 10000
    assert by_curr["USD"]["remaining_cents"] == 5450
    assert by_curr["USD"]["remaining_amount"] == "54.50"
    assert by_curr["EUR"]["total_cents"] == 0
    assert by_curr["EUR"]["count"] == 0
    assert by_curr["EUR"]["budget_cents"] == 0
    assert by_curr["CAD"]["budget_cents"] is None
    assert by_curr["CAD"]["remaining_cents"] is None

    # PATCH merchant auto-promotes needs_review -> structured, keeps raw_text immutable
    exp_id = ambig_exp["id"]
    patched = client.patch(
        f"/api/v1/expenses/{exp_id}",
        json={"merchant": "Corner Bakery", "category": "food"},
        headers=auth_headers,
    )
    assert patched.status_code == 200
    p_exp = patched.json()["expense"]
    assert p_exp["merchant"] == "Corner Bakery"
    assert p_exp["parse_status"] == "structured"
    assert p_exp["raw_text"] == "Card 1234 charged $45.50."

    # Reject raw_text mutation, blank merchant, empty PATCH
    assert (
        client.patch(
            f"/api/v1/expenses/{exp_id}",
            json={"raw_text": "tampered"},
            headers=auth_headers,
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/expenses/{exp_id}",
            json={"merchant": "   "},
            headers=auth_headers,
        ).status_code
        == 422
    )
    assert (
        client.patch(
            f"/api/v1/expenses/{exp_id}",
            json={},
            headers=auth_headers,
        ).status_code
        == 422
    )

    # DELETE and 404 on repeat
    deleted = client.delete(f"/api/v1/expenses/{exp_id}", headers=auth_headers)
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "id": exp_id}

    missing = client.delete(f"/api/v1/expenses/{exp_id}", headers=auth_headers)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "NOT_FOUND"
