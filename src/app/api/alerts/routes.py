from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from app.api.alerts.schemas import (
    AlertHistoryListResponseSchema,
    AlertHistoryQuerySchema,
    AlertRuleCreateSchema,
    AlertRuleResponseSchema,
    AlertRulesListResponseSchema,
    AlertRulesQuerySchema,
    AlertRuleUpdateSchema,
)
from app.common.time_utils import parse_iso8601
from app.extensions import db
from app.middleware.rate_limiter import rate_limit
from app.repositories.alert_repo import AlertRepository
from app.repositories.analytics_repo import AnalyticsRepository
from app.services.alert_service import AlertService

blp = Blueprint(
    "alerts",
    __name__,
    url_prefix="/api/v1/alerts",
    description="Alert rules and history endpoints",
)


def _build_service() -> AlertService:
    alert_repo = AlertRepository(db.session)
    analytics_repo = AnalyticsRepository(db.session)
    return AlertService(alert_repo, analytics_repo)


def _flatten_condition(data: dict[str, Any]) -> dict[str, Any]:
    """Flatten nested ``condition`` into top-level alert rule fields."""
    condition = data.pop("condition", {})
    flat = {**data, **condition}
    if flat.get("tags_filter") is None:
        flat["tags_filter"] = {}
    return flat


@blp.route("/rules")
class AlertRulesResource(MethodView):
    @jwt_required()
    @rate_limit()
    @blp.arguments(AlertRuleCreateSchema)
    @blp.response(201, AlertRuleResponseSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        """Create a new alert rule."""
        service = _build_service()
        flat = _flatten_condition(data)
        result = service.create_rule(flat)
        db.session.commit()
        return result

    @jwt_required()
    @rate_limit()
    @blp.arguments(AlertRulesQuerySchema, location="query")
    @blp.response(200, AlertRulesListResponseSchema)
    def get(self, query: dict[str, Any]) -> dict[str, Any]:
        """List alert rules with optional filters."""
        service = _build_service()
        return service.list_rules(
            severity=query.get("severity"),
            enabled=query.get("enabled"),
            page=query["page"],
            per_page=query["per_page"],
        )


@blp.route("/rules/<rule_id>")
class AlertRuleResource(MethodView):
    @jwt_required()
    @rate_limit()
    @blp.arguments(AlertRuleUpdateSchema)
    @blp.response(200, AlertRuleResponseSchema)
    def put(self, data: dict[str, Any], rule_id: str) -> dict[str, Any]:
        """Update an existing alert rule (full replacement)."""
        service = _build_service()
        flat = _flatten_condition(data)
        result = service.update_rule(rule_id, flat)
        db.session.commit()
        return result

    @jwt_required()
    @rate_limit()
    @blp.response(204)
    def delete(self, rule_id: str) -> None:
        """Delete an alert rule."""
        service = _build_service()
        service.delete_rule(rule_id)
        db.session.commit()


@blp.route("/history")
class AlertHistoryResource(MethodView):
    @jwt_required()
    @rate_limit()
    @blp.arguments(AlertHistoryQuerySchema, location="query")
    @blp.response(200, AlertHistoryListResponseSchema)
    def get(self, query: dict[str, Any]) -> dict[str, Any]:
        """List alert history with optional filters."""
        now = datetime.now(UTC)

        start_raw = query.get("start")
        end_raw = query.get("end")
        start = parse_iso8601(start_raw) if start_raw else now - timedelta(hours=24)
        end = parse_iso8601(end_raw) if end_raw else now

        service = _build_service()
        return service.get_alert_history(
            rule_id=query.get("rule_id"),
            severity=query.get("severity"),
            start=start,
            end=end,
            page=query["page"],
            per_page=query["per_page"],
        )
