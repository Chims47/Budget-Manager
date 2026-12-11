"""Unit tests for deterministic SMS/shortcut parser and currency-amount normalization."""

from __future__ import annotations

from decimal import Decimal

import pytest

from app.services.parser import (
    UnparseableAmountError,
    format_cents,
    normalize_blank,
    parse_amount_to_cents,
    parse_expense_inputs,
)


def test_normalize_blank() -> None:
    assert normalize_blank(None) is None
    assert normalize_blank("") is None
    assert normalize_blank("   \t\n  ") is None
    assert normalize_blank("  Starbucks  ") == "Starbucks"


def test_parse_amount_to_cents_valid_formats() -> None:
    assert parse_amount_to_cents("18.50") == 1850
    assert parse_amount_to_cents("$18.50") == 1850
    assert parse_amount_to_cents("CA$1,234.56") == 123456
    assert parse_amount_to_cents("18.50 USD") == 1850
    assert parse_amount_to_cents("€24.90") == 2490
    assert parse_amount_to_cents("£12.00") == 1200
    assert parse_amount_to_cents("RMB 42.00") == 4200
    assert parse_amount_to_cents("¥128.50") == 12850
    assert parse_amount_to_cents("1000") == 100000  # uniform minor-unit=2
    assert parse_amount_to_cents(Decimal("12.345")) == 1235  # ROUND_HALF_UP
    assert parse_amount_to_cents(Decimal("0.005")) == 1
    assert parse_amount_to_cents(18.5) == 1850
    assert parse_amount_to_cents(0, allow_zero=True) == 0
    assert format_cents(123456) == "1234.56"
    assert format_cents(-500) == "-5.00"


@pytest.mark.parametrize(
    "bad_amount",
    [
        "",
        "   ",
        "NaN",
        "inf",
        "-Infinity",
        float("nan"),
        float("inf"),
        0,
        "0.00",
        "0.004",
        -5,
        "-$10.00",
        "10000000.01",
        "1,23.45",
        "abc",
        True,
    ],
)
def test_parse_amount_to_cents_rejects_invalid(bad_amount: object) -> None:
    with pytest.raises(ValueError):
        parse_amount_to_cents(bad_amount)  # type: ignore[arg-type]


def test_sms_multinumber_ignores_card_suffix_and_balance() -> None:
    parsed = parse_expense_inputs(
        raw_text=(
            "Your card ending in 1234 was charged $18.50 at Starbucks on 12/10/2026. "
            "Available balance: $1,200.00."
        )
    )
    assert parsed.amount_cents == 1850
    assert parsed.currency == "USD"
    assert parsed.merchant == "Starbucks"
    assert parsed.parse_status == "parsed"


def test_sms_multinumber_ignores_card_limit_and_masked_card() -> None:
    parsed = parse_expense_inputs(
        raw_text="Card xx9876: 42.75 USD spent at Trader Joe's. Credit limit is $5,000.00."
    )
    assert parsed.amount_cents == 4275
    assert parsed.currency == "USD"
    assert parsed.merchant == "Trader Joe's"
    assert parsed.parse_status == "parsed"


def test_sms_chinese_bank_alert() -> None:
    parsed = parse_expense_inputs(
        raw_text="您尾号1234的信用卡于12月10日消费人民币88.50元，商户：瑞幸咖啡，可用余额5000.00元。"
    )
    assert parsed.amount_cents == 8850
    assert parsed.currency == "CNY"
    assert parsed.merchant == "瑞幸咖啡"
    assert parsed.parse_status == "parsed"


def test_sms_chinese_zai_merchant_pattern() -> None:
    parsed = parse_expense_inputs(
        raw_text="您的银行卡尾号5678在星巴克消费￥36.00，当前余额12000.00元"
    )
    assert parsed.amount_cents == 3600
    assert parsed.currency == "CNY"
    assert parsed.merchant == "星巴克"
    assert parsed.parse_status == "parsed"


