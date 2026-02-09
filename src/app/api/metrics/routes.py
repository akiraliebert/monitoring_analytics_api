from __future__ import annotations

from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from app.api.metrics.schemas import (
    CustomMetricsBatchSchema,
    EventsBatchSchema,
    IngestionResponseSchema,
)
from app.middleware.rate_limiter import rate_limit
from app.services.metrics_service import MetricsService

blp = Blueprint(
    "metrics",
    __name__,
    url_prefix="/api/v1/metrics",
    description="Metrics ingestion endpoints",
)


@blp.route("/events")
class MetricEventsResource(MethodView):
    @jwt_required()
    @rate_limit(config_key="RATE_LIMIT_INGESTION")
    @blp.arguments(EventsBatchSchema)
    @blp.response(202, IngestionResponseSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        """Submit a batch of metric events for async ingestion."""
        service = MetricsService()
        return service.dispatch_events_async(data["events"])


@blp.route("/custom")
class CustomMetricsResource(MethodView):
    @jwt_required()
    @rate_limit(config_key="RATE_LIMIT_INGESTION")
    @blp.arguments(CustomMetricsBatchSchema)
    @blp.response(202, IngestionResponseSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        """Submit a batch of custom metrics for async ingestion."""
        service = MetricsService()
        return service.dispatch_custom_metrics_async(data["metrics"])
