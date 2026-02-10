from __future__ import annotations


class AppError(Exception):
    """Base application exception. All business errors inherit from this."""

    def __init__(self, message: str, code: str, status_code: int = 500) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


class ValidationError(AppError):
    """Invalid input data (400)."""

    def __init__(
        self,
        message: str,
        details: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__(message, "VALIDATION_ERROR", 400)
        self.details = details or []


class NotFoundError(AppError):
    """Resource not found (404)."""

    def __init__(self, resource: str, resource_id: str) -> None:
        super().__init__(f"{resource} '{resource_id}' not found", "NOT_FOUND", 404)
        self.resource = resource
        self.resource_id = resource_id


class ConflictError(AppError):
    """Resource conflict, e.g. duplicate name (409)."""

    def __init__(self, message: str) -> None:
        super().__init__(message, "CONFLICT", 409)


class RateLimitError(AppError):
    """Rate limit exceeded (429)."""

    def __init__(self, retry_after: int) -> None:
        super().__init__("Rate limit exceeded", "RATE_LIMITED", 429)
        self.retry_after = retry_after


class UnauthorizedError(AppError):
    """Missing or invalid authentication (401)."""

    def __init__(self, message: str = "Authentication required") -> None:
        super().__init__(message, "UNAUTHORIZED", 401)


class ForbiddenError(AppError):
    """Insufficient permissions (403)."""

    def __init__(self, message: str = "Insufficient permissions") -> None:
        super().__init__(message, "FORBIDDEN", 403)


class GoneError(AppError):
    """Resource expired or no longer available (410)."""

    def __init__(self, message: str) -> None:
        super().__init__(message, "GONE", 410)
