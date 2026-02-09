from __future__ import annotations

from unittest.mock import patch

import pytest
from flask import Flask

from app.middleware.rate_limiter import parse_rate_limit, rate_limit


class TestParseRateLimit:
    def test_per_minute(self) -> None:
        assert parse_rate_limit("100/minute") == (100, 60)

    def test_per_second(self) -> None:
        assert parse_rate_limit("10/second") == (10, 1)

    def test_per_hour(self) -> None:
        assert parse_rate_limit("5000/hour") == (5000, 3600)

    def test_invalid_format_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Invalid rate limit format"):
            parse_rate_limit("bad-format")

    def test_unsupported_unit_raises_value_error(self) -> None:
        with pytest.raises(ValueError, match="Invalid rate limit format"):
            parse_rate_limit("100/day")

    def test_zero_tokens(self) -> None:
        assert parse_rate_limit("0/minute") == (0, 60)


class TestRateLimitDecorator:
    @patch("app.middleware.rate_limiter.CacheRepository")
    def test_allowed_request_passes_through(self, mock_repo_cls, client):  # noqa: ANN001
        mock_repo_cls.return_value.check_rate_limit.return_value = (True, 99, 0)

        app: Flask = client.application

        @app.route("/_test/rl_allowed")
        @rate_limit("100/minute")
        def _view():  # type: ignore[no-untyped-def]
            return "ok"

        resp = client.get("/_test/rl_allowed")

        assert resp.status_code == 200
        assert resp.data == b"ok"

    @patch("app.middleware.rate_limiter.CacheRepository")
    def test_denied_request_returns_429(self, mock_repo_cls, client):  # noqa: ANN001
        mock_repo_cls.return_value.check_rate_limit.return_value = (False, 0, 30)

        app: Flask = client.application

        @app.route("/_test/rl_denied")
        @rate_limit("100/minute")
        def _view():  # type: ignore[no-untyped-def]
            return "should not reach"

        resp = client.get("/_test/rl_denied")

        assert resp.status_code == 429
        data = resp.get_json()
        assert data["error"]["code"] == "RATE_LIMITED"
        assert resp.headers["Retry-After"] == "30"

    @patch("app.middleware.rate_limiter.CacheRepository")
    def test_response_headers_on_allowed(self, mock_repo_cls, client):  # noqa: ANN001
        mock_repo_cls.return_value.check_rate_limit.return_value = (True, 42, 0)

        app: Flask = client.application

        @app.route("/_test/rl_headers")
        @rate_limit("100/minute")
        def _view():  # type: ignore[no-untyped-def]
            return "ok"

        resp = client.get("/_test/rl_headers")

        assert resp.headers["X-RateLimit-Limit"] == "100"
        assert resp.headers["X-RateLimit-Remaining"] == "42"
        assert resp.headers["X-RateLimit-Reset"] == "0"

    @patch("app.middleware.rate_limiter.CacheRepository")
    def test_response_headers_on_denied(self, mock_repo_cls, client):  # noqa: ANN001
        mock_repo_cls.return_value.check_rate_limit.return_value = (False, 0, 5)

        app: Flask = client.application

        @app.route("/_test/rl_headers_denied")
        @rate_limit("50/second")
        def _view():  # type: ignore[no-untyped-def]
            return "nope"

        resp = client.get("/_test/rl_headers_denied")

        assert resp.headers["X-RateLimit-Limit"] == "50"
        assert resp.headers["X-RateLimit-Remaining"] == "0"
        assert resp.headers["X-RateLimit-Reset"] == "5"

    @patch("app.middleware.rate_limiter.CacheRepository")
    def test_uses_config_default_when_no_limit_specified(
        self, mock_repo_cls, client  # noqa: ANN001
    ) -> None:
        mock_repo = mock_repo_cls.return_value
        mock_repo.check_rate_limit.return_value = (True, 9999, 0)

        app: Flask = client.application

        @app.route("/_test/rl_default")
        @rate_limit()
        def _view():  # type: ignore[no-untyped-def]
            return "ok"

        client.get("/_test/rl_default")

        # TestingConfig.RATE_LIMIT_DEFAULT = "10000/minute"
        call_kwargs = mock_repo.check_rate_limit.call_args.kwargs
        assert call_kwargs["max_tokens"] == 10000
        assert call_kwargs["refill_interval"] == 60

    @patch("app.middleware.rate_limiter.CacheRepository")
    def test_custom_per_endpoint_limit(self, mock_repo_cls, client):  # noqa: ANN001
        mock_repo = mock_repo_cls.return_value
        mock_repo.check_rate_limit.return_value = (True, 4, 0)

        app: Flask = client.application

        @app.route("/_test/rl_custom")
        @rate_limit("5/second")
        def _view():  # type: ignore[no-untyped-def]
            return "ok"

        client.get("/_test/rl_custom")

        call_kwargs = mock_repo.check_rate_limit.call_args.kwargs
        assert call_kwargs["max_tokens"] == 5
        assert call_kwargs["refill_rate"] == 5
        assert call_kwargs["refill_interval"] == 1

    @patch("app.middleware.rate_limiter.CacheRepository")
    def test_key_contains_identity_and_endpoint(self, mock_repo_cls, client):  # noqa: ANN001
        mock_repo = mock_repo_cls.return_value
        mock_repo.check_rate_limit.return_value = (True, 99, 0)

        app: Flask = client.application

        @app.route("/_test/rl_key")
        @rate_limit("100/minute")
        def _view():  # type: ignore[no-untyped-def]
            return "ok"

        client.get("/_test/rl_key")

        key = mock_repo.check_rate_limit.call_args.kwargs["key"]
        assert key.startswith("ratelimit:")
        assert ":" in key[len("ratelimit:"):]

    @patch("app.middleware.rate_limiter.CacheRepository")
    def test_redis_failure_fails_open(self, mock_repo_cls, client):  # noqa: ANN001
        mock_repo_cls.return_value.check_rate_limit.side_effect = ConnectionError("Redis down")

        app: Flask = client.application

        @app.route("/_test/rl_redis_down")
        @rate_limit("100/minute")
        def _view():  # type: ignore[no-untyped-def]
            return "ok"

        resp = client.get("/_test/rl_redis_down")

        assert resp.status_code == 200
        assert resp.data == b"ok"

    @patch("app.middleware.rate_limiter._get_request_identity", return_value="user-42")
    @patch("app.middleware.rate_limiter.CacheRepository")
    def test_identity_propagated_to_key(
        self, mock_repo_cls, _mock_identity, client  # noqa: ANN001
    ) -> None:
        mock_repo = mock_repo_cls.return_value
        mock_repo.check_rate_limit.return_value = (True, 99, 0)

        app: Flask = client.application

        @app.route("/_test/rl_identity")
        @rate_limit("100/minute")
        def _view():  # type: ignore[no-untyped-def]
            return "ok"

        client.get("/_test/rl_identity")

        key = mock_repo.check_rate_limit.call_args.kwargs["key"]
        assert "user-42" in key
