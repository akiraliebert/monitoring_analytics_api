from __future__ import annotations

from typing import Any

from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from app.api.dashboards.schemas import (
    DashboardCreateSchema,
    DashboardDetailSchema,
    DashboardsListResponseSchema,
    DashboardsQuerySchema,
    DashboardUpdateSchema,
)
from app.middleware.rate_limiter import rate_limit
from app.services.dashboard_service import DashboardService

blp = Blueprint(
    "dashboards",
    __name__,
    url_prefix="/api/v1/dashboards",
    description="Dashboard CRUD endpoints",
)


@blp.route("")
class DashboardsResource(MethodView):
    @jwt_required()
    @rate_limit()
    @blp.arguments(DashboardCreateSchema)
    @blp.response(201, DashboardDetailSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        """Create a new dashboard."""
        service = DashboardService.create()
        return service.create_dashboard(data)

    @jwt_required()
    @rate_limit()
    @blp.arguments(DashboardsQuerySchema, location="query")
    @blp.response(200, DashboardsListResponseSchema)
    def get(self, query: dict[str, Any]) -> dict[str, Any]:
        """List dashboards with pagination."""
        service = DashboardService.create()
        return service.list_dashboards(
            page=query["page"],
            per_page=query["per_page"],
        )


@blp.route("/<dashboard_id>")
class DashboardResource(MethodView):
    @jwt_required()
    @rate_limit()
    @blp.response(200, DashboardDetailSchema)
    def get(self, dashboard_id: str) -> dict[str, Any]:
        """Get a single dashboard with all widgets."""
        service = DashboardService.create()
        return service.get_dashboard(dashboard_id)

    @jwt_required()
    @rate_limit()
    @blp.arguments(DashboardUpdateSchema)
    @blp.response(200, DashboardDetailSchema)
    def put(self, data: dict[str, Any], dashboard_id: str) -> dict[str, Any]:
        """Update a dashboard (full replacement)."""
        service = DashboardService.create()
        return service.update_dashboard(dashboard_id, data)

    @jwt_required()
    @rate_limit()
    @blp.response(204)
    def delete(self, dashboard_id: str) -> None:
        """Delete a dashboard."""
        service = DashboardService.create()
        service.delete_dashboard(dashboard_id)
