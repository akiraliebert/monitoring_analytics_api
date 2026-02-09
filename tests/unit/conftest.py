"""Unit test fixtures — lightweight app/client without Docker containers."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import pytest
from flask.testing import FlaskClient

from app import create_app
from app.config import TestingConfig

if TYPE_CHECKING:
    from flask import Flask


class AuthFlaskClient(FlaskClient):
    """FlaskClient subclass that injects a JWT ``Authorization`` header."""

    _auth_token: str = ""

    def open(self, *args: Any, **kwargs: Any) -> Any:  # type: ignore[override]
        if self._auth_token:
            headers = dict(kwargs.get("headers") or {})
            headers.setdefault("Authorization", f"Bearer {self._auth_token}")
            kwargs["headers"] = headers
        return super().open(*args, **kwargs)


@pytest.fixture()
def app() -> Flask:
    """Create a test Flask application (no containers required)."""
    return create_app(TestingConfig)


@pytest.fixture()
def client(app: Flask) -> FlaskClient:
    """Create an authenticated Flask test client (JWT auto-injected)."""
    app.test_client_class = AuthFlaskClient
    c = app.test_client()
    assert isinstance(c, AuthFlaskClient)
    with app.app_context():
        from flask_jwt_extended import create_access_token

        c._auth_token = create_access_token(
            identity="test_api_key_id",
            additional_claims={"rate_limit_tier": "default"},
        )
    return c


@pytest.fixture()
def raw_client(app: Flask) -> FlaskClient:
    """Create a plain Flask test client without JWT."""
    app.test_client_class = FlaskClient
    return app.test_client()
