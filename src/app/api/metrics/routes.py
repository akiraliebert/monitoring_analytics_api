from __future__ import annotations

from typing import Any

from flask.views import MethodView
from flask_smorest import Blueprint

from app.api.metrics.schemas import (
    CustomMetricsBatchSchema,
    EventsBatchSchema,
    IngestionResponseSchema,
)
from app.extensions import db
from app.repositories.metrics_repo import MetricsRepository
from app.services.metrics_service import MetricsService

blp = Blueprint(
    "metrics",
    __name__,
    url_prefix="/api/v1/metrics",
    description="Metrics ingestion endpoints",
)


@blp.route("/events")
class MetricEventsResource(MethodView):
    @blp.arguments(EventsBatchSchema)
    @blp.response(202, IngestionResponseSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        """Submit a batch of metric events for ingestion."""
        repo = MetricsRepository(db.session)
        service = MetricsService(repo)
        result = service.process_events(data["events"])
        db.session.commit()
        return result


@blp.route("/custom")
class CustomMetricsResource(MethodView):
    @blp.arguments(CustomMetricsBatchSchema)
    @blp.response(202, IngestionResponseSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        """Submit a batch of custom metrics for ingestion."""
        repo = MetricsRepository(db.session)
        service = MetricsService(repo)
        result = service.process_custom_metrics(data["metrics"])
        db.session.commit()
        return result
