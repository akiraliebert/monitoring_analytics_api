from __future__ import annotations

import functools
import re
from typing import TYPE_CHECKING, Any

import structlog
from flask import after_this_request, current_app, request

from app.common.exceptions import RateLimitError
from app.extensions import redis_client
from app.repositories.cache_repo import CacheRepository

if TYPE_CHECKING:
    from flask import Response

logger = structlog.stdlib.get_logger(__name__)

_RATE_LIMIT_RE = re.compile(r"^(\d+)/(second|minute|hour)$")

_INTERVAL_MAP: dict[str, int] = {
    "second": 1,
    "minute": 60,
    "hour": 3600,
}


def parse_rate_limit(limit: str) -> tuple[int, int]:
    """Parse a rate limit string like ``'100/minute'``.

    Returns:
        (max_tokens, interval_seconds)
    """
    match = _RATE_LIMIT_RE.match(limit)
    if not match:
        raise ValueError(
            f"Invalid rate limit format: {limit!r}. "
            "Expected '<number>/<second|minute|hour>'"
        )
    return int(match.group(1)), _INTERVAL_MAP[match.group(2)]


def _get_request_identity() -> str:
    """Extract request identity from JWT claims with IP-address fallback."""
    try:
        from flask_jwt_extended import get_jwt_identity

        identity = get_jwt_identity()
        if identity is not None:
            return str(identity)
    except Exception:  # noqa: BLE001
        pass
    return request.remote_addr or "unknown"


def rate_limit(limit: str | None = None) -> Any:
    """Decorator that enforces per-identity rate limiting on a Flask route.

    Args:
        limit: Rate limit string (e.g. ``'100/minute'``).  When *None* the
               value of ``RATE_LIMIT_DEFAULT`` from the app config is used.
    """

    def decorator(fn: Any) -> Any:
        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            actual_limit = limit or current_app.config["RATE_LIMIT_DEFAULT"]
            max_tokens, interval = parse_rate_limit(actual_limit)

            identity = _get_request_identity()
            endpoint = request.endpoint or request.path
            key = f"ratelimit:{identity}:{endpoint}"

            try:
                repo = CacheRepository(redis_client.client)
                allowed, remaining, retry_after = repo.check_rate_limit(
                    key=key,
                    max_tokens=max_tokens,
                    refill_rate=max_tokens,
                    refill_interval=interval,
                )
            except Exception:  # noqa: BLE001
                logger.warning(
                    "rate_limit_check_failed",
                    identity=identity,
                    endpoint=endpoint,
                    exc_info=True,
                )
                return fn(*args, **kwargs)

            @after_this_request
            def _set_headers(response: Response) -> Response:
                response.headers["X-RateLimit-Limit"] = str(max_tokens)
                response.headers["X-RateLimit-Remaining"] = str(remaining)
                response.headers["X-RateLimit-Reset"] = str(retry_after)
                return response

            if not allowed:
                raise RateLimitError(retry_after=retry_after)

            return fn(*args, **kwargs)

        return wrapper

    return decorator
