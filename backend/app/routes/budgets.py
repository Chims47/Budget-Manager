"""Monthly budget cap and category budget planner endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from psycopg.rows import dict_row

from app.auth import require_bearer_auth
from app.config import Settings, get_settings
from app.db.connection import get_conn
from app.routes.expenses import month_bounds_utc, resolve_timezone, validate_month
from app.schemas import (
    BudgetPlanResponse,
    CategoryBudgetResponse,
    CategoryBudgetState,
    CategoryBudgetStatus,
    CopyBudgetPlanRequest,
    DeleteCategoryBudgetResponse,
    MonthlyBudgetResponse,
    UpsertBudgetPlanRequest,
    UpsertBudgetRequest,
)
from app.services.parser import format_cents, normalize_blank

router = APIRouter(
    prefix="/api/v1/budgets",
    tags=["budgets"],
    dependencies=[Depends(require_bearer_auth)],
)


def _normalize_query_currency(raw: str | None, default_currency: str) -> str:
    cleaned = (raw if raw is not None else default_currency).strip().upper()
    if cleaned == "RM":
        return "MYR"
    if len(cleaned) != 3 or not cleaned.isalpha():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "VALIDATION_ERROR",
                "message": "currency must be a 3-letter ISO-4217 code (or RM).",
                "details": [],
            },
        )
    return cleaned


def _normalize_category_param(raw: str) -> str:
    cleaned = normalize_blank(raw)
    if cleaned is None or len(cleaned) > 64:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "VALIDATION_ERROR",
                "message": "category must be between 1 and 64 non-blank characters.",
                "details": [],
            },
        )
    return cleaned.lower()


def _build_budget_plan(
    *,
    month: str,
    currency: str,
    tz: str | None,
    settings: Settings,
) -> BudgetPlanResponse:
    valid_month = validate_month(month.strip())
    tz_info = resolve_timezone(tz, settings.default_timezone)
    start_utc, end_utc = month_bounds_utc(valid_month, tz_info)

    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT limit_cents, monthly_income_cents, savings_target_cents
                FROM monthly_budgets
                WHERE month = %s AND TRIM(currency) = %s
                """,
                (valid_month, currency),
            )
            mb_row = cur.fetchone()

            cur.execute(
                """
                SELECT category, limit_cents
                FROM category_budgets
                WHERE month = %s AND TRIM(currency) = %s
                ORDER BY category ASC
                """,
                (valid_month, currency),
            )
            cat_limits = {str(r["category"]): int(r["limit_cents"]) for r in cur.fetchall()}

            cur.execute(
                """
                SELECT category,
                       COALESCE(SUM(amount_cents), 0)::BIGINT AS spent_cents,
                       COUNT(*)::INT AS expense_count
                FROM expenses
                WHERE occurred_at >= %s
                  AND occurred_at < %s
                  AND TRIM(currency) = %s
                GROUP BY category
                """,
                (start_utc, end_utc, currency),
            )
            cat_spent = {
                str(r["category"]): (int(r["spent_cents"]), int(r["expense_count"]))
                for r in cur.fetchall()
            }

    overall_limit_cents = (
        int(mb_row["limit_cents"]) if mb_row and mb_row["limit_cents"] is not None else None
    )
    monthly_income_cents = (
        int(mb_row["monthly_income_cents"])
        if mb_row and mb_row["monthly_income_cents"] is not None
        else None
    )
    savings_target_cents = (
        int(mb_row["savings_target_cents"])
        if mb_row and mb_row["savings_target_cents"] is not None
        else None
    )

    allocated_total_cents = sum(cat_limits.values())
    total_spent_cents = sum(pair[0] for pair in cat_spent.values())

    spendable_pool: int | None = None
    if overall_limit_cents is not None:
        spendable_pool = overall_limit_cents
    elif monthly_income_cents is not None:
        spendable_pool = max(0, monthly_income_cents - (savings_target_cents or 0))

    unallocated_cents = (
        spendable_pool - allocated_total_cents if spendable_pool is not None else None
    )

    remaining_basis = (
        overall_limit_cents
        if overall_limit_cents is not None
        else (allocated_total_cents if allocated_total_cents > 0 else None)
    )
    remaining_cents = (
        remaining_basis - total_spent_cents if remaining_basis is not None else None
    )

    all_categories = sorted(set(cat_limits.keys()) | set(cat_spent.keys()))
    category_rows: list[CategoryBudgetStatus] = []
    for cat in all_categories:
        limit_c = cat_limits.get(cat)
        spent_c, count = cat_spent.get(cat, (0, 0))
        if limit_c is not None:
            rem_c = limit_c - spent_c
            if limit_c > 0:
                pct = round((spent_c / limit_c) * 100.0, 1)
            else:
                pct = 100.0 if spent_c > 0 else 0.0
            if rem_c < 0:
                cat_state: CategoryBudgetState = "over"
            elif pct >= 75.0:
                cat_state = "warning"
            else:
                cat_state = "ok"
        else:
            rem_c = None
            pct = None
            cat_state = "unbudgeted"

        category_rows.append(
            CategoryBudgetStatus(
                category=cat,
                currency=currency,
                limit_cents=limit_c,
                limit_amount=format_cents(limit_c) if limit_c is not None else None,
                spent_cents=spent_c,
                spent_amount=format_cents(spent_c),
                remaining_cents=rem_c,
                remaining_amount=format_cents(rem_c) if rem_c is not None else None,
                utilization_pct=pct,
                expense_count=count,
                status=cat_state,
            )
        )

    # Sort budgeted categories first (highest cap / spend first), then unbudgeted by spend desc
    category_rows.sort(
        key=lambda row: (
            row.limit_cents is None,
            -(row.limit_cents if row.limit_cents is not None else 0),
            -row.spent_cents,
            row.category,
        )
    )

    return BudgetPlanResponse(
        month=valid_month,
        currency=currency,
        monthly_income_cents=monthly_income_cents,
        monthly_income_amount=(
            format_cents(monthly_income_cents) if monthly_income_cents is not None else None
        ),
        savings_target_cents=savings_target_cents,
        savings_target_amount=(
            format_cents(savings_target_cents) if savings_target_cents is not None else None
        ),
        overall_limit_cents=overall_limit_cents,
        overall_limit_amount=(
            format_cents(overall_limit_cents) if overall_limit_cents is not None else None
        ),
        allocated_total_cents=allocated_total_cents,
        allocated_total_amount=format_cents(allocated_total_cents),
        unallocated_cents=unallocated_cents,
        unallocated_amount=(
            format_cents(unallocated_cents) if unallocated_cents is not None else None
        ),
        total_spent_cents=total_spent_cents,
        total_spent_amount=format_cents(total_spent_cents),
        remaining_cents=remaining_cents,
        remaining_amount=(
            format_cents(remaining_cents) if remaining_cents is not None else None
        ),
        categories=category_rows,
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


@router.get("/{month}/plan", response_model=BudgetPlanResponse)
def get_budget_plan(
    month: str,
    currency: str | None = Query(default=None),
    tz: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
) -> BudgetPlanResponse:
    """Return full monthly budget plan (income, savings, cap, category caps vs spend)."""
    resolved_currency = _normalize_query_currency(currency, settings.default_currency)
    return _build_budget_plan(
        month=month,
        currency=resolved_currency,
        tz=tz,
        settings=settings,
    )


@router.put("/{month}/plan", response_model=BudgetPlanResponse)
def upsert_budget_plan(
    month: str,
    payload: UpsertBudgetPlanRequest,
    tz: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
) -> BudgetPlanResponse:
    """Create or update monthly income, savings target, and/or overall budget cap."""
    valid_month = validate_month(month.strip())

    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT limit_cents, monthly_income_cents, savings_target_cents
                FROM monthly_budgets
                WHERE month = %s AND TRIM(currency) = %s
                """,
                (valid_month, payload.currency),
            )
            existing = cur.fetchone()

            if existing:
                next_limit = (
                    payload.resolved_overall_limit_cents
                    if payload.has_overall_limit
                    else int(existing["limit_cents"])
                )
                next_income = (
                    payload.resolved_monthly_income_cents
                    if payload.has_monthly_income
                    else existing["monthly_income_cents"]
                )
                next_savings = (
                    payload.resolved_savings_target_cents
                    if payload.has_savings_target
                    else existing["savings_target_cents"]
                )
            else:
                next_income = (
                    payload.resolved_monthly_income_cents if payload.has_monthly_income else None
                )
                next_savings = (
                    payload.resolved_savings_target_cents if payload.has_savings_target else None
                )
                if payload.has_overall_limit and payload.resolved_overall_limit_cents is not None:
                    next_limit = payload.resolved_overall_limit_cents
                elif next_income is not None:
                    next_limit = max(0, next_income - (next_savings or 0))
                else:
                    next_limit = 0

            cur.execute(
                """
                INSERT INTO monthly_budgets (
                  month, currency, limit_cents,
                  monthly_income_cents, savings_target_cents, updated_at
                )
                VALUES (%s, %s, %s, %s, %s, now())
                ON CONFLICT (month, currency)
                DO UPDATE SET
                  limit_cents = EXCLUDED.limit_cents,
                  monthly_income_cents = EXCLUDED.monthly_income_cents,
                  savings_target_cents = EXCLUDED.savings_target_cents,
                  updated_at = now()
                """,
                (valid_month, payload.currency, next_limit, next_income, next_savings),
            )
            conn.commit()

    return _build_budget_plan(
        month=valid_month,
        currency=payload.currency,
        tz=tz,
        settings=settings,
    )


@router.put("/{month}/categories/{category}", response_model=CategoryBudgetResponse)
def upsert_category_budget(
    month: str,
    category: str,
    payload: UpsertBudgetRequest,
) -> CategoryBudgetResponse:
    """Create or update a monthly budget cap for a specific category."""
    valid_month = validate_month(month.strip())
    norm_category = _normalize_category_param(category)
    limit_cents = payload.resolved_limit_cents

    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                INSERT INTO category_budgets (month, currency, category, limit_cents, updated_at)
                VALUES (%s, %s, %s, %s, now())
                ON CONFLICT (month, currency, category)
                DO UPDATE SET limit_cents = EXCLUDED.limit_cents, updated_at = now()
                RETURNING month, TRIM(currency) AS currency, category, limit_cents
                """,
                (valid_month, payload.currency, norm_category, limit_cents),
            )
            row = cur.fetchone()
            conn.commit()

    resolved_limit = int(row["limit_cents"])
    return CategoryBudgetResponse(
        month=str(row["month"]),
        currency=str(row["currency"]).strip(),
        category=str(row["category"]),
        limit_cents=resolved_limit,
        limit_amount=format_cents(resolved_limit),
    )


