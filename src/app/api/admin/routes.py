from __future__ import annotations

from typing import Any

from flask import current_app
from flask.views import MethodView
from flask_smorest import Blueprint

from app.api.admin.schemas import HealthResponseSchema, InternalMetricsResponseSchema
from app.extensions import db, redis_client
from app.services.health_service import HealthService
from app.tasks import celery

blp = Blueprint(
    "admin",
    __name__,
    url_prefix="/api/v1/admin",
    description="Admin endpoints: health checks and internal metrics",
)


def _build_service() -> HealthService:
    return HealthService(
        db_session=db.session,
        redis_client=redis_client.client,
        celery_app=celery,
        app_start_time=current_app.config["APP_START_TIME"],
    )


@blp.route("/health")
class HealthResource(MethodView):
    @blp.response(200, HealthResponseSchema)
    @blp.alt_response(503, schema=HealthResponseSchema)
    def get(self) -> tuple[dict[str, Any], int]:
        """Health check for all dependencies.

        Returns 200 when healthy, 503 when degraded.
        """
        service = _build_service()
        return service.check_health()


@blp.route("/metrics")
class InternalMetricsResource(MethodView):
    @blp.response(200, InternalMetricsResponseSchema)
    def get(self) -> dict[str, Any]:
        """Internal service metrics for monitoring."""
        service = _build_service()
        return service.get_internal_metrics()
