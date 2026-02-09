from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from app.api.analytics.schemas import (
    DashboardQuerySchema,
    DashboardResponseSchema,
    RealtimeQuerySchema,
    RealtimeResponseSchema,
    ReportQuerySchema,
    ReportResponseSchema,
)
from app.common.exceptions import ValidationError
from app.common.time_utils import VALID_TIMERANGES, parse_iso8601
from app.extensions import db, redis_client
from app.middleware.rate_limiter import rate_limit
from app.repositories.analytics_repo import AnalyticsRepository
from app.repositories.cache_repo import CacheRepository
from app.services.analytics_service import AnalyticsService

blp = Blueprint(
    "analytics",
    __name__,
    url_prefix="/api/v1/analytics",
    description="Analytics endpoints: dashboards, reports, realtime",
)


def _build_service() -> AnalyticsService:
    analytics_repo = AnalyticsRepository(db.session)
    cache_repo = CacheRepository(redis_client.client)
    return AnalyticsService(analytics_repo, cache_repo)


def _parse_metrics_filter(raw: str | None) -> list[str] | None:
    if not raw:
        return None
    return [m.strip() for m in raw.split(",") if m.strip()]


def _parse_tags_filter(raw: str | None) -> dict[str, str] | None:
    if not raw:
        return None
    tags: dict[str, str] = {}
    for pair in raw.split(","):
        pair = pair.strip()
        if ":" not in pair:
            raise ValidationError(
                f"Invalid tag filter format: '{pair}'",
                details=[{"field": "tags", "message": "Expected format: key:value,key:value"}],
            )
        key, value = pair.split(":", 1)
        tags[key.strip()] = value.strip()
    return tags or None


@blp.route("/dashboard/<timerange>")
class DashboardResource(MethodView):
    @jwt_required()
    @rate_limit()
    @blp.arguments(DashboardQuerySchema, location="query")
    @blp.response(200, DashboardResponseSchema)
    def get(self, query: dict[str, Any], timerange: str) -> dict[str, Any]:
        """Get aggregated dashboard data for a time range."""
        if timerange not in VALID_TIMERANGES:
            allowed = ", ".join(sorted(VALID_TIMERANGES))
            raise ValidationError(
                f"Invalid timerange: '{timerange}'",
                details=[{"field": "timerange", "message": f"Must be one of: {allowed}"}],
            )

        service = _build_service()
        return service.get_dashboard(
            timerange=timerange,
            metrics_filter=_parse_metrics_filter(query.get("metrics")),
            tags_filter=_parse_tags_filter(query.get("tags")),
            granularity=query.get("granularity"),
        )


@blp.route("/reports/<metric_type>")
class ReportsResource(MethodView):
    @jwt_required()
    @rate_limit()
    @blp.arguments(ReportQuerySchema, location="query")
    @blp.response(200, ReportResponseSchema)
    def get(self, query: dict[str, Any], metric_type: str) -> dict[str, Any]:
        """Get a detailed report for a specific metric type."""
        now = datetime.now(UTC)

        start_raw = query.get("start")
        end_raw = query.get("end")
        start = parse_iso8601(start_raw) if start_raw else now - timedelta(hours=24)
        end = parse_iso8601(end_raw) if end_raw else now

        service = _build_service()
        return service.get_report(
            metric_name=metric_type,
            start=start,
            end=end,
            group_by=query.get("group_by"),
            page=query["page"],
            per_page=query["per_page"],
        )


@blp.route("/realtime")
class RealtimeResource(MethodView):
    @jwt_required()
    @rate_limit()
    @blp.arguments(RealtimeQuerySchema, location="query")
    @blp.response(200, RealtimeResponseSchema)
    def get(self, query: dict[str, Any]) -> dict[str, Any]:
        """Get realtime metrics from the last 5 minutes."""
        service = _build_service()
        return service.get_realtime(
            metrics_filter=_parse_metrics_filter(query.get("metrics")),
            tags_filter=_parse_tags_filter(query.get("tags")),
        )
