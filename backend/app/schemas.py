"""Pydantic v2 request and response schemas for the Budget-Manager REST API."""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, field_validator, model_validator

from app.services.parser import MAX_AMOUNT_CENTS, normalize_blank, parse_amount_to_cents

ExpenseSource = Literal["apple_pay", "sms", "shortcut_manual", "web_manual", "tng_ewallet"]
ParseStatus = Literal["structured", "parsed", "needs_review"]


def _coerce_blank_str(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("Field cannot be a boolean.")
    if isinstance(value, str):
        return normalize_blank(value)
    return value


def _reject_bool_int(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("Integer field cannot be a boolean.")
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned if cleaned else None
    return value


def _coerce_currency_before(value: Any) -> Any:
    coerced = _coerce_blank_str(value)
    if isinstance(coerced, str) and coerced.upper() == "RM":
        return "MYR"
    return coerced


def _normalize_currency_code(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().upper()
    if cleaned == "RM":
        return "MYR"
    if len(cleaned) != 3 or not cleaned.isalpha():
        raise ValueError("currency must be a 3-letter ISO-4217 code.")
    return cleaned


def _ensure_utc_datetime(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class CaptureExpenseRequest(BaseModel):
    """Input payload for POST /api/v1/expenses/capture."""

    model_config = ConfigDict(extra="ignore")

    source: ExpenseSource = "shortcut_manual"
    amount: Decimal | float | int | str | None = None
    amount_cents: int | None = Field(default=None, gt=0, le=MAX_AMOUNT_CENTS)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    merchant: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=64)
    card_name: str | None = Field(default=None, max_length=100)
    raw_text: str | None = Field(default=None, max_length=2000)
    notes: str | None = Field(default=None, max_length=500)
    occurred_at: datetime | None = None
    idempotency_key: str | None = Field(default=None, max_length=128)

    _resolved_amount_cents: int | None = PrivateAttr(default=None)

    @field_validator("currency", mode="before")
    @classmethod
    def coerce_currency_alias(cls, v: Any) -> Any:
        return _coerce_currency_before(v)

    @field_validator(
        "amount",
        "merchant",
        "category",
        "card_name",
        "raw_text",
        "notes",
        "occurred_at",
        "idempotency_key",
        mode="before",
    )
    @classmethod
    def coerce_blanks(cls, v: Any) -> Any:
        return _coerce_blank_str(v)

    @field_validator("source", mode="before")
    @classmethod
    def coerce_source(cls, v: Any) -> Any:
        if v is None:
            return "shortcut_manual"
        if isinstance(v, str):
            cleaned = v.strip()
            return cleaned if cleaned else "shortcut_manual"
        return v

    @field_validator("amount_cents", mode="before")
    @classmethod
    def validate_amount_cents_type(cls, v: Any) -> Any:
        return _reject_bool_int(v)

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, v: str | None) -> str | None:
        return _normalize_currency_code(v)

    @field_validator("category")
    @classmethod
    def normalize_category(cls, v: str | None) -> str | None:
        return v.lower() if v is not None else None

    @field_validator("occurred_at")
    @classmethod
    def normalize_occurred_at(cls, v: datetime | None) -> datetime | None:
        return _ensure_utc_datetime(v)

    @model_validator(mode="after")
    def validate_amount_and_proof(self) -> CaptureExpenseRequest:
        parsed_cents: int | None = None
        if self.amount is not None:
            parsed_cents = parse_amount_to_cents(self.amount, allow_zero=False)

        if parsed_cents is not None and self.amount_cents is not None:
            if parsed_cents != self.amount_cents:
                raise ValueError("amount and amount_cents do not match.")

        resolved = parsed_cents if parsed_cents is not None else self.amount_cents
        if resolved is None and self.raw_text is None:
            raise ValueError("Either amount/amount_cents or raw_text must be provided.")

        self._resolved_amount_cents = resolved
        return self

    @property
    def resolved_amount_cents(self) -> int | None:
        return self._resolved_amount_cents


class UpdateExpenseRequest(BaseModel):
    """Input payload for PATCH /api/v1/expenses/{id}."""

    model_config = ConfigDict(extra="forbid")

    amount: Decimal | float | int | str | None = None
    amount_cents: int | None = Field(default=None, gt=0, le=MAX_AMOUNT_CENTS)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    merchant: str | None = Field(default=None, max_length=200)
    category: str | None = Field(default=None, max_length=64)
    card_name: str | None = Field(default=None, max_length=100)
    notes: str | None = Field(default=None, max_length=500)
    occurred_at: datetime | None = None
    parse_status: ParseStatus | None = None

    _resolved_amount_cents: int | None = PrivateAttr(default=None)

    @field_validator("currency", mode="before")
    @classmethod
    def coerce_currency_alias(cls, v: Any) -> Any:
        return _coerce_currency_before(v)

    @field_validator(
        "amount",
        "merchant",
        "category",
        "card_name",
        "notes",
        "occurred_at",
        mode="before",
    )
    @classmethod
    def coerce_blanks(cls, v: Any) -> Any:
        return _coerce_blank_str(v)

    @field_validator("amount_cents", mode="before")
    @classmethod
    def validate_amount_cents_type(cls, v: Any) -> Any:
        return _reject_bool_int(v)

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, v: str | None) -> str | None:
        return _normalize_currency_code(v)

    @field_validator("category")
    @classmethod
    def normalize_category(cls, v: str | None) -> str | None:
        return v.lower() if v is not None else None

    @field_validator("occurred_at")
    @classmethod
    def normalize_occurred_at(cls, v: datetime | None) -> datetime | None:
        return _ensure_utc_datetime(v)

    @model_validator(mode="after")
    def validate_patch_fields(self) -> UpdateExpenseRequest:
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided for update.")

        if "merchant" in self.model_fields_set and self.merchant is None:
            raise ValueError("merchant cannot be blank.")
        if "category" in self.model_fields_set and self.category is None:
            raise ValueError("category cannot be blank.")
        if "currency" in self.model_fields_set and self.currency is None:
            raise ValueError("currency cannot be blank.")
        if "occurred_at" in self.model_fields_set and self.occurred_at is None:
            raise ValueError("occurred_at cannot be null.")
        if "parse_status" in self.model_fields_set and self.parse_status is None:
            raise ValueError("parse_status cannot be null.")

        parsed_cents: int | None = None
        if self.amount is not None:
            parsed_cents = parse_amount_to_cents(self.amount, allow_zero=False)

        if parsed_cents is not None and self.amount_cents is not None:
            if parsed_cents != self.amount_cents:
                raise ValueError("amount and amount_cents do not match.")

        resolved = parsed_cents if parsed_cents is not None else self.amount_cents
        if ("amount" in self.model_fields_set or "amount_cents" in self.model_fields_set) and (
            resolved is None
        ):
            raise ValueError("amount/amount_cents cannot be null when provided.")

        self._resolved_amount_cents = resolved
        return self

    @property
    def resolved_amount_cents(self) -> int | None:
        return self._resolved_amount_cents


class UpsertBudgetRequest(BaseModel):
    """Input payload for PUT /api/v1/budgets/{month}."""

    model_config = ConfigDict(extra="forbid")

    currency: str = Field(default="MYR", min_length=3, max_length=3)
    limit_cents: int | None = Field(default=None, ge=0, le=MAX_AMOUNT_CENTS)
    limit_amount: Decimal | float | int | str | None = None

    _resolved_limit_cents: int = PrivateAttr(default=0)

    @field_validator("currency", mode="before")
    @classmethod
    def coerce_currency_alias(cls, v: Any) -> Any:
        return _coerce_currency_before(v)

    @field_validator("limit_amount", mode="before")
    @classmethod
    def coerce_blanks(cls, v: Any) -> Any:
        return _coerce_blank_str(v)

    @field_validator("limit_cents", mode="before")
    @classmethod
    def validate_limit_cents_type(cls, v: Any) -> Any:
        return _reject_bool_int(v)

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, v: str) -> str:
        normalized = _normalize_currency_code(v)
        if normalized is None:
            raise ValueError("currency is required.")
        return normalized

    @model_validator(mode="after")
    def validate_limits(self) -> UpsertBudgetRequest:
        parsed_cents: int | None = None
        if self.limit_amount is not None:
            parsed_cents = parse_amount_to_cents(self.limit_amount, allow_zero=True)

        if parsed_cents is not None and self.limit_cents is not None:
            if parsed_cents != self.limit_cents:
                raise ValueError("limit_amount and limit_cents do not match.")

        resolved = parsed_cents if parsed_cents is not None else self.limit_cents
        if resolved is None:
            raise ValueError("Either limit_cents or limit_amount must be provided.")

        self._resolved_limit_cents = resolved
        return self

    @property
    def resolved_limit_cents(self) -> int:
        return self._resolved_limit_cents


