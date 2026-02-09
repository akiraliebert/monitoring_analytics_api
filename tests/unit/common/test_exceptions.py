from __future__ import annotations

import pytest

from app.common.exceptions import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    RateLimitError,
    UnauthorizedError,
    ValidationError,
)


class TestAppError:
    def test_base_attributes(self) -> None:
        err = AppError("something broke", "INTERNAL_ERROR", 500)
        assert err.message == "something broke"
        assert err.code == "INTERNAL_ERROR"
        assert err.status_code == 500

    def test_default_status_code(self) -> None:
        err = AppError("oops", "UNKNOWN")
        assert err.status_code == 500

    def test_inherits_from_exception(self) -> None:
        err = AppError("msg", "CODE")
        assert isinstance(err, Exception)
        assert str(err) == "msg"


class TestValidationError:
    def test_defaults(self) -> None:
        err = ValidationError("bad input")
        assert err.status_code == 400
        assert err.code == "VALIDATION_ERROR"
        assert err.message == "bad input"
        assert err.details == []

    def test_with_details(self) -> None:
        details = [{"field": "name", "message": "required"}]
        err = ValidationError("bad input", details=details)
        assert err.details == details

    def test_is_app_error(self) -> None:
        assert isinstance(ValidationError("x"), AppError)


class TestNotFoundError:
    def test_message_format(self) -> None:
        err = NotFoundError("Dashboard", "db_123")
        assert err.status_code == 404
        assert err.code == "NOT_FOUND"
        assert err.message == "Dashboard 'db_123' not found"
        assert err.resource == "Dashboard"
        assert err.resource_id == "db_123"

    def test_is_app_error(self) -> None:
        assert isinstance(NotFoundError("X", "1"), AppError)


class TestConflictError:
    def test_attributes(self) -> None:
        err = ConflictError("Dashboard name already exists")
        assert err.status_code == 409
        assert err.code == "CONFLICT"
        assert err.message == "Dashboard name already exists"

    def test_is_app_error(self) -> None:
        assert isinstance(ConflictError("dup"), AppError)


class TestRateLimitError:
    def test_attributes(self) -> None:
        err = RateLimitError(retry_after=30)
        assert err.status_code == 429
        assert err.code == "RATE_LIMITED"
        assert err.message == "Rate limit exceeded"
        assert err.retry_after == 30

    def test_is_app_error(self) -> None:
        assert isinstance(RateLimitError(10), AppError)


class TestUnauthorizedError:
    def test_default_message(self) -> None:
        err = UnauthorizedError()
        assert err.status_code == 401
        assert err.code == "UNAUTHORIZED"
        assert err.message == "Authentication required"

    def test_custom_message(self) -> None:
        err = UnauthorizedError("Token expired")
        assert err.message == "Token expired"

    def test_is_app_error(self) -> None:
        assert isinstance(UnauthorizedError(), AppError)


class TestForbiddenError:
    def test_default_message(self) -> None:
        err = ForbiddenError()
        assert err.status_code == 403
        assert err.code == "FORBIDDEN"
        assert err.message == "Insufficient permissions"

    def test_custom_message(self) -> None:
        err = ForbiddenError("Admin only")
        assert err.message == "Admin only"

    def test_is_app_error(self) -> None:
        assert isinstance(ForbiddenError(), AppError)


class TestExceptionsCanBeRaised:
    """Verify all exceptions work in try/except blocks."""

    @pytest.mark.parametrize(
        ("exc_factory", "expected_code"),
        [
            (lambda: ValidationError("x"), "VALIDATION_ERROR"),
            (lambda: NotFoundError("R", "1"), "NOT_FOUND"),
            (lambda: ConflictError("dup"), "CONFLICT"),
            (lambda: RateLimitError(5), "RATE_LIMITED"),
            (lambda: UnauthorizedError(), "UNAUTHORIZED"),
            (lambda: ForbiddenError(), "FORBIDDEN"),
        ],
    )
    def test_catch_as_app_error(
        self,
        exc_factory: object,
        expected_code: str,
    ) -> None:
        with pytest.raises(AppError) as exc_info:
            raise exc_factory()  # type: ignore[operator]
        assert exc_info.value.code == expected_code
