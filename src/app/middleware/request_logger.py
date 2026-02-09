from __future__ import annotations

import time
import uuid
from typing import TYPE_CHECKING

import structlog
from flask import g, request

if TYPE_CHECKING:
    from flask import Flask, Response

logger = structlog.stdlib.get_logger(__name__)


def register_request_logger(app: Flask) -> None:
    """Register before/after request hooks for request logging."""

    @app.before_request
    def _attach_request_id() -> None:
        g.request_id = uuid.uuid4().hex
        g.request_start = time.monotonic()
        structlog.contextvars.bind_contextvars(request_id=g.request_id)

    @app.after_request
    def _log_request(response: Response) -> Response:
        response.headers["X-Request-ID"] = g.get("request_id", "unknown")

        duration_ms = round(
            (time.monotonic() - g.get("request_start", time.monotonic())) * 1000,
            2,
        )

        logger.info(
            "request_completed",
            method=request.method,
            path=request.path,
            status=response.status_code,
            duration_ms=duration_ms,
        )

        structlog.contextvars.unbind_contextvars("request_id")
        return response