@pytest.mark.parametrize(
    ("raw_text", "expected_currency", "expected_cents"),
    [
        ("Spent CA$24.99 at Tim Hortons", "CAD", 2499),
        ("Paid AU$15.00 at Woolworths", "AUD", 1500),
        ("Charged HK$88.00 at Maxim's", "HKD", 8800),
        ("Spent S$12.30 at Toast Box", "SGD", 1230),
        ("Charged €24.90 at Pret A Manger", "EUR", 2490),
        ("Paid £9.50 at Boots", "GBP", 950),
        ("Spent ¥1200 JPY at Lawson", "JPY", 120000),
        ("Spent ¥58.00 at FamilyMart", "CNY", 5800),
        ("Paid $10.00 at Corner Cafe", "CAD", 1000),
    ],
)
def test_currency_detection_and_default_currency(
    raw_text: str, expected_currency: str, expected_cents: int
) -> None:
    parsed = parse_expense_inputs(raw_text=raw_text, default_currency="CAD")
    assert parsed.currency == expected_currency
    assert parsed.amount_cents == expected_cents


def test_merchant_patterns_and_needs_review_fallback() -> None:
    paid_to = parse_expense_inputs(raw_text="You paid $19.25 to Blue Bottle Coffee on 2026-12-10")
    assert paid_to.merchant == "Blue Bottle Coffee"
    assert paid_to.parse_status == "parsed"

    merchant_label = parse_expense_inputs(
        raw_text="Alert: $11.00 spent. Merchant: Whole Foods Market."
    )
    assert merchant_label.merchant == "Whole Foods Market"
    assert merchant_label.parse_status == "parsed"

    fallback = parse_expense_inputs(raw_text="Card 1234 charged $15.00.")
    assert fallback.amount_cents == 1500
    assert fallback.merchant == "Unknown Merchant"
    assert fallback.parse_status == "needs_review"


def test_structured_status() -> None:
    parsed = parse_expense_inputs(
        raw_text=None,
        amount_cents=2500,
        currency="usd",
        merchant="  Sweetgreen ",
    )
    assert parsed.amount_cents == 2500
    assert parsed.currency == "USD"
    assert parsed.merchant == "Sweetgreen"
    assert parsed.parse_status == "structured"


def test_at_symbol_unicode_emoji_and_huge_amounts() -> None:
    at_merchant = parse_expense_inputs(raw_text="Spent $18.50 @ Blue Bottle on 2026-12-10")
    assert at_merchant.merchant == "Blue Bottle"
    assert at_merchant.amount_cents == 1850

    unicode_merchant = parse_expense_inputs(raw_text="Charged €24.90 at Café René")
    assert unicode_merchant.merchant == "Café René"
    assert unicode_merchant.currency == "EUR"

    cjk_merchant = parse_expense_inputs(raw_text="Spent ¥1200 JPY at 東京カフェ")
    assert cjk_merchant.merchant == "東京カフェ"
    assert cjk_merchant.currency == "JPY"
    assert cjk_merchant.amount_cents == 120000

    emoji_merchant = parse_expense_inputs(raw_text="Spent $12.50 at ☕ Bean & Leaf")
    assert emoji_merchant.merchant == "☕ Bean & Leaf"

    with pytest.raises(ValueError):
        parse_amount_to_cents("123456789012345678901234567890.12")
    with pytest.raises(ValueError):
        parse_amount_to_cents(123456789012345678901234567890)


def test_unparseable_amount_raises() -> None:
    with pytest.raises(UnparseableAmountError):
        parse_expense_inputs(raw_text="Bank notice: Available balance is $500.00.")

    with pytest.raises(UnparseableAmountError):
        parse_expense_inputs(raw_text="Hello there, no numbers here")


def test_myr_and_rm_parsing_and_default_currency() -> None:
    assert parse_amount_to_cents("RM 28.50") == 2850
    assert parse_amount_to_cents("RM12.90") == 1290
    assert parse_amount_to_cents("45.00 MYR") == 4500

    # Default currency is MYR when untagged
    untagged = parse_expense_inputs(raw_text="Spent 18.50 at Village Park Nasi Lemak")
    assert untagged.amount_cents == 1850
    assert untagged.currency == "MYR"
    assert untagged.merchant == "Village Park Nasi Lemak"

    # Malaysian bank SMS formats with RM / MYR
    maybank = parse_expense_inputs(
        raw_text=(
            "Maybank Alert: RM28.50 charged at Zus Coffee on card ending in 4321. "
            "Avail bal RM 1,240.00."
        )
    )
    assert maybank.amount_cents == 2850
    assert maybank.currency == "MYR"
    assert maybank.merchant == "Zus Coffee"
    assert maybank.parse_status == "parsed"

    cimb = parse_expense_inputs(
        raw_text="CIMB: You paid MYR 64.90 to Jaya Grocer. Remaining balance MYR 900.00"
    )
    assert cimb.amount_cents == 6490
    assert cimb.currency == "MYR"
    assert cimb.merchant == "Jaya Grocer"

    # RMB must still resolve to CNY, not MYR
    rmb = parse_expense_inputs(raw_text="Spent RMB 42.00 at Luckin Coffee")
    assert rmb.amount_cents == 4200
    assert rmb.currency == "CNY"

    # Bare $ still resolves to USD when default_currency is MYR
    usd_sub = parse_expense_inputs(raw_text="Charged $20.00 at OpenAI")
    assert usd_sub.amount_cents == 2000
    assert usd_sub.currency == "USD"


