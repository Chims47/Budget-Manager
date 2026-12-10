"""Monthly budget cap endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from psycopg.rows import dict_row

from app.auth import require_bearer_auth
from app.db.connection import get_conn
from app.routes.expenses import validate_month
from app.schemas import MonthlyBudgetResponse, UpsertBudgetRequest
from app.services.parser import format_cents

router = APIRouter(
    prefix="/api/v1/budgets",
    tags=["budgets"],
    dependencies=[Depends(require_bearer_auth)],
)


@router.put("/{month}", response_model=MonthlyBudgetResponse)
def upsert_monthly_budget(
    month: str,
    payload: UpsertBudgetRequest,
) -> MonthlyBudgetResponse:
    """Create or update a monthly budget cap for a month and currency."""
    valid_month = validate_month(month.strip())
    limit_cents = payload.resolved_limit_cents

    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                INSERT INTO monthly_budgets (month, currency, limit_cents, updated_at)
                VALUES (%s, %s, %s, now())
                ON CONFLICT (month, currency)
                DO UPDATE SET limit_cents = EXCLUDED.limit_cents, updated_at = now()
                RETURNING month, TRIM(currency) AS currency, limit_cents
                """,
                (valid_month, payload.currency, limit_cents),
            )
            row = cur.fetchone()
            conn.commit()

    resolved_limit = int(row["limit_cents"])
    return MonthlyBudgetResponse(
        month=str(row["month"]),
        currency=str(row["currency"]).strip(),
        limit_cents=resolved_limit,
        limit_amount=format_cents(resolved_limit),
    )
