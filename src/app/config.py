from __future__ import annotations

import os
from typing import Any, ClassVar


class Config:
    """Base configuration. All values read from env with sensible defaults."""

    DEBUG = False
    TESTING = False

    # Flask
    SECRET_KEY: str = os.environ.get("SECRET_KEY", "")

    # JWT
    JWT_SECRET_KEY: str = os.environ.get("JWT_SECRET_KEY", "")
    JWT_ACCESS_TOKEN_EXPIRES: int = int(os.environ.get("JWT_ACCESS_TOKEN_EXPIRES", "3600"))

    # Database (TimescaleDB)
    SQLALCHEMY_DATABASE_URI: str = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://monitoring_user:monitoring_pass@timescaledb:5432/monitoring",
    )
    SQLALCHEMY_ENGINE_OPTIONS: ClassVar[dict[str, Any]] = {
        "pool_size": int(os.environ.get("DATABASE_POOL_SIZE", "10")),
        "max_overflow": int(os.environ.get("DATABASE_MAX_OVERFLOW", "20")),
    }

    # Redis
    REDIS_URL: str = os.environ.get("REDIS_URL", "redis://redis:6379/0")

    # Celery
    CELERY_BROKER_URL: str = os.environ.get("CELERY_BROKER_URL", "redis://redis:6379/1")
    CELERY_RESULT_BACKEND: str = os.environ.get("CELERY_RESULT_BACKEND", "redis://redis:6379/2")
    CELERY_WORKER_CONCURRENCY: int = int(os.environ.get("CELERY_WORKER_CONCURRENCY", "4"))

    # Rate limiting
    RATE_LIMIT_DEFAULT: str = os.environ.get("RATE_LIMIT_DEFAULT", "100/minute")
    RATE_LIMIT_INGESTION: str = os.environ.get("RATE_LIMIT_INGESTION", "1000/minute")
    RATE_LIMIT_ADMIN: str = os.environ.get("RATE_LIMIT_ADMIN", "30/minute")

    # Logging
    LOG_LEVEL: str = os.environ.get("LOG_LEVEL", "INFO")
    LOG_FORMAT: str = os.environ.get("LOG_FORMAT", "json")

    # Export
    EXPORT_DIR: str = os.environ.get("EXPORT_DIR", "/tmp/exports")
    EXPORT_MAX_ROWS: int = int(os.environ.get("EXPORT_MAX_ROWS", "10000000"))
    EXPORT_TTL_HOURS: int = int(os.environ.get("EXPORT_TTL_HOURS", "24"))

    # Retention policies (days)
    RETENTION_RAW_DAYS: int = int(os.environ.get("RETENTION_RAW_DAYS", "7"))
    RETENTION_1M_DAYS: int = int(os.environ.get("RETENTION_1M_DAYS", "30"))
    RETENTION_1H_DAYS: int = int(os.environ.get("RETENTION_1H_DAYS", "365"))


class DevelopmentConfig(Config):
    DEBUG = True

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-not-for-production-32b")
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "dev-jwt-secret-not-for-production-32b")

    SQLALCHEMY_ENGINE_OPTIONS: ClassVar[dict[str, Any]] = {
        "pool_size": int(os.environ.get("DATABASE_POOL_SIZE", "5")),
        "max_overflow": int(os.environ.get("DATABASE_MAX_OVERFLOW", "20")),
    }

    CELERY_WORKER_CONCURRENCY = int(os.environ.get("CELERY_WORKER_CONCURRENCY", "2"))

    RATE_LIMIT_DEFAULT = os.environ.get("RATE_LIMIT_DEFAULT", "1000/minute")

    LOG_LEVEL = os.environ.get("LOG_LEVEL", "DEBUG")
    LOG_FORMAT = os.environ.get("LOG_FORMAT", "text")


class TestingConfig(Config):
    TESTING = True

    SECRET_KEY = "testing-secret-key-at-least-32-bytes-long"
    JWT_SECRET_KEY = "testing-jwt-secret-at-least-32-bytes-long"

    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL",
        "postgresql+psycopg://monitoring_user:monitoring_pass@localhost:5432/monitoring_test",
    )
    SQLALCHEMY_ENGINE_OPTIONS: ClassVar[dict[str, Any]] = {
        "pool_size": 2,
        "max_overflow": 0,
    }

    CELERY_TASK_ALWAYS_EAGER: bool = True

    RATE_LIMIT_DEFAULT = "10000/minute"
    RATE_LIMIT_INGESTION = "10000/minute"
    RATE_LIMIT_ADMIN = "10000/minute"

    LOG_LEVEL = "WARNING"
    LOG_FORMAT = "text"


_DEV_SECRETS = frozenset(
    {
        "dev-secret-key-not-for-production-32b",
        "dev-jwt-secret-not-for-production-32b",
        "testing-secret-key-at-least-32-bytes-long",
        "testing-jwt-secret-at-least-32-bytes-long",
    }
)


class ProductionConfig(Config):
    def __init__(self) -> None:
        if not self.SECRET_KEY:
            raise ValueError("SECRET_KEY environment variable is required in production")
        if not self.JWT_SECRET_KEY:
            raise ValueError("JWT_SECRET_KEY environment variable is required in production")
        if self.SECRET_KEY in _DEV_SECRETS:
            raise ValueError("SECRET_KEY must not use a dev/test value in production")
        if self.JWT_SECRET_KEY in _DEV_SECRETS:
            raise ValueError("JWT_SECRET_KEY must not use a dev/test value in production")


_configs: dict[str, type[Config]] = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}


def get_config() -> Config:
    """Return config instance based on FLASK_ENV environment variable."""
    env = os.environ.get("FLASK_ENV", "production")
    config_class = _configs.get(env, ProductionConfig)
    return config_class()
