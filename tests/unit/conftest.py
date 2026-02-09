"""Unit test fixtures — lightweight app/client without Docker containers."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from app import create_app
from app.config import TestingConfig

if TYPE_CHECKING:
    from flask import Flask
    from flask.testing import FlaskClient


@pytest.fixture()
def app() -> Flask:
    """Create a test Flask application (no containers required)."""
    return create_app(TestingConfig)


@pytest.fixture()
def client(app: Flask) -> FlaskClient:
    """Create a Flask test client."""
    return app.test_client()
