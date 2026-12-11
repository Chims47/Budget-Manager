"""Deterministic SMS / shortcut message parser and currency-amount normalization."""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

MAX_AMOUNT_CENTS = 1_000_000_000  # 10,000,000.00 in uniform minor-unit=2 scaling
_CENT_QUANT = Decimal("0.01")

SUPPORTED_CURRENCIES = frozenset(
    {"MYR", "USD", "CAD", "EUR", "GBP", "CNY", "JPY", "AUD", "SGD", "HKD"}
)
_DOLLAR_CURRENCIES = frozenset({"USD", "CAD", "AUD", "SGD", "HKD", "NZD"})

_EXPLICIT_AMOUNT_PREFIX_RE = re.compile(
    r"^(?:CA\$|AU\$|HK\$|NZ\$|US\$|S\$|RMB|MYR|RM(?!B)|USD|CAD|EUR|GBP|CNY|JPY|AUD|SGD|HKD|[$€£¥￥]|人民币)\s*",
    re.IGNORECASE,
)
_EXPLICIT_AMOUNT_SUFFIX_RE = re.compile(
    r"\s*(?:MYR|RM(?!B)|USD|CAD|EUR|GBP|CNY|JPY|AUD|SGD|HKD|元|円)$",
    re.IGNORECASE,
)
_EXPLICIT_NUMBER_RE = re.compile(
    r"^[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)$"
)

# Candidate amount extraction from free-form SMS/notification text
_SMS_CANDIDATE_RE = re.compile(
    r"(?P<prefix>CA\$|AU\$|HK\$|NZ\$|US\$|S\$|RMB|MYR|(?<![A-Za-z])RM(?!B)|USD|CAD|EUR|GBP|CNY|JPY|AUD|SGD|HKD|[$€£¥￥]|人民币)?"
    r"\s*"
    r"(?P<number>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    r"(?:\s*(?P<suffix>MYR|RM(?!B)|USD|CAD|EUR|GBP|CNY|JPY|AUD|SGD|HKD|元|円))?",
    re.IGNORECASE,
)

_CARD_SUFFIX_PREFIX_RE = re.compile(
    r"(?i)(?:ending\s+in|ending|card(?:\s*(?:no\.?|number|#))?|acct|account|last\s*4|尾号|卡号)"
    r"\s*[*#xX×\-]*\s*$"
)
_MASKED_CARD_PREFIX_RE = re.compile(r"[*xX×]{2,}\s*$|\*\s*$")

_BALANCE_PREFIX_RE = re.compile(
    r"(?i)(?:\b(?:e-?wallet\s+balance|new\s+balance|balance|bal|avail(?:able)?|limit|"
    r"credit\s*limit|remaining|curr(?:ent)?\s*bal|baki(?:\s+semasa)?)\b"
    r"|(?:余额|可用(?:额度)?|额度|剩余))"
    r"(?:\s+(?:is|of|now|was|credit))*"
    r"\s*[:：\-]?\s*$"
)
_BALANCE_SUFFIX_RE = re.compile(
    r"(?i)^\s*(?:\b(?:balance|bal|avail(?:able)?|limit|remaining|baki)\b|(?:余额|可用|额度|剩余))"
)

_DATE_TIME_PREFIX_RE = re.compile(r"(?:\d[/-]\s*|\d:\s*)$")
_DATE_TIME_SUFFIX_RE = re.compile(r"^(?:\s*[/-]\d|\s*:\d|\s*[年月日时分])")

_NOISE_MERCHANT_LABELS = frozenset(
    {
        "touch 'n go ewallet",
        "touch n go ewallet",
        "tng ewallet",
        "duitnow qr",
        "duitnow",
        "payment successful",
        "payment method",
        "transaction id",
        "date/time",
        "ewallet balance",
    }
)

