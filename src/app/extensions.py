from __future__ import annotations

from typing import TYPE_CHECKING

import redis
from flask_jwt_extended import JWTManager
from flask_smorest import Api
from flask_sqlalchemy import SQLAlchemy

if TYPE_CHECKING:
    from flask import Flask


class RedisClient:
    """Thin wrapper around redis.Redis following the Flask extension init_app() pattern."""

    def __init__(self) -> None:
        self._client: redis.Redis | None = None  # type: ignore[type-arg]

    def init_app(self, app: Flask) -> None:
        self._client = redis.from_url(
            app.config["REDIS_URL"],
            decode_responses=True,
        )

    @property
    def client(self) -> redis.Redis:  # type: ignore[type-arg]
        if self._client is None:
            raise RuntimeError("RedisClient is not initialized. Call init_app() first.")
        return self._client


db = SQLAlchemy()
jwt = JWTManager()
api = Api()
redis_client = RedisClient()
