"""API test fixtures — cleanup between tests for data isolation."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from sqlalchemy import text

from app.extensions import db

if TYPE_CHECKING:
    from collections.abc import Generator

    from flask import Flask


@pytest.fixture(autouse=True)
def _cleanup_metrics(app: Flask) -> Generator[None, None, None]:
    """Delete ingested metrics and relational data after each test to ensure isolation."""
    yield
    with app.app_context():
        db.session.execute(text("DELETE FROM metric_events"))
        db.session.execute(text("DELETE FROM custom_metrics"))
        db.session.execute(text("DELETE FROM alert_history"))
        db.session.execute(text("DELETE FROM alert_rules"))
        db.session.execute(text("DELETE FROM widgets"))
        db.session.execute(text("DELETE FROM dashboards"))
        db.session.commit()