class ExpenseOut(BaseModel):
    """Serialized expense record matching frontend Expense interface."""

    id: str
    amount_cents: int
    amount: str
    currency: str
    merchant: str
    category: str
    source: ExpenseSource
    card_name: str | None
    raw_text: str | None
    notes: str | None
    parse_status: ParseStatus
    idempotency_key: str | None
    occurred_at: str
    created_at: str
    updated_at: str


class CaptureExpenseResponse(BaseModel):
    expense: ExpenseOut
    deduplicated: bool


class UpdateExpenseResponse(BaseModel):
    expense: ExpenseOut


class DeleteExpenseResponse(BaseModel):
    deleted: bool
    id: str


class ExpenseListResponse(BaseModel):
    items: list[ExpenseOut]
    total: int
    limit: int
    offset: int


class CurrencyTotal(BaseModel):
    currency: str
    total_cents: int
    total_amount: str
    count: int
    budget_cents: int | None
    budget_amount: str | None
    remaining_cents: int | None
    remaining_amount: str | None


class CategoryTotal(BaseModel):
    category: str
    currency: str
    total_cents: int
    total_amount: str
    count: int


class SourceTotal(BaseModel):
    source: ExpenseSource
    currency: str
    total_cents: int
    total_amount: str
    count: int


class ExpenseSummaryResponse(BaseModel):
    month: str
    totals_by_currency: list[CurrencyTotal]
    by_category: list[CategoryTotal]
    by_source: list[SourceTotal]
    needs_review_count: int


