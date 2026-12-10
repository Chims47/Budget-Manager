"""FastAPI application entrypoint, lifespan management, CORS, and error handlers."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import load_settings
from app.db.connection import close_pool
from app.db.migrate import run_migrations
from app.routes.budgets import router as budgets_router
from app.routes.expenses import router as expenses_router
from app.routes.health import router as health_router

logger = logging.getLogger(__name__)

_STATUS_CODE_MAP: dict[int, str] = {
    401: "UNAUTHORIZED",
    404: "NOT_FOUND",
    422: "VALIDATION_ERROR",
    429: "RATE_LIMITED",
    503: "SERVICE_UNAVAILABLE",
}


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Run idempotent DB migrations on startup and close the DB pool on shutdown."""
    settings = load_settings()
    if settings.database_url:
        try:
            run_migrations(settings.database_url)
        except Exception as exc:
            logger.error("Startup migration failed (%s)", type(exc).__name__)
            raise
    else:
        logger.warning("DATABASE_URL is not configured; skipping startup migrations.")

    try:
        yield
    finally:
        close_pool()


def _build_error_payload(
    code: str, message: str, details: list[Any] | None = None
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details if details is not None else [],
        }
    }


def create_app() -> FastAPI:
    """Construct and configure the FastAPI application."""
    settings = load_settings()
    app = FastAPI(
        title="Budget-Manager API",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Sanitize details so raw_text / sensitive inputs are never echoed back
        sanitized: list[dict[str, Any]] = []
        for err in exc.errors():
            sanitized.append(
                {
                    "loc": list(err.get("loc", [])),
                    "msg": str(err.get("msg", "Invalid value.")),
                    "type": str(err.get("type", "value_error")),
                }
            )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=_build_error_payload(
                code="VALIDATION_ERROR",
                message="Request validation failed.",
                details=sanitized,
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        _: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        if isinstance(exc.detail, dict) and "code" in exc.detail:
            payload = _build_error_payload(
                code=str(exc.detail["code"]),
                message=str(exc.detail.get("message", "Request failed.")),
                details=list(exc.detail.get("details", [])),
            )
        else:
            code = _STATUS_CODE_MAP.get(exc.status_code, "HTTP_ERROR")
            message = str(exc.detail) if exc.detail else "Request failed."
            payload = _build_error_payload(code=code, message=message, details=[])

        return JSONResponse(
            status_code=exc.status_code,
            content=payload,
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_: Request, exc: Exception) -> JSONResponse:
        # Log only the exception class name to avoid leaking raw_text or auth headers
        logger.error("Unhandled internal error (%s)", type(exc).__name__)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content=_build_error_payload(
                code="INTERNAL_ERROR",
                message="An unexpected internal error occurred.",
                details=[],
            ),
        )

    app.include_router(health_router)
    app.include_router(expenses_router)
    app.include_router(budgets_router)

    return app


app = create_app()
