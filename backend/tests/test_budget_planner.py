"""Integration tests for the Budget Planner API and RM (MYR) defaults."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


def test_budget_plan_defaults_to_myr_and_tracks_income_savings_and_categories(
    client: TestClient,
    auth_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DEFAULT_CURRENCY", raising=False)

    # Empty plan defaults to MYR
    empty = client.get("/api/v1/budgets/2026-12/plan", headers=auth_headers)
    assert empty.status_code == 200
    empty_data = empty.json()
    assert empty_data["month"] == "2026-12"
    assert empty_data["currency"] == "MYR"
    assert empty_data["overall_limit_cents"] is None
    assert empty_data["allocated_total_cents"] == 0
    assert empty_data["categories"] == []

    # Upsert plan using "RM" alias -> normalized to MYR
    plan_resp = client.put(
        "/api/v1/budgets/2026-12/plan",
        json={
            "currency": "RM",
            "monthly_income_amount": "5000.00",
            "savings_target_amount": "1000.00",
            "overall_limit_amount": "3500.00",
        },
        headers=auth_headers,
    )
    assert plan_resp.status_code == 200
    plan = plan_resp.json()
    assert plan["currency"] == "MYR"
    assert plan["monthly_income_cents"] == 500000
    assert plan["savings_target_cents"] == 100000
    assert plan["overall_limit_cents"] == 350000
    assert plan["unallocated_cents"] == 350000

    # Add category envelopes (food = RM 600, transport = RM 200, utilities = RM 100)
    for cat, amt in [("Food", "600.00"), ("transport", "200.00"), ("utilities", "100.00")]:
        r = client.put(
            f"/api/v1/budgets/2026-12/categories/{cat}",
            json={"currency": "RM", "limit_amount": amt},
            headers=auth_headers,
        )
        assert r.status_code == 200
        assert r.json()["currency"] == "MYR"
        assert r.json()["category"] == cat.lower()

    # Capture expenses across budgeted + unbudgeted categories
    expenses_to_add = [
        {"amount": "150.00", "merchant": "Zus Coffee", "category": "food"},  # 25% -> ok
        {"amount": "160.00", "merchant": "Grab Ride", "category": "transport"},  # 80% -> warning
        {"amount": "125.00", "merchant": "TNB Electric", "category": "utilities"},  # 125% -> over
        {"amount": "80.00", "merchant": "Uniqlo", "category": "shopping"},  # unbudgeted
    ]
    for idx, exp in enumerate(expenses_to_add):
        res = client.post(
            "/api/v1/expenses/capture",
            json={
                "source": "web_manual",
                "amount": exp["amount"],
                "merchant": exp["merchant"],
                "category": exp["category"],
                "occurred_at": f"2026-12-0{idx + 1}T08:00:00Z",
                "idempotency_key": f"plan-exp-{idx}",
            },
            headers=auth_headers,
        )
        assert res.status_code == 201
        assert res.json()["expense"]["currency"] == "MYR"

    # Fetch live plan snapshot
    snap = client.get("/api/v1/budgets/2026-12/plan?tz=Asia/Kuala_Lumpur", headers=auth_headers)
    assert snap.status_code == 200
    data = snap.json()
    assert data["currency"] == "MYR"
    assert data["allocated_total_cents"] == 90000
    assert data["unallocated_cents"] == 260000
    assert data["total_spent_cents"] == 51500
    assert data["remaining_cents"] == 298500

    by_cat = {row["category"]: row for row in data["categories"]}
    assert by_cat["food"]["status"] == "ok"
    assert by_cat["food"]["utilization_pct"] == 25.0
    assert by_cat["food"]["remaining_cents"] == 45000

    assert by_cat["transport"]["status"] == "warning"
    assert by_cat["transport"]["utilization_pct"] == 80.0
    assert by_cat["transport"]["remaining_cents"] == 4000

    assert by_cat["utilities"]["status"] == "over"
    assert by_cat["utilities"]["utilization_pct"] == 125.0
    assert by_cat["utilities"]["remaining_cents"] == -2500

    assert by_cat["shopping"]["status"] == "unbudgeted"
    assert by_cat["shopping"]["limit_cents"] is None
    assert by_cat["shopping"]["spent_cents"] == 8000

    # Delete category cap
    del_resp = client.delete(
        "/api/v1/budgets/2026-12/categories/transport?currency=MYR",
        headers=auth_headers,
    )
    assert del_resp.status_code == 200
    assert del_resp.json()["deleted"] is True

    # Deleting again -> 404
    del_missing = client.delete(
        "/api/v1/budgets/2026-12/categories/transport?currency=MYR",
        headers=auth_headers,
    )
    assert del_missing.status_code == 404


def test_copy_budget_plan_from_previous_month(
    client: TestClient,
    auth_headers: dict[str, str],
) -> None:
    # Seed 2026-11 plan in MYR
    client.put(
        "/api/v1/budgets/2026-11/plan",
        json={
            "currency": "MYR",
            "monthly_income_amount": "4800.00",
            "savings_target_amount": "800.00",
            "overall_limit_amount": "3200.00",
        },
        headers=auth_headers,
    )
    client.put(
        "/api/v1/budgets/2026-11/categories/food",
        json={"currency": "MYR", "limit_amount": "700.00"},
        headers=auth_headers,
    )
    client.put(
        "/api/v1/budgets/2026-11/categories/groceries",
        json={"currency": "MYR", "limit_amount": "500.00"},
        headers=auth_headers,
    )

    # Same month rejected
    same = client.post(
        "/api/v1/budgets/2026-11/copy-from/2026-11",
        json={"currency": "MYR"},
        headers=auth_headers,
    )
    assert same.status_code == 422

    # Missing source month rejected with 404
    missing = client.post(
        "/api/v1/budgets/2026-12/copy-from/2026-09",
        json={"currency": "MYR"},
        headers=auth_headers,
    )
    assert missing.status_code == 404

    # Copy 2026-11 -> 2026-12
    copied = client.post(
        "/api/v1/budgets/2026-12/copy-from/2026-11",
        json={"currency": "MYR"},
        headers=auth_headers,
    )
    assert copied.status_code == 200
    data = copied.json()
    assert data["month"] == "2026-12"
    assert data["currency"] == "MYR"
    assert data["monthly_income_cents"] == 480000
    assert data["savings_target_cents"] == 80000
    assert data["overall_limit_cents"] == 320000
    assert data["allocated_total_cents"] == 120000
    assert {c["category"] for c in data["categories"]} == {"food", "groceries"}


def test_budget_planner_requires_bearer_auth(client: TestClient) -> None:
    assert client.get("/api/v1/budgets/2026-12/plan").status_code == 401
    assert (
        client.put(
            "/api/v1/budgets/2026-12/categories/food",
            json={"currency": "MYR", "limit_amount": "500.00"},
        ).status_code
        == 401
    )
    assert client.post("/api/v1/budgets/2026-12/copy-from/2026-11").status_code == 401