class MonthlyBudgetResponse(BaseModel):
    month: str
    currency: str
    limit_cents: int
    limit_amount: str


class UpsertBudgetPlanRequest(BaseModel):
    """Input payload for PUT /api/v1/budgets/{month}/plan."""

    model_config = ConfigDict(extra="forbid")

    currency: str = Field(default="MYR", min_length=3, max_length=3)
    overall_limit_cents: int | None = Field(default=None, ge=0, le=MAX_AMOUNT_CENTS)
    overall_limit_amount: Decimal | float | int | str | None = None
    monthly_income_cents: int | None = Field(default=None, ge=0, le=MAX_AMOUNT_CENTS)
    monthly_income_amount: Decimal | float | int | str | None = None
    savings_target_cents: int | None = Field(default=None, ge=0, le=MAX_AMOUNT_CENTS)
    savings_target_amount: Decimal | float | int | str | None = None

    _resolved_overall_limit_cents: int | None = PrivateAttr(default=None)
    _resolved_monthly_income_cents: int | None = PrivateAttr(default=None)
    _resolved_savings_target_cents: int | None = PrivateAttr(default=None)
    _has_overall_limit: bool = PrivateAttr(default=False)
    _has_monthly_income: bool = PrivateAttr(default=False)
    _has_savings_target: bool = PrivateAttr(default=False)

    @field_validator("currency", mode="before")
    @classmethod
    def coerce_currency_alias(cls, v: Any) -> Any:
        return _coerce_currency_before(v)

    @field_validator(
        "overall_limit_amount",
        "monthly_income_amount",
        "savings_target_amount",
        mode="before",
    )
    @classmethod
    def coerce_blanks(cls, v: Any) -> Any:
        return _coerce_blank_str(v)

    @field_validator(
        "overall_limit_cents",
        "monthly_income_cents",
        "savings_target_cents",
        mode="before",
    )
    @classmethod
    def validate_int_fields(cls, v: Any) -> Any:
        return _reject_bool_int(v)

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, v: str) -> str:
        normalized = _normalize_currency_code(v)
        if normalized is None:
            raise ValueError("currency is required.")
        return normalized

    @staticmethod
    def _resolve_optional_pair(
        amount_val: Decimal | float | int | str | None,
        cents_val: int | None,
        field_prefix: str,
    ) -> int | None:
        parsed_cents: int | None = None
        if amount_val is not None:
            parsed_cents = parse_amount_to_cents(amount_val, allow_zero=True)
        if parsed_cents is not None and cents_val is not None:
            if parsed_cents != cents_val:
                raise ValueError(f"{field_prefix}_amount and {field_prefix}_cents do not match.")
        return parsed_cents if parsed_cents is not None else cents_val

    @model_validator(mode="after")
    def validate_plan_fields(self) -> UpsertBudgetPlanRequest:
        self._has_overall_limit = (
            "overall_limit_amount" in self.model_fields_set
            or "overall_limit_cents" in self.model_fields_set
        )
        self._has_monthly_income = (
            "monthly_income_amount" in self.model_fields_set
            or "monthly_income_cents" in self.model_fields_set
        )
        self._has_savings_target = (
            "savings_target_amount" in self.model_fields_set
            or "savings_target_cents" in self.model_fields_set
        )

        if not (self._has_overall_limit or self._has_monthly_income or self._has_savings_target):
            raise ValueError(
                "At least one of overall_limit, monthly_income, or savings_target must be provided."
            )

        self._resolved_overall_limit_cents = self._resolve_optional_pair(
            self.overall_limit_amount, self.overall_limit_cents, "overall_limit"
        )
        self._resolved_monthly_income_cents = self._resolve_optional_pair(
            self.monthly_income_amount, self.monthly_income_cents, "monthly_income"
        )
        self._resolved_savings_target_cents = self._resolve_optional_pair(
            self.savings_target_amount, self.savings_target_cents, "savings_target"
        )

        if self._has_overall_limit and self._resolved_overall_limit_cents is None:
            raise ValueError("overall_limit cannot be null when provided.")

        return self

    @property
    def has_overall_limit(self) -> bool:
        return self._has_overall_limit

    @property
    def has_monthly_income(self) -> bool:
        return self._has_monthly_income

    @property
    def has_savings_target(self) -> bool:
        return self._has_savings_target

    @property
    def resolved_overall_limit_cents(self) -> int | None:
        return self._resolved_overall_limit_cents

    @property
    def resolved_monthly_income_cents(self) -> int | None:
        return self._resolved_monthly_income_cents

    @property
    def resolved_savings_target_cents(self) -> int | None:
        return self._resolved_savings_target_cents


