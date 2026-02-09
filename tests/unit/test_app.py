from __future__ import annotations

from flask import Flask

from app.config import DevelopmentConfig, TestingConfig


class TestCreateApp:
    def test_app_is_created(self, app: Flask) -> None:
        assert app is not None
        assert isinstance(app, Flask)

    def test_testing_config_applied(self, app: Flask) -> None:
        assert app.config["TESTING"] is True
        assert app.config["SECRET_KEY"] == "testing-secret-key-at-least-32-bytes-long"

    def test_extensions_initialized(self, app: Flask) -> None:
        assert "sqlalchemy" in app.extensions
        assert "flask-jwt-extended" in app.extensions

    def test_development_config(self) -> None:
        from app import create_app

        app = create_app(DevelopmentConfig)
        assert app.config["DEBUG"] is True
        assert app.config["LOG_FORMAT"] == "text"

    def test_api_config_defaults(self, app: Flask) -> None:
        assert app.config["API_TITLE"] == "Monitoring & Analytics API"
        assert app.config["API_VERSION"] == "v1"
        assert app.config["OPENAPI_VERSION"] == "3.0.3"

    def test_different_configs_isolated(self) -> None:
        from app import create_app

        test_app = create_app(TestingConfig)
        dev_app = create_app(DevelopmentConfig)
        assert test_app.config["TESTING"] is True
        assert dev_app.config["TESTING"] is False
