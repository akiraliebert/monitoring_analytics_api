from __future__ import annotations

import traceback
from typing import TYPE_CHECKING

import marshmallow
import structlog
from flask import jsonify
from werkzeug.exceptions import HTTPException

from app.common.exceptions import AppError, RateLimitError

if TYPE_CHECKING:
    from flask import Flask, Response

logger = structlog.stdlib.get_logger(__name__)


def _build_error_response(
    code: str,
    message: str,
    status_code: int,
    details: list[dict[str, str]] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[Response, int, dict[str, str]]:
    body: dict[str, object] = {
        "error": {
            "code": code,
            "message": message,
        },
    }
    if details:
        body["error"]["details"] = details  # type: ignore[index]
    return jsonify(body), status_code, headers or {}


def register_error_handlers(app: Flask) -> None:
    """Register global error handlers on the Flask application."""

    @app.errorhandler(AppError)
    def handle_app_error(exc: AppError) -> tuple[Response, int, dict[str, str]]:
        details: list[dict[str, str]] | None = None
        if hasattr(exc, "details") and exc.details:  # type: ignore[union-attr]
            details = exc.details  # type: ignore[union-attr]

        headers: dict[str, str] = {}
        if isinstance(exc, RateLimitError):
            headers["Retry-After"] = str(exc.retry_after)

        logger.warning(
            "app_error",
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
        )

        return _build_error_response(
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
            details=details,
            headers=headers,
        )

    @app.errorhandler(marshmallow.ValidationError)
    def handle_marshmallow_error(
        exc: marshmallow.ValidationError,
    ) -> tuple[Response, int, dict[str, str]]:
        details: list[dict[str, str]] = []
        for field, messages in exc.messages.items():
            if isinstance(messages, list):
                for msg in messages:
                    details.append({"field": str(field), "message": str(msg)})
            else:
                details.append({"field": str(field), "message": str(messages)})

        logger.warning("validation_error", details=details)

        return _build_error_response(
            code="VALIDATION_ERROR",
            message="Invalid input data",
            status_code=422,
            details=details,
        )

    @app.errorhandler(HTTPException)
    def handle_http_exception(
        exc: HTTPException,
    ) -> tuple[Response, int, dict[str, str]]:
        code_map: dict[int, str] = {
            400: "VALIDATION_ERROR",
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            405: "METHOD_NOT_ALLOWED",
            409: "CONFLICT",
            429: "RATE_LIMITED",
        }
        error_code = code_map.get(exc.code or 500, "INTERNAL_ERROR")
        status_code = exc.code or 500

        logger.warning(
            "http_error",
            code=error_code,
            status_code=status_code,
            message=exc.description,
        )

        return _build_error_response(
            code=error_code,
            message=str(exc.description) if exc.description else "An error occurred",
            status_code=status_code,
        )

    @app.errorhandler(Exception)
    def handle_unhandled_exception(
        exc: Exception,
    ) -> tuple[Response, int, dict[str, str]]:
        logger.error(
            "unhandled_exception",
            exc_type=type(exc).__name__,
            exc_message=str(exc),
            traceback=traceback.format_exc(),
        )

        message: str
        if app.debug:
            message = f"{type(exc).__name__}: {exc}"
        else:
            message = "An unexpected error occurred"

        return _build_error_response(
            code="INTERNAL_ERROR",
            message=message,
            status_code=500,
        )