_MERCHANT_PATTERNS: tuple[re.Pattern[str], ...] = (
    # Real TNG eWallet notification: "GRAB MAKATI: RM24.76 has been deducted from your TNG eWallet."
    re.compile(
        r"(?i)(?:^|\n)\s*([A-Za-z0-9][^\n:]{1,60}?)\s*:\s*"
        r"(?:MYR|RM(?!B))\s*\d[\d,]*(?:\.\d+)?\s+has\s+been\s+deducted"
    ),
    # Multiline receipt OCR labels (e.g., TNG eWallet "Merchant\nZUS COFFEE" or "Paid to\n...")
    re.compile(
        r"(?i)(?:^|\n)\s*(?:merchant(?:\s+name)?|paid\s+to|pay\s+to|"
        r"transfer(?:red)?\s+to|recipient)\s*[:：]?\s*\n\s*([^\n.;!?]{2,80})"
    ),
    # Inline "Merchant: ..." / "Paid to: ..." / "Recipient: ..."
    re.compile(
        r"(?i)\b(?:merchant(?:\s+name)?|paid\s+to|pay\s+to|recipient)\s*[:：]\s*([^\n.,;!?]{2,60})"
    ),
    # "Payment of RM18.90 to MIXUE MALAYSIA was successful"
    re.compile(
        r"(?i)\bpayment\s+(?:of\s+)?(?:(?!\bpayment\b)[^\n!?]){0,80}?\bto\s+([^\n.,;!?]{2,60}?)"
        r"(?=\s+(?:was|is|on|for|using|with|via|successful)\b|[.,;!?\n]|$)"
    ),
    # "You have paid RM 14.20 to 99 SPEEDMART" / "paid RM210.00 for TNG DIGITAL REMITTANCE"
    re.compile(
        r"(?i)\bpaid\s+(?:(?!\bpaid\b)[^\n!?]){0,80}?\b(?:to|for)\s+([^\n.,;!?]{2,60}?)"
        r"(?=\s+(?:on|for|using|with|via|was)\b|[.,;!?\n]|$)"
    ),
    # "RM 8.50 deducted from your Touch 'n Go eWallet for TOLL - SPRINT"
    re.compile(
        r"(?i)\bdeducted\b[^\n!?]{0,80}?\bfor\s+([^\n.,;!?]{2,60}?)"
        r"(?=\s+(?:on|using|with|via)\b|[.,;!?\n]|$)"
    ),
    re.compile(
        r"(?i)(?:\bat|(?<!\w)@)\s+([^\n.,;!?]{2,60}?)"
        r"(?=\s+(?:on|for|using|with|via|dated)\b|[.,;!?\n]|$)"
    ),
    re.compile(r"(?i)\bmerchant\s+([^\n.,;]{2,60})"),
    re.compile(r"在([^\s，。,]{2,40}?)(?:消费|支出|付款)"),
    re.compile(r"(?:商户|商家)[:：\s]+([^\n.,;，。]{2,40})"),
)

_ISO_IN_TEXT_RE = re.compile(
    r"(?i)\b(MYR|USD|CAD|EUR|GBP|CNY|JPY|AUD|SGD|HKD)\b"
)
_RM_IN_TEXT_RE = re.compile(r"(?i)(?<![A-Za-z])RM(?![A-Za-z])")


class UnparseableAmountError(Exception):
    """Raised when no positive transaction amount can be extracted from raw_text."""


@dataclass(frozen=True)
class ParsedExpense:
    """Normalized expense fields ready for persistence."""

    amount_cents: int
    currency: str
    merchant: str
    parse_status: str


def normalize_blank(value: str | None) -> str | None:
    """Trim string and coerce empty/whitespace-only values to None."""
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


def format_cents(cents: int) -> str:
    """Format integer minor units (minor-unit=2) as fixed two-decimal string."""
    value = (Decimal(cents) / Decimal(100)).quantize(_CENT_QUANT, rounding=ROUND_HALF_UP)
    return f"{value:.2f}"


def parse_amount_to_cents(
    value: Decimal | int | float | str,
    *,
    allow_zero: bool = False,
) -> int:
    """Parse numeric or currency-formatted amount into integer minor-unit=2 cents."""
    if isinstance(value, bool):
        raise ValueError("Amount cannot be a boolean.")

    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Amount must not be empty.")
        lowered = cleaned.lower()
        if lowered in {
            "nan",
            "+nan",
            "-nan",
            "inf",
            "+inf",
            "-inf",
            "infinity",
            "+infinity",
            "-infinity",
        }:
            raise ValueError("Amount must be a finite number.")

        # Strip at most one leading/trailing currency tag if present
        cleaned = _EXPLICIT_AMOUNT_PREFIX_RE.sub("", cleaned, count=1).strip()
        cleaned = _EXPLICIT_AMOUNT_SUFFIX_RE.sub("", cleaned, count=1).strip()

        if not _EXPLICIT_NUMBER_RE.match(cleaned):
            raise ValueError("Amount is not a valid numeric value.")

        num_str = cleaned.replace(",", "")
        try:
            dec = Decimal(num_str)
        except InvalidOperation as exc:
            raise ValueError("Amount is not a valid decimal number.") from exc
    elif isinstance(value, Decimal):
        dec = value
    elif isinstance(value, int):
        dec = Decimal(value)
    elif isinstance(value, float):
        dec = Decimal(str(value))
    else:
        raise ValueError("Unsupported amount type.")

    if not dec.is_finite():
        raise ValueError("Amount must be a finite number.")

    if allow_zero:
        if dec < 0:
            raise ValueError("Amount must be zero or greater.")
    else:
        if dec <= 0:
            raise ValueError("Amount must be greater than zero.")

    if dec > Decimal("10000001"):
        raise ValueError("Amount exceeds allowed bounds.")

    try:
        quantized = dec.quantize(_CENT_QUANT, rounding=ROUND_HALF_UP)
    except InvalidOperation as exc:
        raise ValueError("Amount exceeds decimal precision bounds.") from exc
    cents = int(quantized * 100)

    if allow_zero:
        if cents < 0 or cents > MAX_AMOUNT_CENTS:
            raise ValueError("Amount exceeds allowed bounds.")
    else:
        if cents <= 0 or cents > MAX_AMOUNT_CENTS:
            raise ValueError("Amount must be > 0 and <= 10,000,000.00.")

    return cents


