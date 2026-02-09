from __future__ import annotations

import marshmallow
from flask import Flask

from app.common.exceptions import (
    AppError,
    ConflictError,
    ForbiddenError,
    NotFoundError,
    RateLimitError,
    UnauthorizedError,
    ValidationError,
)


class TestAppErrorHandling:
    def test_validation_error_returns_400(self, client):  # noqa: ANN001
        app: Flask = client.application

        @app.route("/_test/validation")
        def _raise_validation():  # type: ignore[no-untyped-def]
            raise ValidationError(
                "Invalid time range",
                details=[{"field": "start", "message": "Must be before end"}],
            )

        resp = client.get("/_test/validation")

        assert resp.status_code == 400
        data = resp.get_json()
        assert data["error"]["code"] == "VALIDATION_ERROR"
        assert data["error"]["message"] == "Invalid time range"
        assert data["error"]["details"] == [
            {"field": "start", "message": "Must be before end"},
        ]

    def test_not_found_error_returns_404(self, client):  # noqa: ANN001
        app: Flask = client.application

        @app.route("/_test/notfound")
        def _raise_not_found():  # type: ignore[no-untyped-def]
            raise NotFoundError("Dashboard", "db_123")

        resp = client.get("/_test/notfound")

        assert resp.status_code == 404
        data = resp.get_json()
        assert data["error"]["code"] == "NOT_FOUND"
        assert "db_123" in data["error"]["message"]

    def test_conflict_error_returns_409(self, client):  # noqa: ANN001
        app: Flask = client.application

        @app.route("/_test/conflict")
        def _raise_conflict():  # type: ignore[no-untyped-def]
            raise ConflictError("Dashboard name already exists")

        resp = client.get("/_test/conflict")

        assert resp.status_code == 409
        data = resp.get_json()
        assert data["error"]["code"] == "CONFLICT"

    def test_rate_limit_error_returns_429_with_retry_after(self, client):  # noqa: ANN001
        app: Flask = client.application

        @app.route("/_test/ratelimit")
        def _raise_rate_limit():  # type: ignore[no-untyped-def]
            raise RateLimitError(retry_after=30)

        resp = client.get("/_test/ratelimit")

        assert resp.status_code == 429
        data = resp.get_json()
        assert data["error"]["code"] == "RATE_LIMITED"
        assert resp.headers["Retry-After"] == "30"

    def test_unauthorized_error_returns_401(self, client):  # noqa: ANN001
        app: Flask = client.application

        @app.route("/_test/unauth")
        def _raise_unauthorized():  # type: ignore[no-untyped-def]
            raise UnauthorizedError()

        resp = client.get("/_test/unauth")

        assert resp.status_code == 401
        data = resp.get_json()
        assert data["error"]["code"] == "UNAUTHORIZED"

    def test_forbidden_error_returns_403(self, client):  # noqa: ANN001
        app: Flask = client.application

        @app.route("/_test/forbidden")
        def _raise_forbidden():  # type: ignore[no-untyped-def]
            raise ForbiddenError()

        resp = client.get("/_test/forbidden")

        assert resp.status_code == 403
        data = resp.get_json()
        assert data["error"]["code"] == "FORBIDDEN"

    def test_generic_app_error_returns_custom_status(self, client):  # noqa: ANN001
        app: Flask = client.application

        @app.route("/_test/generic")
        def _raise_generic():  # type: ignore[no-untyped-def]
            raise AppError("Something broke", "CUSTOM_CODE", 503)

        resp = client.get("/_test/generic")

        assert resp.status_code == 503
        data = resp.get_json()
        assert data["error"]["code"] == "CUSTOM_CODE"
        assert data["error"]["message"] == "Something broke"

    def test_validation_error_without_details(self, client):  # noqa: ANN001
        app: Flask = client.application

        @app.route("/_test/validation_no_details")
        def _raise_no_details():  # type: ignore[no-untyped-def]
            raise ValidationError("Bad data")

        resp = client.get("/_test/validation_no_details")

        assert resp.status_code == 400
        data = resp.get_json()
        assert "details" not in data["error"]


class TestMarshmallowErrorHandling:
    def test_marshmallow_validation_error_returns_422(self, client):  # noqa: ANN001
        app: Flask = client.application

        @app.route("/_test/marshmallow")
        def _raise_marshmallow():  # type: ignore[no-untyped-def]
            raise marshmallow.ValidationError(
                {"name": ["Missing data for required field."], "value": ["Not a valid number."]}
            )

        resp = client.get("/_test/marshmallow")

        assert resp.status_code == 422
        data = resp.get_json()
        assert data["error"]["code"] == "VALIDATION_ERROR"
        assert data["error"]["message"] == "Invalid input data"
        assert len(data["error"]["details"]) == 2

        fields = {d["field"] for d in data["error"]["details"]}
        assert fields == {"name", "value"}

    def test_marshmallow_single_field_error(self, client):  # noqa: ANN001
        app: Flask = client.application

        @app.route("/_test/marshmallow_single")
        def _raise_single():  # type: ignore[no-untyped-def]
            raise marshmallow.ValidationError({"email": ["Not a valid email address."]})

        resp = client.get("/_test/marshmallow_single")

        assert resp.status_code == 422
        data = resp.get_json()
        assert data["error"]["details"] == [
            {"field": "email", "message": "Not a valid email address."},
        ]


class TestUnhandledExceptionHandling:
    def test_unhandled_exception_returns_500(self, client):  # noqa: ANN001
        app: Flask = client.application

        @app.route("/_test/crash")
        def _crash():  # type: ignore[no-untyped-def]
            raise RuntimeError("unexpected failure")

        resp = client.get("/_test/crash")

        assert resp.status_code == 500
        data = resp.get_json()
        assert data["error"]["code"] == "INTERNAL_ERROR"

    def test_unhandled_exception_hides_details_in_production(self, client):  # noqa: ANN001
        app: Flask = client.application
        app.debug = False

        @app.route("/_test/crash_prod")
        def _crash_prod():  # type: ignore[no-untyped-def]
            raise RuntimeError("secret internal details")

        resp = client.get("/_test/crash_prod")

        data = resp.get_json()
        assert "secret internal details" not in data["error"]["message"]
        assert data["error"]["message"] == "An unexpected error occurred"

    def test_unhandled_exception_shows_details_in_debug(self, client):  # noqa: ANN001
        app: Flask = client.application
        app.debug = True

        @app.route("/_test/crash_debug")
        def _crash_debug():  # type: ignore[no-untyped-def]
            raise RuntimeError("debug info here")

        resp = client.get("/_test/crash_debug")

        data = resp.get_json()
        assert "debug info here" in data["error"]["message"]
        assert "RuntimeError" in data["error"]["message"]


class TestHttpExceptionHandling:
    def test_404_for_unknown_route(self, client):  # noqa: ANN001
        resp = client.get("/nonexistent/route")

        assert resp.status_code == 404
        data = resp.get_json()
        assert data["error"]["code"] == "NOT_FOUND"

    def test_405_method_not_allowed(self, client):  # noqa: ANN001
        app: Flask = client.application

        @app.route("/_test/get_only", methods=["GET"])
        def _get_only():  # type: ignore[no-untyped-def]
            return "ok"

        resp = client.post("/_test/get_only")

        assert resp.status_code == 405
        data = resp.get_json()
        assert data["error"]["code"] == "METHOD_NOT_ALLOWED"
