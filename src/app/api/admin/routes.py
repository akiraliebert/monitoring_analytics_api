from __future__ import annotations

from typing import Any

from flask import current_app
from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from app.api.admin.schemas import HealthResponseSchema, InternalMetricsResponseSchema
from app.middleware.rate_limiter import rate_limit
from app.services.health_service import HealthService

blp = Blueprint(
    "admin",
    __name__,
    url_prefix="/api/v1/admin",
    description="Admin endpoints: health checks and internal metrics",
)


@blp.route("/health")
class HealthResource(MethodView):
    @rate_limit(config_key="RATE_LIMIT_ADMIN")
    @blp.response(200, HealthResponseSchema)
    @blp.alt_response(503, schema=HealthResponseSchema)
    def get(self) -> tuple[dict[str, Any], int]:
        """Health check for all dependencies.

        Returns 200 when healthy, 503 when degraded.
        No authentication required.
        """
        service = HealthService.create(
            app_start_time=current_app.config["APP_START_TIME"],
            retention_raw_days=current_app.config["RETENTION_RAW_DAYS"],
        )
        return service.check_health()


@blp.route("/metrics")
class InternalMetricsResource(MethodView):
    @jwt_required()
    @rate_limit(config_key="RATE_LIMIT_ADMIN")
    @blp.response(200, InternalMetricsResponseSchema)
    def get(self) -> dict[str, Any]:
        """Internal service metrics for monitoring."""
        service = HealthService.create(
            app_start_time=current_app.config["APP_START_TIME"],
            retention_raw_days=current_app.config["RETENTION_RAW_DAYS"],
        )
        return service.get_internal_metrics()
