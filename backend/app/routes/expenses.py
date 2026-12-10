"""Expense capture, listing, summary, update, and delete endpoints."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from psycopg.rows import dict_row

from app.auth import enforce_capture_rate_limit, require_bearer_auth
from app.config import Settings, get_settings
from app.db.connection import get_conn
from app.schemas import (
    CaptureExpenseRequest,
    CaptureExpenseResponse,
    CategoryTotal,
    CurrencyTotal,
    DeleteExpenseResponse,
    ExpenseListResponse,
    ExpenseOut,
    ExpenseSource,
    ExpenseSummaryResponse,
    ParseStatus,
    SourceTotal,
    UpdateExpenseRequest,
    UpdateExpenseResponse,
)
from app.services.parser import (
    UnparseableAmountError,
    format_cents,
    normalize_blank,
    parse_expense_inputs,
)

router = APIRouter(
    prefix="/api/v1/expenses",
    tags=["expenses"],
    dependencies=[Depends(require_bearer_auth)],
)

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")

_EXPENSE_COLUMNS = (
    "id, amount_cents, TRIM(currency) AS currency, merchant, category, source, "
    "card_name, raw_text, notes, parse_status, idempotency_key, "
    "occurred_at, created_at, updated_at"
)


def _format_utc(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


def _row_to_expense(row: dict[str, Any]) -> ExpenseOut:
    amount_cents = int(row["amount_cents"])
    return ExpenseOut(
        id=str(row["id"]),
        amount_cents=amount_cents,
        amount=format_cents(amount_cents),
        currency=str(row["currency"]).strip(),
        merchant=str(row["merchant"]),
        category=str(row["category"]),
        source=row["source"],
        card_name=row["card_name"],
        raw_text=row["raw_text"],
        notes=row["notes"],
        parse_status=row["parse_status"],
        idempotency_key=row["idempotency_key"],
        occurred_at=_format_utc(row["occurred_at"]),
        created_at=_format_utc(row["created_at"]),
        updated_at=_format_utc(row["updated_at"]),
    )


def resolve_timezone(tz_param: str | None, default_tz: str) -> ZoneInfo:
    """Validate and return an IANA ZoneInfo instance."""
    raw = (tz_param if tz_param is not None else default_tz).strip()
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "VALIDATION_ERROR",
                "message": "Timezone parameter cannot be blank.",
                "details": [],
            },
        )
    try:
        return ZoneInfo(raw)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "VALIDATION_ERROR",
                "message": f"Invalid IANA timezone: {raw}",
                "details": [],
            },
        ) from exc


def validate_month(month: str) -> str:
    """Validate YYYY-MM month format."""
    if not MONTH_RE.match(month):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "VALIDATION_ERROR",
                "message": "month must be in YYYY-MM format.",
                "details": [],
            },
        )
    return month


def month_bounds_utc(month: str, tz_info: ZoneInfo) -> tuple[datetime, datetime]:
    """Compute [start_utc, end_utc) boundaries for a YYYY-MM month in tz_info."""
    validate_month(month)
    year_str, mon_str = month.split("-")
    year, mon = int(year_str), int(mon_str)
    start_local = datetime(year, mon, 1, 0, 0, 0, tzinfo=tz_info)
    if mon == 12:
        end_local = datetime(year + 1, 1, 1, 0, 0, 0, tzinfo=tz_info)
    else:
        end_local = datetime(year, mon + 1, 1, 0, 0, 0, tzinfo=tz_info)
    return start_local.astimezone(timezone.utc), end_local.astimezone(timezone.utc)


def _escape_ilike(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.post(
    "/capture",
    response_model=CaptureExpenseResponse,
    dependencies=[Depends(enforce_capture_rate_limit)],
)
def capture_expense(
    payload: CaptureExpenseRequest,
    response: Response,
    idempotency_key_header: str | None = Header(default=None, alias="Idempotency-Key"),
    settings: Settings = Depends(get_settings),
) -> CaptureExpenseResponse:
    """Capture an expense from Apple Pay, SMS, manual shortcut, or web quick-entry."""
    header_key = normalize_blank(idempotency_key_header)
    if header_key is not None and len(header_key) > 128:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "VALIDATION_ERROR",
                "message": "Idempotency-Key header must be at most 128 characters.",
                "details": [],
            },
        )
    effective_key = header_key if header_key is not None else payload.idempotency_key

    try:
        parsed = parse_expense_inputs(
            raw_text=payload.raw_text,
            amount_cents=payload.resolved_amount_cents,
            currency=payload.currency,
            merchant=payload.merchant,
            default_currency=settings.default_currency,
        )
    except UnparseableAmountError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={
                "code": "UNPARSEABLE_AMOUNT",
                "message": str(exc),
                "details": [],
            },
        ) from exc

    category = payload.category or "uncategorized"
    occurred_at = payload.occurred_at or datetime.now(timezone.utc)
    expense_id = uuid4()

    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            if effective_key is not None:
                cur.execute(
                    f"""
                    INSERT INTO expenses (
                      id, amount_cents, currency, merchant, category, source,
                      card_name, raw_text, notes, parse_status, idempotency_key, occurred_at
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (idempotency_key) DO NOTHING
                    RETURNING {_EXPENSE_COLUMNS}
                    """,
                    (
                        expense_id,
                        parsed.amount_cents,
                        parsed.currency,
                        parsed.merchant,
                        category,
                        payload.source,
                        payload.card_name,
                        payload.raw_text,
                        payload.notes,
                        parsed.parse_status,
                        effective_key,
                        occurred_at,
                    ),
                )
                inserted = cur.fetchone()
                if inserted is not None:
                    conn.commit()
                    response.status_code = status.HTTP_201_CREATED
                    return CaptureExpenseResponse(
                        expense=_row_to_expense(inserted),
                        deduplicated=False,
                    )

                cur.execute(
                    f"SELECT {_EXPENSE_COLUMNS} FROM expenses WHERE idempotency_key = %s",
                    (effective_key,),
                )
                existing = cur.fetchone()
                conn.commit()
                if existing is None:
                    raise HTTPException(
                        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                        detail={
                            "code": "INTERNAL_ERROR",
                            "message": "Idempotency lookup failed.",
                            "details": [],
                        },
                    )
                response.status_code = status.HTTP_200_OK
                return CaptureExpenseResponse(
                    expense=_row_to_expense(existing),
                    deduplicated=True,
                )

            cur.execute(
                f"""
                INSERT INTO expenses (
                  id, amount_cents, currency, merchant, category, source,
                  card_name, raw_text, notes, parse_status, idempotency_key, occurred_at
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                RETURNING {_EXPENSE_COLUMNS}
                """,
                (
                    expense_id,
                    parsed.amount_cents,
                    parsed.currency,
                    parsed.merchant,
                    category,
                    payload.source,
                    payload.card_name,
                    payload.raw_text,
                    payload.notes,
                    parsed.parse_status,
                    None,
                    occurred_at,
                ),
            )
            created = cur.fetchone()
            conn.commit()

    response.status_code = status.HTTP_201_CREATED
    return CaptureExpenseResponse(
        expense=_row_to_expense(created),
        deduplicated=False,
    )


@router.get("", response_model=ExpenseListResponse)
def list_expenses(
    month: str | None = Query(default=None),
    tz: str | None = Query(default=None),
    source: ExpenseSource | None = Query(default=None),
    category: str | None = Query(default=None, max_length=64),
    currency: str | None = Query(default=None, max_length=3),
    parse_status: ParseStatus | None = Query(default=None),
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    settings: Settings = Depends(get_settings),
) -> ExpenseListResponse:
    """List expenses with optional month/timezone, attribute, and search filters."""
    tz_info = resolve_timezone(tz, settings.default_timezone)

    clauses: list[str] = []
    params: list[Any] = []

    if month is not None:
        start_utc, end_utc = month_bounds_utc(month.strip(), tz_info)
        clauses.append("occurred_at >= %s AND occurred_at < %s")
        params.extend([start_utc, end_utc])

    if source is not None:
        clauses.append("source = %s")
        params.append(source)

    clean_category = normalize_blank(category)
    if clean_category is not None:
        clauses.append("category = %s")
        params.append(clean_category.lower())

    clean_currency = normalize_blank(currency)
    if clean_currency is not None:
        if len(clean_currency) != 3 or not clean_currency.isalpha():
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={
                    "code": "VALIDATION_ERROR",
                    "message": "currency must be a 3-letter ISO-4217 code.",
                    "details": [],
                },
            )
        clauses.append("currency = %s")
        params.append(clean_currency.upper())

    if parse_status is not None:
        clauses.append("parse_status = %s")
        params.append(parse_status)

    clean_q = normalize_blank(q)
    if clean_q is not None:
        pattern = f"%{_escape_ilike(clean_q)}%"
        clauses.append(
            r"(merchant ILIKE %s ESCAPE '\' OR COALESCE(raw_text, '') ILIKE %s ESCAPE '\')"
        )
        params.extend([pattern, pattern])

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                f"SELECT COUNT(*)::INT AS total FROM expenses {where_sql}",
                params,
            )
            total = int(cur.fetchone()["total"])

            cur.execute(
                f"""
                SELECT {_EXPENSE_COLUMNS}
                FROM expenses
                {where_sql}
                ORDER BY occurred_at DESC, created_at DESC
                LIMIT %s OFFSET %s
                """,
                [*params, limit, offset],
            )
            rows = cur.fetchall()

    return ExpenseListResponse(
        items=[_row_to_expense(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/summary", response_model=ExpenseSummaryResponse)
def expense_summary(
    month: str | None = Query(default=None),
    tz: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
) -> ExpenseSummaryResponse:
    """Compute monthly totals by currency (with budgets), category, and source."""
    tz_info = resolve_timezone(tz, settings.default_timezone)
    target_month = (
        month.strip() if month is not None else datetime.now(tz_info).strftime("%Y-%m")
    )
    start_utc, end_utc = month_bounds_utc(target_month, tz_info)

    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT TRIM(currency) AS currency,
                       COALESCE(SUM(amount_cents), 0)::BIGINT AS total_cents,
                       COUNT(*)::INT AS count
                FROM expenses
                WHERE occurred_at >= %s AND occurred_at < %s
                GROUP BY TRIM(currency)
                """,
                (start_utc, end_utc),
            )
            expense_totals = {
                str(r["currency"]).strip(): (int(r["total_cents"]), int(r["count"]))
                for r in cur.fetchall()
            }

            cur.execute(
                """
                SELECT TRIM(currency) AS currency, limit_cents
                FROM monthly_budgets
                WHERE month = %s
                """,
                (target_month,),
            )
            budgets = {
                str(r["currency"]).strip(): int(r["limit_cents"])
                for r in cur.fetchall()
            }

            cur.execute(
                """
                SELECT category,
                       TRIM(currency) AS currency,
                       SUM(amount_cents)::BIGINT AS total_cents,
                       COUNT(*)::INT AS count
                FROM expenses
                WHERE occurred_at >= %s AND occurred_at < %s
                GROUP BY category, TRIM(currency)
                ORDER BY total_cents DESC, category ASC, currency ASC
                """,
                (start_utc, end_utc),
            )
            by_category = [
                CategoryTotal(
                    category=str(r["category"]),
                    currency=str(r["currency"]).strip(),
                    total_cents=int(r["total_cents"]),
                    total_amount=format_cents(int(r["total_cents"])),
                    count=int(r["count"]),
                )
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT source,
                       TRIM(currency) AS currency,
                       SUM(amount_cents)::BIGINT AS total_cents,
                       COUNT(*)::INT AS count
                FROM expenses
                WHERE occurred_at >= %s AND occurred_at < %s
                GROUP BY source, TRIM(currency)
                ORDER BY total_cents DESC, source ASC, currency ASC
                """,
                (start_utc, end_utc),
            )
            by_source = [
                SourceTotal(
                    source=r["source"],
                    currency=str(r["currency"]).strip(),
                    total_cents=int(r["total_cents"]),
                    total_amount=format_cents(int(r["total_cents"])),
                    count=int(r["count"]),
                )
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT COUNT(*)::INT AS cnt
                FROM expenses
                WHERE occurred_at >= %s AND occurred_at < %s
                  AND parse_status = 'needs_review'
                """,
                (start_utc, end_utc),
            )
            needs_review_count = int(cur.fetchone()["cnt"])

    all_currencies = sorted(set(expense_totals.keys()) | set(budgets.keys()))
    totals_by_currency: list[CurrencyTotal] = []
    for curr in all_currencies:
        total_cents, count = expense_totals.get(curr, (0, 0))
        budget_cents = budgets.get(curr)
        remaining_cents = (budget_cents - total_cents) if budget_cents is not None else None
        totals_by_currency.append(
            CurrencyTotal(
                currency=curr,
                total_cents=total_cents,
                total_amount=format_cents(total_cents),
                count=count,
                budget_cents=budget_cents,
                budget_amount=format_cents(budget_cents) if budget_cents is not None else None,
                remaining_cents=remaining_cents,
                remaining_amount=(
                    format_cents(remaining_cents) if remaining_cents is not None else None
                ),
            )
        )

    return ExpenseSummaryResponse(
        month=target_month,
        totals_by_currency=totals_by_currency,
        by_category=by_category,
        by_source=by_source,
        needs_review_count=needs_review_count,
    )


@router.patch("/{expense_id}", response_model=UpdateExpenseResponse)
def update_expense(
    expense_id: UUID,
    payload: UpdateExpenseRequest,
) -> UpdateExpenseResponse:
    """Update mutable expense fields while preserving raw_text proof."""
    fields_set = payload.model_fields_set

    with get_conn() as conn:
        with conn.transaction():
            with conn.cursor(row_factory=dict_row) as cur:
                cur.execute(
                    "SELECT id, parse_status FROM expenses WHERE id = %s FOR UPDATE",
                    (expense_id,),
                )
                existing = cur.fetchone()
                if existing is None:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail={
                            "code": "NOT_FOUND",
                            "message": "Expense not found.",
                            "details": [],
                        },
                    )

                set_clauses: list[str] = []
                params: list[Any] = []

                if "amount" in fields_set or "amount_cents" in fields_set:
                    set_clauses.append("amount_cents = %s")
                    params.append(payload.resolved_amount_cents)
                if "currency" in fields_set:
                    set_clauses.append("currency = %s")
                    params.append(payload.currency)
                if "merchant" in fields_set:
                    set_clauses.append("merchant = %s")
                    params.append(payload.merchant)
                if "category" in fields_set:
                    set_clauses.append("category = %s")
                    params.append(payload.category)
                if "card_name" in fields_set:
                    set_clauses.append("card_name = %s")
                    params.append(payload.card_name)
                if "notes" in fields_set:
                    set_clauses.append("notes = %s")
                    params.append(payload.notes)
                if "occurred_at" in fields_set:
                    set_clauses.append("occurred_at = %s")
                    params.append(payload.occurred_at)

                if "parse_status" in fields_set:
                    set_clauses.append("parse_status = %s")
                    params.append(payload.parse_status)
                elif (
                    "merchant" in fields_set
                    and existing["parse_status"] == "needs_review"
                    and payload.merchant != "Unknown Merchant"
                ):
                    set_clauses.append("parse_status = %s")
                    params.append("structured")

                set_clauses.append("updated_at = now()")
                params.append(expense_id)

                cur.execute(
                    f"""
                    UPDATE expenses
                    SET {", ".join(set_clauses)}
                    WHERE id = %s
                    RETURNING {_EXPENSE_COLUMNS}
                    """,
                    params,
                )
                updated = cur.fetchone()

    return UpdateExpenseResponse(expense=_row_to_expense(updated))


@router.delete("/{expense_id}", response_model=DeleteExpenseResponse)
def delete_expense(expense_id: UUID) -> DeleteExpenseResponse:
    """Delete an expense record by UUID."""
    with get_conn() as conn:
        with conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "DELETE FROM expenses WHERE id = %s RETURNING id",
                (expense_id,),
            )
            deleted = cur.fetchone()
            conn.commit()

    if deleted is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "NOT_FOUND",
                "message": "Expense not found.",
                "details": [],
            },
        )

    return DeleteExpenseResponse(deleted=True, id=str(deleted["id"]))
