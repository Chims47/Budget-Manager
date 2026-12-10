"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_ALLOWED_NONLOCAL_SSLMODES = {"require", "verify-ca", "verify-full"}
_WEAK_SSLMODES = {"disable", "allow", "prefer"}


def enforce_sslmode(dsn: str) -> str:
    """Ensure non-localhost PostgreSQL DSNs enforce sslmode=require (or stronger).

    For localhost / 127.0.0.1 / ::1 DSNs, the DSN is returned unchanged.
    For non-localhost URL DSNs, missing sslmode is normalized to ``sslmode=require``
    and weak sslmodes (``disable``, ``allow``, ``prefer``) raise ``ValueError``.
    """
    cleaned = dsn.strip()
    if not cleaned:
        return ""

    if "://" in cleaned:
        parsed = urlsplit(cleaned)
        hostname = (parsed.hostname or "").strip("[]").lower()
        if not hostname or hostname in _LOCAL_HOSTS:
            return cleaned

        params = parse_qsl(parsed.query, keep_blank_values=True)
        param_map = {k.lower(): v for k, v in params}
        existing = param_map.get("sslmode", "").strip().lower()

        if existing in _WEAK_SSLMODES:
            raise ValueError(
                "Non-localhost DATABASE_URL must enforce SSL "
                "(sslmode=require, verify-ca, or verify-full)."
            )
        if existing in _ALLOWED_NONLOCAL_SSLMODES:
            return cleaned

        # Strip empty sslmode if present and append sslmode=require
        filtered = [(k, v) for k, v in params if k.lower() != "sslmode"]
        filtered.append(("sslmode", "require"))
        new_query = urlencode(filtered)
        return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, new_query, parsed.fragment))

    # Libpq keyword=value DSN fallback
    tokens = cleaned.split()
    kv: dict[str, str] = {}
    for token in tokens:
        if "=" in token:
            k, v = token.split("=", 1)
            kv[k.lower()] = v.strip("'\"")

    host = kv.get("host", "").strip("[]").lower()
    if not host or host in _LOCAL_HOSTS:
        return cleaned

    sslmode = kv.get("sslmode", "").lower()
    if sslmode in _WEAK_SSLMODES:
        raise ValueError(
            "Non-localhost DATABASE_URL must enforce SSL "
            "(sslmode=require, verify-ca, or verify-full)."
        )
    if sslmode in _ALLOWED_NONLOCAL_SSLMODES:
        return cleaned

    return f"{cleaned} sslmode=require"


def _parse_cors_origins(raw: str | None) -> list[str]:
    if not raw or not raw.strip():
        return ["http://localhost:5173", "http://127.0.0.1:5173"]
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def _parse_positive_int(raw: str | None, default: int, name: str) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be a positive integer.") from exc
    if value <= 0:
        raise ValueError(f"{name} must be greater than zero.")
    return value


def _parse_default_currency(raw: str | None) -> str:
    currency = (raw or "MYR").strip().upper()
    if currency == "RM":
        return "MYR"
    if len(currency) != 3 or not currency.isalpha():
        raise ValueError("DEFAULT_CURRENCY must be a 3-letter ISO-4217 code.")
    return currency


def _parse_default_timezone(raw: str | None) -> str:
    tz_name = (raw or "UTC").strip()
    try:
        ZoneInfo(tz_name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"DEFAULT_TIMEZONE is not a valid IANA timezone: {tz_name}") from exc
    return tz_name


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings for the Budget-Manager backend."""

    database_url: str
    capture_bearer_token: str
    cors_origins: list[str]
    default_currency: str
    default_timezone: str
    rate_limit_capture_per_min: int
    rate_limit_auth_fail_per_min: int


def load_settings() -> Settings:
    """Load and validate settings from ``os.environ``."""
    raw_db_url = os.environ.get("DATABASE_URL", "")
    database_url = enforce_sslmode(raw_db_url) if raw_db_url.strip() else ""
    capture_bearer_token = os.environ.get("CAPTURE_BEARER_TOKEN", "").strip()
    cors_origins = _parse_cors_origins(os.environ.get("CORS_ORIGINS"))
    default_currency = _parse_default_currency(os.environ.get("DEFAULT_CURRENCY"))
    default_timezone = _parse_default_timezone(os.environ.get("DEFAULT_TIMEZONE"))
    rate_limit_capture_per_min = _parse_positive_int(
        os.environ.get("RATE_LIMIT_CAPTURE_PER_MIN"), 60, "RATE_LIMIT_CAPTURE_PER_MIN"
    )
    rate_limit_auth_fail_per_min = _parse_positive_int(
        os.environ.get("RATE_LIMIT_AUTH_FAIL_PER_MIN"), 20, "RATE_LIMIT_AUTH_FAIL_PER_MIN"
    )

    return Settings(
        database_url=database_url,
        capture_bearer_token=capture_bearer_token,
        cors_origins=cors_origins,
        default_currency=default_currency,
        default_timezone=default_timezone,
        rate_limit_capture_per_min=rate_limit_capture_per_min,
        rate_limit_auth_fail_per_min=rate_limit_auth_fail_per_min,
    )


def get_settings() -> Settings:
    """Return current runtime settings from environment variables."""
    return load_settings()