def _currency_from_token(token: str | None, *, text: str, default_currency: str) -> str | None:
    if not token:
        return None
    upper = token.strip().upper()
    if upper in {"RM", "MYR"}:
        return "MYR"
    if upper in {"CA$", "CAD"}:
        return "CAD"
    if upper in {"AU$", "AUD"}:
        return "AUD"
    if upper in {"HK$", "HKD"}:
        return "HKD"
    if upper in {"S$", "SGD"}:
        return "SGD"
    if upper in {"US$", "USD"}:
        return "USD"
    if upper in {"€", "EUR"}:
        return "EUR"
    if upper in {"£", "GBP"}:
        return "GBP"
    if upper in {"RMB", "￥", "CNY", "人民币", "元"}:
        return "CNY"
    if upper in {"JPY", "円"}:
        return "JPY"
    if upper == "¥":
        if "JPY" in text.upper() or "円" in text:
            return "JPY"
        return "CNY"
    if upper == "$":
        return default_currency if default_currency in _DOLLAR_CURRENCIES else "USD"
    if upper in SUPPORTED_CURRENCIES:
        return upper
    return None


def detect_currency(raw_text: str, default_currency: str = "MYR") -> str:
    """Detect ISO-4217 currency code from raw_text or return default_currency."""
    text_upper = raw_text.upper()

    for prefix, code in (
        ("CA$", "CAD"),
        ("AU$", "AUD"),
        ("HK$", "HKD"),
        ("S$", "SGD"),
        ("US$", "USD"),
    ):
        if prefix in text_upper:
            return code

    iso_match = _ISO_IN_TEXT_RE.search(raw_text)
    if iso_match:
        return iso_match.group(1).upper()

    if _RM_IN_TEXT_RE.search(raw_text):
        return "MYR"

    if "€" in raw_text:
        return "EUR"
    if "£" in raw_text:
        return "GBP"
    if "RMB" in text_upper or "￥" in raw_text or "人民币" in raw_text:
        return "CNY"
    if "¥" in raw_text:
        if "JPY" in text_upper or "円" in raw_text:
            return "JPY"
        return "CNY"
    if "円" in raw_text:
        return "JPY"
    if "$" in raw_text:
        return default_currency if default_currency in _DOLLAR_CURRENCIES else "USD"

    return default_currency


