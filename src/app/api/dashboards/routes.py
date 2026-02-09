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
from app.extensions import db
from app.middleware.rate_limiter import rate_limit
from app.repositories.dashboard_repo import DashboardRepository
from app.services.dashboard_service import DashboardService

blp = Blueprint(
    "dashboards",
    __name__,
    url_prefix="/api/v1/dashboards",
    description="Dashboard CRUD endpoints",
)


def _build_service() -> DashboardService:
    dashboard_repo = DashboardRepository(db.session)
    return DashboardService(dashboard_repo)


@blp.route("")
class DashboardsResource(MethodView):
    @jwt_required()
    @rate_limit()
    @blp.arguments(DashboardCreateSchema)
    @blp.response(201, DashboardDetailSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        """Create a new dashboard."""
        service = _build_service()
        result = service.create_dashboard(data)
        db.session.commit()
        return result

    @jwt_required()
    @rate_limit()
    @blp.arguments(DashboardsQuerySchema, location="query")
    @blp.response(200, DashboardsListResponseSchema)
    def get(self, query: dict[str, Any]) -> dict[str, Any]:
        """List dashboards with pagination."""
        service = _build_service()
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
        service = _build_service()
        return service.get_dashboard(dashboard_id)

    @jwt_required()
    @rate_limit()
    @blp.arguments(DashboardUpdateSchema)
    @blp.response(200, DashboardDetailSchema)
    def put(self, data: dict[str, Any], dashboard_id: str) -> dict[str, Any]:
        """Update a dashboard (full replacement)."""
        service = _build_service()
        result = service.update_dashboard(dashboard_id, data)
        db.session.commit()
        return result

    @jwt_required()
    @rate_limit()
    @blp.response(204)
    def delete(self, dashboard_id: str) -> None:
        """Delete a dashboard."""
        service = _build_service()
        service.delete_dashboard(dashboard_id)
        db.session.commit()