def test_tng_ewallet_ocr_and_notification_formats() -> None:
    # 1. Multiline Touch 'n Go eWallet DuitNow QR OCR screenshot with -RM outflow & eWallet Balance
    tng_ocr_receipt = (
        "Payment Successful\n"
        "-RM 15.80\n"
        "Merchant\n"
        "ZUS COFFEE - SUBANG JAYA\n"
        "Payment Method\n"
        "Touch 'n Go eWallet\n"
        "eWallet Balance: RM 245.60\n"
        "Date/Time\n"
        "10/12/2026 14:22:10"
    )
    parsed_ocr = parse_expense_inputs(raw_text=tng_ocr_receipt)
    assert parsed_ocr.amount_cents == 1580
    assert parsed_ocr.currency == "MYR"
    assert parsed_ocr.merchant == "ZUS COFFEE - SUBANG JAYA"
    assert parsed_ocr.parse_status == "parsed"

    # 2. Multiline "Paid to" OCR screen
    tng_paid_to_ocr = (
        "Payment Successful\n"
        "RM 12.50\n"
        "Paid to\n"
        "NASI LEMAK VILLAGE PARK\n"
        "Baki Semasa: RM 88.40"
    )
    parsed_paid_to = parse_expense_inputs(raw_text=tng_paid_to_ocr)
    assert parsed_paid_to.amount_cents == 1250
    assert parsed_paid_to.currency == "MYR"
    assert parsed_paid_to.merchant == "NASI LEMAK VILLAGE PARK"
    assert parsed_paid_to.parse_status == "parsed"

    # 3. TnG push notification / email receipt phrasing
    tng_notif = parse_expense_inputs(
        raw_text="Payment of RM 18.90 to MIXUE MALAYSIA was successful. eWallet Balance: RM 110.10."
    )
    assert tng_notif.amount_cents == 1890
    assert tng_notif.currency == "MYR"
    assert tng_notif.merchant == "MIXUE MALAYSIA"
    assert tng_notif.parse_status == "parsed"

    # 4. TnG DuitNow QR notification
    tng_duitnow = parse_expense_inputs(
        raw_text="You have paid RM 14.20 to 99 SPEEDMART via DuitNow QR."
    )
    assert tng_duitnow.amount_cents == 1420
    assert tng_duitnow.currency == "MYR"
    assert tng_duitnow.merchant == "99 SPEEDMART"

    # 5. TnG Toll deduction notification
    tng_toll = parse_expense_inputs(
        raw_text="RM 8.50 deducted from your Touch 'n Go eWallet for TOLL - SPRINT on 10/12/2026."
    )
    assert tng_toll.amount_cents == 850
    assert tng_toll.currency == "MYR"
    assert tng_toll.merchant == "TOLL - SPRINT"

    # 6. Real TnG iOS notification: "You have paid RM210.00 for TNG DIGITAL REMITTANCE."
    tng_remit = parse_expense_inputs(
        raw_text="Payment\nYou have paid RM210.00 for TNG DIGITAL REMITTANCE."
    )
    assert tng_remit.amount_cents == 21000
    assert tng_remit.currency == "MYR"
    assert tng_remit.merchant == "TNG DIGITAL REMITTANCE"
    assert tng_remit.parse_status == "parsed"

    # 7. Real TnG iOS notification: "GRAB MAKATI: RM24.76 has been deducted from your TNG eWallet."
    tng_grab = parse_expense_inputs(
        raw_text=(
            "Payment To: GRAB...\n"
            "GRAB MAKATI: RM24.76 has been deducted from your TNG eWallet.\n"
            "Transaction Reference No. 356344380814214"
        )
    )
    assert tng_grab.amount_cents == 2476
    assert tng_grab.currency == "MYR"
    assert tng_grab.merchant == "GRAB MAKATI"
    assert tng_grab.parse_status == "parsed"