def _extract_amount_and_tag(raw_text: str) -> tuple[int, str | None]:
    """Extract the most likely positive transaction amount from SMS/notification text."""
    matches = list(_SMS_CANDIDATE_RE.finditer(raw_text))
    if not matches:
        raise UnparseableAmountError("No transaction amount found in raw_text.")

    candidates: list[tuple[int, int, int, str | None]] = []

    for idx, match in enumerate(matches):
        num_start = match.start("number")
        num_end = match.end("number")
        match_start = match.start()
        match_end = match.end()

        # Skip if glued directly to ASCII letters or dots (e.g., "v2.0" or "USD18.50abc")
        if num_start > 0 and raw_text[num_start - 1] == "." and not match.group("prefix"):
            continue
        if num_start > 0 and raw_text[num_start - 1].isalpha() and not match.group("prefix"):
            continue
        if (
            match_end < len(raw_text)
            and raw_text[match_end].isalpha()
            and not match.group("suffix")
        ):
            continue

        prefix = match.group("prefix")
        suffix = match.group("suffix")
        has_currency_tag = bool(prefix or suffix)
        num_raw = match.group("number")

        # Determine clause boundaries (do not cross previous/next match or sentence breaks)
        prev_limit = matches[idx - 1].end() if idx > 0 else 0
        next_limit = matches[idx + 1].start() if idx + 1 < len(matches) else len(raw_text)

        clause_before = raw_text[prev_limit:match_start]
        for sep in (". ", ";", "\n", "。"):
            pos = clause_before.rfind(sep)
            if pos != -1:
                clause_before = clause_before[pos + len(sep) :]

        clause_after = raw_text[match_end:next_limit]
        for sep in (". ", ";", "\n", "。"):
            pos = clause_after.find(sep)
            if pos != -1:
                clause_after = clause_after[:pos]

        # Skip dates/times/phone fragments when untagged
        immediate_before = raw_text[max(0, num_start - 3) : num_start]
        immediate_after = raw_text[num_end : min(len(raw_text), num_end + 3)]
        if not has_currency_tag:
            if _DATE_TIME_PREFIX_RE.search(immediate_before) or _DATE_TIME_SUFFIX_RE.search(
                immediate_after
            ):
                continue

        # Skip card suffix numbers (e.g., "ending in 1234", "card *1234", "xx1234", "尾号1234")
        raw_before_num = raw_text[prev_limit:num_start]
        if not has_currency_tag and (
            _CARD_SUFFIX_PREFIX_RE.search(raw_before_num)
            or _MASKED_CARD_PREFIX_RE.search(raw_before_num)
        ):
            continue

        # Skip balance / limit numbers
        if _BALANCE_PREFIX_RE.search(clause_before) or _BALANCE_SUFFIX_RE.search(clause_after):
            continue

        try:
            cents = parse_amount_to_cents(num_raw)
        except ValueError:
            continue

        # Priority: 0 = currency-tagged, 1 = decimal untagged, 2 = integer untagged
        if has_currency_tag:
            tier = 0
        elif "." in num_raw:
            tier = 1
        else:
            tier = 2

        tag = prefix or suffix
        candidates.append((tier, idx, cents, tag))

    if not candidates:
        raise UnparseableAmountError(
            "Could not extract a positive transaction amount from raw_text."
        )

    candidates.sort(key=lambda item: (item[0], item[1]))
    _, _, best_cents, best_tag = candidates[0]
    return best_cents, best_tag


def extract_merchant(raw_text: str) -> str:
    """Extract merchant name using ordered deterministic patterns, else Unknown Merchant."""
    for pattern in _MERCHANT_PATTERNS:
        for match in pattern.finditer(raw_text):
            candidate = match.group(1).strip(" \t\r\n.,;:-")
            if len(candidate) >= 2 and candidate.lower() not in _NOISE_MERCHANT_LABELS:
                return candidate[:200]
    return "Unknown Merchant"


def parse_expense_inputs(
    *,
    raw_text: str | None,
    amount_cents: int | None = None,
    currency: str | None = None,
    merchant: str | None = None,
    default_currency: str = "MYR",
) -> ParsedExpense:
    """Resolve amount_cents, currency, merchant, and parse_status deterministically."""
    clean_raw = normalize_blank(raw_text)
    clean_currency = normalize_blank(currency)
    clean_merchant = normalize_blank(merchant)
    normalized_default_currency = default_currency.strip().upper() or "MYR"
    if normalized_default_currency == "RM":
        normalized_default_currency = "MYR"

    had_structured_amount = amount_cents is not None
    had_structured_merchant = clean_merchant is not None

    extracted_tag: str | None = None
    if amount_cents is not None:
        resolved_cents = amount_cents
    else:
        if clean_raw is None:
            raise UnparseableAmountError("No amount or raw_text provided.")
        resolved_cents, extracted_tag = _extract_amount_and_tag(clean_raw)

    if clean_currency is not None:
        resolved_currency = clean_currency.upper()
    elif clean_raw is not None:
        tag_currency = _currency_from_token(
            extracted_tag, text=clean_raw, default_currency=normalized_default_currency
        )
        resolved_currency = tag_currency or detect_currency(
            clean_raw, default_currency=normalized_default_currency
        )
    else:
        resolved_currency = normalized_default_currency

    if clean_merchant is not None:
        resolved_merchant = clean_merchant[:200]
    elif clean_raw is not None:
        resolved_merchant = extract_merchant(clean_raw)
    else:
        resolved_merchant = "Unknown Merchant"

    if not had_structured_merchant and resolved_merchant == "Unknown Merchant":
        parse_status = "needs_review"
    elif had_structured_amount and had_structured_merchant:
        parse_status = "structured"
    else:
        parse_status = "parsed"

    return ParsedExpense(
        amount_cents=resolved_cents,
        currency=resolved_currency,
        merchant=resolved_merchant,
        parse_status=parse_status,
    )
