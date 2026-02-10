from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
import redis as redis_lib
from flask.testing import FlaskClient
from testcontainers.core.image import DockerImage
from testcontainers.postgres import PostgresContainer
from testcontainers.redis import RedisContainer

from app import create_app
from app.config import TestingConfig
from app.extensions import db

if TYPE_CHECKING:
    from collections.abc import Generator

    from flask import Flask
    from sqlalchemy.orm import Session

PROJECT_ROOT = Path(__file__).resolve().parent.parent


# ── Auth-aware test client ─────────────────────────────────────────────


class AuthFlaskClient(FlaskClient):
    """FlaskClient subclass that injects a JWT ``Authorization`` header.

    Every request gets a valid Bearer token unless the caller already
    provides its own ``Authorization`` header.
    """

    _auth_token: str = ""

    def open(self, *args: Any, **kwargs: Any) -> Any:  # type: ignore[override]
        if self._auth_token:
            headers = dict(kwargs.get("headers") or {})
            headers.setdefault("Authorization", f"Bearer {self._auth_token}")
            kwargs["headers"] = headers
        return super().open(*args, **kwargs)


def _make_auth_token(app: Any) -> str:
    with app.app_context():
        from flask_jwt_extended import create_access_token

        return create_access_token(  # type: ignore[no-any-return]
            identity="test_api_key_id",
            additional_claims={"rate_limit_tier": "default"},
        )


# ── Container fixtures (session scope — started once) ────────────────────


@pytest.fixture(scope="session")
def timescaledb_image() -> Generator[str, None, None]:
    """Build the custom TimescaleDB + toolkit image from docker/timescaledb/."""
    with DockerImage(
        path=str(PROJECT_ROOT / "docker" / "timescaledb"),
        tag="monitoring-timescaledb-test:latest",
        clean_up=False,
    ) as image:
        yield str(image)


@pytest.fixture(scope="session")
def timescaledb_container(
    timescaledb_image: str,
) -> Generator[PostgresContainer, None, None]:
    with PostgresContainer(
        image=timescaledb_image,
        username="monitoring_user",
        password="monitoring_pass",
        dbname="monitoring_test",
        driver="psycopg",
    ) as container:
        yield container


@pytest.fixture(scope="session")
def redis_container() -> Generator[RedisContainer, None, None]:
    with RedisContainer("redis:7.4-alpine") as container:
        yield container


# ── Application fixture (session scope) ──────────────────────────────────


@pytest.fixture(scope="session")
def app(
    timescaledb_container: PostgresContainer,
    redis_container: RedisContainer,
) -> Generator[Flask, None, None]:
    """Create a Flask test app connected to real test containers."""
    db_url = timescaledb_container.get_connection_url()
    redis_host = redis_container.get_container_host_ip()
    redis_port = redis_container.get_exposed_port(6379)
    redis_url = f"redis://{redis_host}:{redis_port}/0"

    celery_broker_url = f"redis://{redis_host}:{redis_port}/1"
    celery_result_url = f"redis://{redis_host}:{redis_port}/2"

    class _TestContainerConfig(TestingConfig):
        SQLALCHEMY_DATABASE_URI = db_url
        REDIS_URL = redis_url
        CELERY_BROKER_URL = celery_broker_url
        CELERY_RESULT_BACKEND = celery_result_url

    _app = create_app(_TestContainerConfig)

    try:
        # Apply alembic migrations through the app's engine
        with _app.app_context():
            _apply_migrations(db.engine)

        yield _app
    finally:
        # Dispose engine pool so pooled connections are closed before container stops
        with _app.app_context():
            db.engine.dispose()


def _apply_migrations(engine: object) -> None:
    """Run alembic upgrade head using the provided engine's connection."""
    from alembic import command
    from alembic.config import Config as AlembicConfig
    from sqlalchemy import text

    alembic_cfg = AlembicConfig(str(PROJECT_ROOT / "alembic.ini"))

    with engine.begin() as connection:  # type: ignore[union-attr]
        # Ensure the timescaledb extension exists before migrations create hypertables
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE"))
        alembic_cfg.attributes["connection"] = connection
        command.upgrade(alembic_cfg, "head")


# ── Per-test fixtures (function scope) ───────────────────────────────


@pytest.fixture()
def client(app: Flask) -> FlaskClient:
    """Create an authenticated Flask test client (JWT auto-injected)."""
    app.test_client_class = AuthFlaskClient
    c = app.test_client()
    assert isinstance(c, AuthFlaskClient)
    c._auth_token = _make_auth_token(app)
    return c


@pytest.fixture()
def raw_client(app: Flask) -> FlaskClient:
    """Create a plain Flask test client without JWT (for unauthenticated tests)."""
    app.test_client_class = FlaskClient
    return app.test_client()


@pytest.fixture()
def db_session(app: Flask) -> Generator[Session, None, None]:
    """Provide a transactional database session that rolls back after each test."""
    from sqlalchemy.orm import Session as SASession

    with app.app_context():
        connection = db.engine.connect()
        transaction = connection.begin()
        session = SASession(bind=connection, join_transaction_mode="create_savepoint")

        yield session

        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture()
def redis_client(
    redis_container: RedisContainer,
) -> Generator[redis_lib.Redis[str], None, None]:
    """Provide a Redis client connected to the test container; flushed after each test."""
    client: redis_lib.Redis[str] = redis_lib.Redis(
        host=redis_container.get_container_host_ip(),
        port=int(redis_container.get_exposed_port(6379)),
        db=0,
        decode_responses=True,
    )
    yield client
    client.flushdb()
