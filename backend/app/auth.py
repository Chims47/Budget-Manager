"""Bearer token authentication (fail-closed) and sliding-window per-IP rate limiting."""

from __future__ import annotations

import hmac
import math
import threading
import time
from collections import deque

from fastapi import Depends, HTTPException, Request, status

from app.config import Settings, get_settings


class _SlidingWindowLimiter:
    """Thread-safe in-memory per-IP sliding-window rate limiter with bounded memory."""

    def __init__(self, window_seconds: float = 60.0, max_buckets: int = 10_000) -> None:
        self._window_seconds = window_seconds
        self._max_buckets = max_buckets
        self._lock = threading.Lock()
        self._buckets: dict[tuple[str, str], deque[float]] = {}

    def _prune_bucket(self, dq: deque[float], cutoff: float) -> None:
        while dq and dq[0] <= cutoff:
            dq.popleft()

    def _evict_if_needed(self, cutoff: float) -> None:
        if len(self._buckets) <= self._max_buckets:
            return
        stale_keys = [
            key
            for key, dq in self._buckets.items()
            if not dq or dq[-1] <= cutoff
        ]
        for key in stale_keys:
            del self._buckets[key]
        if len(self._buckets) > self._max_buckets:
            # Drop oldest buckets deterministically to prevent unbounded growth
            sorted_keys = sorted(
                self._buckets.keys(),
                key=lambda k: self._buckets[k][-1] if self._buckets[k] else 0.0,
            )
            excess = len(self._buckets) - self._max_buckets
            for key in sorted_keys[:excess]:
                del self._buckets[key]

    def _retry_after(self, dq: deque[float], now: float) -> int:
        if not dq:
            return 1
        remaining = self._window_seconds - (now - dq[0])
        return max(1, math.ceil(remaining))

    def is_blocked(self, bucket: str, key: str, limit: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self._window_seconds
        with self._lock:
            dq = self._buckets.get((bucket, key))
            if not dq:
                return False, 0
            self._prune_bucket(dq, cutoff)
            if not dq:
                del self._buckets[(bucket, key)]
                return False, 0
            if len(dq) >= limit:
                return True, self._retry_after(dq, now)
            return False, 0

    def record_failure(self, bucket: str, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self._window_seconds
        with self._lock:
            self._evict_if_needed(cutoff)
            dq = self._buckets.setdefault((bucket, key), deque())
            self._prune_bucket(dq, cutoff)
            dq.append(now)

    def record_and_check(self, bucket: str, key: str, limit: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - self._window_seconds
        with self._lock:
            self._evict_if_needed(cutoff)
            dq = self._buckets.setdefault((bucket, key), deque())
            self._prune_bucket(dq, cutoff)
            if len(dq) >= limit:
                return True, self._retry_after(dq, now)
            dq.append(now)
            return False, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


_rate_limiter = _SlidingWindowLimiter(window_seconds=60.0)


def reset_rate_limiter() -> None:
    """Clear all in-memory rate-limit counters (intended for tests)."""
    _rate_limiter.reset()


def _get_client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


def require_bearer_auth(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """Validate Authorization: Bearer <token> in constant time; fail closed if unconfigured."""
    if not settings.capture_bearer_token:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "code": "SERVICE_UNAVAILABLE",
                "message": "Server bearer token is not configured.",
                "details": [],
            },
        )

    client_ip = _get_client_ip(request)
    blocked, retry_after = _rate_limiter.is_blocked(
        "auth_fail", client_ip, settings.rate_limit_auth_fail_per_min
    )
    if blocked:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "RATE_LIMITED",
                "message": "Too many failed authentication attempts. Try again later.",
                "details": [],
            },
            headers={"Retry-After": str(retry_after)},
        )

    auth_header = request.headers.get("authorization", "")
    parts = auth_header.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        _rate_limiter.record_failure("auth_fail", client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "UNAUTHORIZED",
                "message": "Missing or invalid bearer token.",
                "details": [],
            },
            headers={"WWW-Authenticate": "Bearer"},
        )

    presented = parts[1].strip()
    if not presented or not hmac.compare_digest(
        presented.encode("utf-8"),
        settings.capture_bearer_token.encode("utf-8"),
    ):
        _rate_limiter.record_failure("auth_fail", client_ip)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "UNAUTHORIZED",
                "message": "Missing or invalid bearer token.",
                "details": [],
            },
            headers={"WWW-Authenticate": "Bearer"},
        )


def enforce_capture_rate_limit(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> None:
    """Enforce per-IP sliding-window rate limit on POST /api/v1/expenses/capture."""
    client_ip = _get_client_ip(request)
    blocked, retry_after = _rate_limiter.record_and_check(
        "capture", client_ip, settings.rate_limit_capture_per_min
    )
    if blocked:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={
                "code": "RATE_LIMITED",
                "message": "Capture rate limit exceeded. Try again later.",
                "details": [],
            },
            headers={"Retry-After": str(retry_after)},
        )