@router.delete("/{month}/categories/{category}", response_model=DeleteCategoryBudgetResponse)
def delete_category_budget(
    month: str,
    category: str,
    currency: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
) -> DeleteCategoryBudgetResponse:
    """Delete a category budget cap for a month and currency."""
    valid_month = validate_month(month.strip())
    norm_category = _normalize_category_param(category)
    resolved_currency = _normalize_query_currency(currency, settings.default_currency)

    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                DELETE FROM category_budgets
                WHERE month = %s AND TRIM(currency) = %s AND category = %s
                RETURNING category
                """,
                (valid_month, resolved_currency, norm_category),
            )
            deleted = cur.fetchone()
            conn.commit()

    if deleted is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "NOT_FOUND",
                "message": (
                    f"Category budget '{norm_category}' not found for "
                    f"{valid_month} ({resolved_currency})."
                ),
                "details": [],
            },
        )

    return DeleteCategoryBudgetResponse(
        deleted=True,
        month=valid_month,
        currency=resolved_currency,
        category=norm_category,
    )


@router.post("/{month}/copy-from/{source_month}", response_model=BudgetPlanResponse)
def copy_budget_plan(
    month: str,
    source_month: str,
    payload: CopyBudgetPlanRequest | None = None,
    tz: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
) -> BudgetPlanResponse:
    """Copy monthly plan (income, savings, overall cap, and category caps) from source_month."""
    target_month = validate_month(month.strip())
    src_month = validate_month(source_month.strip())
    if target_month == src_month:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "VALIDATION_ERROR",
                "message": "Target month and source month must be different.",
                "details": [],
            },
        )

    currency = payload.currency if payload is not None else settings.default_currency

    with get_conn() as conn:
        with conn.transaction():
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    """
                    SELECT limit_cents, monthly_income_cents, savings_target_cents
                    FROM monthly_budgets
                    WHERE month = %s AND TRIM(currency) = %s
                    """,
                    (src_month, currency),
                )
                src_mb = cur.fetchone()

                cur.execute(
                    """
                    SELECT category, limit_cents
                    FROM category_budgets
                    WHERE month = %s AND TRIM(currency) = %s
                    """,
                    (src_month, currency),
                )
                src_cats = cur.fetchall()

                if src_mb is None and not src_cats:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail={
                            "code": "NOT_FOUND",
                            "message": f"No budget plan found in {src_month} for {currency}.",
                            "details": [],
                        },
                    )

                if src_mb is not None:
                    cur.execute(
                        """
                        INSERT INTO monthly_budgets (
                          month, currency, limit_cents,
                          monthly_income_cents, savings_target_cents, updated_at
                        )
                        VALUES (%s, %s, %s, %s, %s, now())
                        ON CONFLICT (month, currency)
                        DO UPDATE SET
                          limit_cents = EXCLUDED.limit_cents,
                          monthly_income_cents = EXCLUDED.monthly_income_cents,
                          savings_target_cents = EXCLUDED.savings_target_cents,
                          updated_at = now()
                        """,
                        (
                            target_month,
                            currency,
                            int(src_mb["limit_cents"]),
                            src_mb["monthly_income_cents"],
                            src_mb["savings_target_cents"],
                        ),
                    )

                for cat_row in src_cats:
                    cur.execute(
                        """
                        INSERT INTO category_budgets (
                          month, currency, category, limit_cents, updated_at
                        )
                        VALUES (%s, %s, %s, %s, now())
                        ON CONFLICT (month, currency, category)
                        DO UPDATE SET limit_cents = EXCLUDED.limit_cents, updated_at = now()
                        """,
                        (
                            target_month,
                            currency,
                            str(cat_row["category"]),
                            int(cat_row["limit_cents"]),
                        ),
                    )

    return _build_budget_plan(
        month=target_month,
        currency=currency,
        tz=tz,
        settings=settings,
    )