class CopyBudgetPlanRequest(BaseModel):
    """Input payload for POST /api/v1/budgets/{month}/copy-from/{source_month}."""

    model_config = ConfigDict(extra="forbid")

    currency: str = Field(default="MYR", min_length=3, max_length=3)

    @field_validator("currency", mode="before")
    @classmethod
    def coerce_currency_alias(cls, v: Any) -> Any:
        return _coerce_currency_before(v)

    @field_validator("currency")
    @classmethod
    def validate_currency(cls, v: str) -> str:
        normalized = _normalize_currency_code(v)
        if normalized is None:
            raise ValueError("currency is required.")
        return normalized


CategoryBudgetState = Literal["ok", "warning", "over", "unbudgeted"]


class CategoryBudgetStatus(BaseModel):
    category: str
    currency: str
    limit_cents: int | None
    limit_amount: str | None
    spent_cents: int
    spent_amount: str
    remaining_cents: int | None
    remaining_amount: str | None
    utilization_pct: float | None
    expense_count: int
    status: CategoryBudgetState


class CategoryBudgetResponse(BaseModel):
    month: str
    currency: str
    category: str
    limit_cents: int
    limit_amount: str


class DeleteCategoryBudgetResponse(BaseModel):
    deleted: bool
    month: str
    currency: str
    category: str


class BudgetPlanResponse(BaseModel):
    month: str
    currency: str
    monthly_income_cents: int | None
    monthly_income_amount: str | None
    savings_target_cents: int | None
    savings_target_amount: str | None
    overall_limit_cents: int | None
    overall_limit_amount: str | None
    allocated_total_cents: int
    allocated_total_amount: str
    unallocated_cents: int | None
    unallocated_amount: str | None
    total_spent_cents: int
    total_spent_amount: str
    remaining_cents: int | None
    remaining_amount: str | None
    categories: list[CategoryBudgetStatus]


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    db: Literal["ok", "error"]


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: list[Any] = Field(default_factory=list)


class ErrorResponse(BaseModel):
    error: ErrorDetail
