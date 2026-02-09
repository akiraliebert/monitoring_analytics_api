"""Integration test fixtures.

Container fixtures (timescaledb_container, redis_container) and shared
fixtures (app, db_session, redis_client) are defined in tests/conftest.py
at session/function scope.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session as SASession

from app.extensions import db

if TYPE_CHECKING:
    from collections.abc import Generator

    from flask import Flask
    from sqlalchemy.orm import Session


@pytest.fixture()
def committed_session(app: Flask) -> Generator[Session, None, None]:
    """Provide a session that commits data — required for continuous aggregate queries.

    Unlike the regular ``db_session`` (which rolls back), this fixture commits
    inserted data so that ``CALL refresh_continuous_aggregate(...)`` can see it.
    Cleans up by deleting all data and refreshing aggregates in teardown.
    """
    with app.app_context():
        connection = db.engine.connect()
        session = SASession(bind=connection)

        yield session

        session.close()
        connection.close()

        # Cleanup: delete committed data and clear aggregates
        cleanup_conn = db.engine.connect().execution_options(
            isolation_level="AUTOCOMMIT"
        )
        try:
            cleanup_conn.execute(text("DELETE FROM metric_events"))
            cleanup_conn.execute(text("DELETE FROM custom_metrics"))
            for view in ("metrics_1m", "metrics_1h", "metrics_1d"):
                cleanup_conn.execute(
                    text(
                        f"CALL refresh_continuous_aggregate('{view}',"
                        " '2020-01-01'::timestamptz, '2030-01-01'::timestamptz)"
                    )
                )
        finally:
            cleanup_conn.close()
