from __future__ import annotations

import logging
import sys
import time
from typing import Any

import structlog
from flask import Flask, jsonify

from app.api import register_blueprints
from app.config import Config, get_config
from app.extensions import api, db, jwt, redis_client
from app.middleware.error_handler import register_error_handlers
from app.middleware.request_logger import register_request_logger
from app.tasks import init_celery


def _configure_structlog(app: Flask) -> None:
    """Configure structlog based on app config (LOG_FORMAT, LOG_LEVEL)."""
    log_level = getattr(logging, app.config["LOG_LEVEL"].upper(), logging.INFO)
    use_json = app.config["LOG_FORMAT"] == "json"

    shared_processors: list[structlog.types.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]

    if use_json:
        renderer: structlog.types.Processor = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=sys.stderr.isatty())

    structlog.configure(
        processors=[
            *shared_processors,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            renderer,
        ],
        foreign_pre_chain=shared_processors,
    )

    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(formatter)
    root_logger.addHandler(handler)
    root_logger.setLevel(log_level)


def _build_jwt_error(code: str, message: str) -> tuple[Any, int]:
    return jsonify({"error": {"code": code, "message": message}}), 401


def _configure_jwt_callbacks(jwt_manager: Any) -> None:
    """Register JWT error callbacks that return the unified error format."""

    @jwt_manager.expired_token_loader
    def expired_token(jwt_header: Any, jwt_payload: Any) -> tuple[Any, int]:
        return _build_jwt_error("UNAUTHORIZED", "Token has expired")

    @jwt_manager.invalid_token_loader
    def invalid_token(error_string: str) -> tuple[Any, int]:
        return _build_jwt_error("UNAUTHORIZED", "Invalid token")

    @jwt_manager.unauthorized_loader
    def missing_token(error_string: str) -> tuple[Any, int]:
        return _build_jwt_error("UNAUTHORIZED", "Missing authorization token")

    @jwt_manager.revoked_token_loader
    def revoked_token(jwt_header: Any, jwt_payload: Any) -> tuple[Any, int]:
        return _build_jwt_error("UNAUTHORIZED", "Token has been revoked")


def create_app(config_class: type[Config] | None = None) -> Flask:
    """Application factory."""
    app = Flask(__name__)

    if config_class is None:
        app.config.from_object(get_config())
    else:
        app.config.from_object(config_class())

    # Flask-Smorest (OpenAPI) settings
    app.config.setdefault("API_TITLE", "Monitoring & Analytics API")
    app.config.setdefault("API_VERSION", "v1")
    app.config.setdefault("OPENAPI_VERSION", "3.0.3")

    # Track application start time for uptime calculation
    app.config.setdefault("APP_START_TIME", time.monotonic())

    # Extensions
    db.init_app(app)
    jwt.init_app(app)
    _configure_jwt_callbacks(jwt)
    api.init_app(app)
    redis_client.init_app(app)
    init_celery(app)

    # Logging
    _configure_structlog(app)

    # Middleware
    register_error_handlers(app)
    register_request_logger(app)

    # Blueprints
    register_blueprints(api)

    return app
