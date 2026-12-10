"""Black-box end-to-end acceptance tests for Budget-Manager Gate 1 verification."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
SHORTCUTS_DOC_PATH = REPO_ROOT / "docs" / "iphone-shortcuts-setup.md"
SHORTCUTS_COMPONENT_PATH = REPO_ROOT / "frontend" / "src" / "components" / "ShortcutsGuide.tsx"
FRONTEND_DIST_DIR = REPO_ROOT / "frontend" / "dist"


def _parse_doc_workflow_templates() -> dict[str, dict[str, Any]]:
    content = SHORTCUTS_DOC_PATH.read_text(encoding="utf-8")
    blocks = re.findall(r"```json\s*\n(\{.*?\})\s*\n```", content, flags=re.DOTALL)
    assert len(blocks) == 4, f"Expected 4 JSON blocks in {SHORTCUTS_DOC_PATH}, found {len(blocks)}"
    templates: dict[str, dict[str, Any]] = {}
    for block in blocks:
        parsed = json.loads(block)
        source = parsed["source"]
        templates[source] = parsed
    return templates


def _parse_ui_workflow_templates() -> dict[str, dict[str, Any]]:
    content = SHORTCUTS_COMPONENT_PATH.read_text(encoding="utf-8")
    matches = re.findall(
        r"const WORKFLOW_[ABCD]_JSON = JSON\.stringify\(\s*(\{.*?\}),\s*null,\s*2\s*\);",
        content,
        flags=re.DOTALL,
    )
    assert len(matches) == 4, (
        f"Expected 4 workflow JSON constants in {SHORTCUTS_COMPONENT_PATH}, found {len(matches)}"
    )
    templates: dict[str, dict[str, Any]] = {}
    for raw_obj in matches:
        # Convert JS object literal (unquoted keys + trailing comma) into strict JSON.
        json_text = re.sub(r"^(\s*)([a-z_]+):", r'\1"\2":', raw_obj, flags=re.MULTILINE)
        json_text = re.sub(r",(\s*\})", r"\1", json_text)
        parsed = json.loads(json_text)
        templates[parsed["source"]] = parsed
    return templates


def _replace_placeholders(template: dict[str, Any], replacements: dict[str, str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in template.items():
        if isinstance(value, str):
            updated = value
            for placeholder, sample in replacements.items():
                updated = updated.replace(placeholder, sample)
            out[key] = updated
        else:
            out[key] = value
    return out


def test_docs_and_ui_shortcuts_templates_match_and_have_no_secrets() -> None:
    doc_templates = _parse_doc_workflow_templates()
    ui_templates = _parse_ui_workflow_templates()

    assert set(doc_templates.keys()) == {"apple_pay", "sms", "shortcut_manual", "tng_ewallet"}
    assert doc_templates == ui_templates

    doc_text = SHORTCUTS_DOC_PATH.read_text(encoding="utf-8")
    ui_text = SHORTCUTS_COMPONENT_PATH.read_text(encoding="utf-8")
    assert "<YOUR_CAPTURE_TOKEN>" in doc_text
    assert "<YOUR_CAPTURE_TOKEN>" in ui_text
    assert "neon.tech" not in ui_text.lower()
    assert "postgres://" not in ui_text.lower()


def test_e2e_iphone_shortcuts_and_budget_lifecycle(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    doc_templates = _parse_doc_workflow_templates()
    ui_templates = _parse_ui_workflow_templates()
    assert doc_templates == ui_templates

    created_ids: list[str] = []

    # 1. Workflow A — Apple Pay / Wallet Transaction Automation
    # 2026-12-01T02:30:00Z is 2026-11-30T21:30:00-05:00 in America/New_York
    workflow_a_payload = _replace_placeholders(
        doc_templates["apple_pay"],
        {
            "<Shortcut Input: Amount>": "RM 24.50",
            "<Shortcut Input: Merchant>": "Blue Bottle Coffee",
            "<Shortcut Input: Name>": "Apple Card",
            "<Current Date (ISO 8601 with seconds)>": "2026-12-01T02:30:00Z",
            "<Shortcut UUID>": "a1111111-1111-4111-8111-111111111111",
        },
    )
    resp_a1 = client.post("/api/v1/expenses/capture", json=workflow_a_payload, headers=auth_headers)
    assert resp_a1.status_code == 201
    data_a1 = resp_a1.json()
    assert data_a1["deduplicated"] is False
    exp_a = data_a1["expense"]
    created_ids.append(exp_a["id"])
    assert exp_a["source"] == "apple_pay"
    assert exp_a["amount_cents"] == 2450
    assert exp_a["amount"] == "24.50"
    assert exp_a["currency"] == "MYR"
    assert exp_a["merchant"] == "Blue Bottle Coffee"
    assert exp_a["card_name"] == "Apple Card"
    assert exp_a["parse_status"] == "structured"
    assert exp_a["idempotency_key"] == "ap-a1111111-1111-4111-8111-111111111111"

    # Idempotent retry -> 200 OK, deduplicated=True, same expense ID
    resp_a2 = client.post("/api/v1/expenses/capture", json=workflow_a_payload, headers=auth_headers)
    assert resp_a2.status_code == 200
    assert resp_a2.json()["deduplicated"] is True
    assert resp_a2.json()["expense"]["id"] == exp_a["id"]

    # 2. Workflow B — SMS / Bank Notification Automation (parsed + raw_text proof)
    sms_parsed_text = (
        "Maybank Alert: You spent RM18.75 at Trader Joe's on card ending in 4321. "
        "Avail Bal: RM 942.10."
    )
    workflow_b_parsed = _replace_placeholders(
        doc_templates["sms"],
        {
            "<Shortcut Input: Content>": sms_parsed_text,
            "<Current Date (ISO 8601 with seconds)>": "2026-12-10T15:00:00Z",
            "<Shortcut UUID>": "b2222222-2222-4222-8222-222222222222",
        },
    )
    resp_b1 = client.post("/api/v1/expenses/capture", json=workflow_b_parsed, headers=auth_headers)
    assert resp_b1.status_code == 201
    exp_b1 = resp_b1.json()["expense"]
    created_ids.append(exp_b1["id"])
    assert exp_b1["source"] == "sms"
    assert exp_b1["amount_cents"] == 1875
    assert exp_b1["merchant"] == "Trader Joe's"
    assert exp_b1["raw_text"] == sms_parsed_text
    assert exp_b1["parse_status"] == "parsed"

    resp_b1_retry = client.post(
        "/api/v1/expenses/capture", json=workflow_b_parsed, headers=auth_headers
    )
    assert resp_b1_retry.status_code == 200
    assert resp_b1_retry.json()["deduplicated"] is True
    assert resp_b1_retry.json()["expense"]["id"] == exp_b1["id"]

    # 3. Workflow B — SMS with unrecognized merchant -> needs_review + raw_text proof preserved
    sms_review_text = "Alert: card *9876 charged RM 45.00. Ref 778899."
    workflow_b_review = _replace_placeholders(
        doc_templates["sms"],
        {
            "<Shortcut Input: Content>": sms_review_text,
            "<Current Date (ISO 8601 with seconds)>": "2026-12-11T10:00:00Z",
            "<Shortcut UUID>": "b3333333-3333-4333-8333-333333333333",
        },
    )
    resp_b2 = client.post("/api/v1/expenses/capture", json=workflow_b_review, headers=auth_headers)
    assert resp_b2.status_code == 201
    exp_b2 = resp_b2.json()["expense"]
    created_ids.append(exp_b2["id"])
    assert exp_b2["amount_cents"] == 4500
    assert exp_b2["merchant"] == "Unknown Merchant"
    assert exp_b2["parse_status"] == "needs_review"
    assert exp_b2["raw_text"] == sms_review_text

    # 4. Workflow C — Manual Quick-Entry Shortcut (exact documented schema without occurred_at)
    workflow_c_payload = _replace_placeholders(
        ui_templates["shortcut_manual"],
        {
            "<Provided Amount>": "12.25",
            "<Provided Merchant>": "Ramen Nagi",
            "<Chosen Category>": "Food",
            "<Shortcut UUID>": "c4444444-4444-4444-8444-444444444444",
        },
    )
    resp_c1 = client.post("/api/v1/expenses/capture", json=workflow_c_payload, headers=auth_headers)
    assert resp_c1.status_code == 201
    exp_c = resp_c1.json()["expense"]
    created_ids.append(exp_c["id"])
    assert exp_c["source"] == "shortcut_manual"
    assert exp_c["amount_cents"] == 1225
    assert exp_c["amount"] == "12.25"
    assert exp_c["merchant"] == "Ramen Nagi"
    assert exp_c["category"] == "food"
    assert exp_c["parse_status"] == "structured"

    resp_c_retry = client.post(
        "/api/v1/expenses/capture", json=workflow_c_payload, headers=auth_headers
    )
    assert resp_c_retry.status_code == 200
    assert resp_c_retry.json()["deduplicated"] is True
    assert resp_c_retry.json()["expense"]["id"] == exp_c["id"]

    # 5. PUT /api/v1/budgets/{month} + timezone-aware GET /api/v1/expenses & summary
    budget_resp = client.put(
        "/api/v1/budgets/2026-12",
        json={"currency": "MYR", "limit_amount": "200.00"},
        headers=auth_headers,
    )
    assert budget_resp.status_code == 200
    assert budget_resp.json()["limit_cents"] == 20000
    assert budget_resp.json()["limit_amount"] == "200.00"

    # In America/New_York, Workflow A (2026-12-01T02:30:00Z) falls in 2026-11, not 2026-12
    list_ny_nov = client.get(
        "/api/v1/expenses?month=2026-11&tz=America/New_York", headers=auth_headers
    )
    assert list_ny_nov.status_code == 200
    ny_nov_ids = {item["id"] for item in list_ny_nov.json()["items"]}
    assert exp_a["id"] in ny_nov_ids

    list_ny_dec = client.get(
        "/api/v1/expenses?month=2026-12&tz=America/New_York", headers=auth_headers
    )
    assert list_ny_dec.status_code == 200
    ny_dec_ids = {item["id"] for item in list_ny_dec.json()["items"]}
    assert exp_a["id"] not in ny_dec_ids
    assert {exp_b1["id"], exp_b2["id"]}.issubset(ny_dec_ids)

    # All 4 captured items appear in unfiltered list
    list_all = client.get("/api/v1/expenses", headers=auth_headers)
    assert list_all.status_code == 200
    assert list_all.json()["total"] == 4

    summary_ny_dec = client.get(
        "/api/v1/expenses/summary?month=2026-12&tz=America/New_York", headers=auth_headers
    )
    assert summary_ny_dec.status_code == 200
    summary_data = summary_ny_dec.json()
    assert summary_data["month"] == "2026-12"
    assert summary_data["needs_review_count"] == 1
    expected_dec_ny_cents = 1875 + 4500 + (
        1225 if exp_c["occurred_at"].startswith("2026-12-") else 0
    )
    myr_row = next(r for r in summary_data["totals_by_currency"] if r["currency"] == "MYR")
    assert myr_row["total_cents"] == expected_dec_ny_cents
    assert myr_row["budget_cents"] == 20000
    assert myr_row["remaining_cents"] == 20000 - expected_dec_ny_cents

    # 6. PATCH promotes needs_review -> structured while keeping raw_text immutable
    patch_resp = client.patch(
        f"/api/v1/expenses/{exp_b2['id']}",
        json={"merchant": "Local Pharmacy", "category": "health"},
        headers=auth_headers,
    )
    assert patch_resp.status_code == 200
    patched_exp = patch_resp.json()["expense"]
    assert patched_exp["merchant"] == "Local Pharmacy"
    assert patched_exp["category"] == "health"
    assert patched_exp["parse_status"] == "structured"
    assert patched_exp["raw_text"] == sms_review_text

    summary_after_patch = client.get(
        "/api/v1/expenses/summary?month=2026-12&tz=America/New_York", headers=auth_headers
    )
    assert summary_after_patch.status_code == 200
    assert summary_after_patch.json()["needs_review_count"] == 0

    # 7. DELETE cleanup across all created expenses
    for exp_id in created_ids:
        del_resp = client.delete(f"/api/v1/expenses/{exp_id}", headers=auth_headers)
        assert del_resp.status_code == 200
        assert del_resp.json() == {"deleted": True, "id": exp_id}

        repeat_del = client.delete(f"/api/v1/expenses/{exp_id}", headers=auth_headers)
        assert repeat_del.status_code == 404

    list_after_delete = client.get("/api/v1/expenses", headers=auth_headers)
    assert list_after_delete.status_code == 200
    assert list_after_delete.json()["total"] == 0


def test_e2e_explicit_auth_and_validation_rejections(
    client: TestClient, auth_headers: dict[str, str]
) -> None:
    # Unauthenticated and bad-token rejections -> 401
    no_auth = client.post(
        "/api/v1/expenses/capture",
        json={"source": "shortcut_manual", "amount": "10.00", "merchant": "Test"},
    )
    assert no_auth.status_code == 401
    assert no_auth.headers.get("www-authenticate") == "Bearer"
    assert no_auth.json()["error"]["code"] == "UNAUTHORIZED"

    bad_token = "wrong-token-value-should-not-echo"
    bad_auth = client.get(
        "/api/v1/expenses", headers={"Authorization": f"Bearer {bad_token}"}
    )
    assert bad_auth.status_code == 401
    assert bad_auth.json()["error"]["code"] == "UNAUTHORIZED"
    assert bad_token not in bad_auth.text

    # Unparseable SMS -> 422 UNPARSEABLE_AMOUNT without leaking raw_text
    secret_sms = "Private account alert: available balance $999.00 only"
    unparseable = client.post(
        "/api/v1/expenses/capture",
        json={"source": "sms", "raw_text": secret_sms},
        headers=auth_headers,
    )
    assert unparseable.status_code == 422
    assert unparseable.json()["error"]["code"] == "UNPARSEABLE_AMOUNT"
    assert secret_sms not in unparseable.text

    # Validation rejections -> 422 VALIDATION_ERROR
    bad_amount = client.post(
        "/api/v1/expenses/capture",
        json={"source": "web_manual", "amount": "-5.00", "merchant": "Bad"},
        headers=auth_headers,
    )
    assert bad_amount.status_code == 422
    assert bad_amount.json()["error"]["code"] == "VALIDATION_ERROR"

    bad_tz = client.get("/api/v1/expenses/summary?tz=Not/A_Timezone", headers=auth_headers)
    assert bad_tz.status_code == 422
    assert bad_tz.json()["error"]["code"] == "VALIDATION_ERROR"


def test_frontend_dist_contains_no_leaked_secrets() -> None:
    index_html = FRONTEND_DIST_DIR / "index.html"
    if not index_html.exists():
        pytest.skip("frontend/dist not built in this environment")

    bundle_files = [index_html]
    assets_dir = FRONTEND_DIST_DIR / "assets"
    if assets_dir.exists():
        bundle_files.extend(
            p for p in assets_dir.rglob("*") if p.is_file() and p.suffix in {".js", ".css", ".html"}
        )

    assert len(bundle_files) >= 2, "Expected built index.html and asset files in frontend/dist"

    forbidden_markers = [
        "VITE_CAPTURE_BEARER_TOKEN",
        "VITE_DATABASE_URL",
        "CAPTURE_BEARER_TOKEN=",
        "NEON_DATABASE_URL",
        "DATABASE_URL",
        "neon.tech",
        "postgres://",
        "postgresql://",
        "replace-with-a-high-entropy-secret-token",
        "test-personal-capture-token",
    ]
    for env_key in ("CAPTURE_BEARER_TOKEN", "DATABASE_URL", "NEON_DATABASE_URL"):
        env_val = os.environ.get(env_key, "").strip()
        if len(env_val) >= 8:
            forbidden_markers.append(env_val)

    combined_contents = []
    for asset_path in bundle_files:
        text = asset_path.read_text(encoding="utf-8", errors="ignore")
        combined_contents.append(text)
        for marker in forbidden_markers:
            assert marker not in text, f"Secret marker {marker!r} leaked in {asset_path}"
        bearer_matches = re.findall(r"Authorization:\s*Bearer\s+([^\s\"'`\\]+)", text)
        for token_literal in bearer_matches:
            assert token_literal == "<YOUR_CAPTURE_TOKEN>", (
                f"Unexpected Bearer token literal {token_literal!r} in {asset_path}"
            )

    full_bundle = "\n".join(combined_contents)
    assert "<YOUR_CAPTURE_TOKEN>" in full_bundle
