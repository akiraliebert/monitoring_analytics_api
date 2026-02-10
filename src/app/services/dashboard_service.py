from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any

from app.common.exceptions import ConflictError
from app.common.pagination import DEFAULT_PER_PAGE, PaginationMeta, validate_pagination

if TYPE_CHECKING:
    from app.models.dashboard import Dashboard
    from app.repositories.dashboard_repo import DashboardRepository
    from app.services.analytics_service import AnalyticsService


class DashboardService:
    """Business logic for dashboard CRUD and data retrieval."""

    def __init__(
        self,
        dashboard_repo: DashboardRepository,
        analytics_service: AnalyticsService | None = None,
    ) -> None:
        self._dashboards = dashboard_repo
        self._analytics = analytics_service

    @classmethod
    def create(cls) -> DashboardService:
        from app.extensions import db
        from app.repositories.dashboard_repo import DashboardRepository as DashboardRepo

        return cls(DashboardRepo(db.session))  # type: ignore[arg-type]

    # ── CRUD ──────────────────────────────────────────────────────────────

    def create_dashboard(self, data: dict[str, Any]) -> dict[str, Any]:
        """Create a new dashboard with widgets. Raises ConflictError on duplicate name."""
        if not self._dashboards.check_name_unique(data["name"]):
            raise ConflictError(f"Dashboard with name '{data['name']}' already exists")

        widgets_data = _extract_widgets(data.pop("widgets", []))
        dashboard_data = {
            "name": data["name"],
            "description": data.get("description"),
        }
        dashboard = self._dashboards.create(dashboard_data, widgets_data)
        self._dashboards._session.commit()
        return _dashboard_to_detail(dashboard)

    def get_dashboard(self, dashboard_id: str) -> dict[str, Any]:
        """Return full dashboard with all widgets."""
        dashboard = self._dashboards.get_by_id(dashboard_id)
        return _dashboard_to_detail(dashboard)

    def list_dashboards(
        self,
        page: int = 1,
        per_page: int = DEFAULT_PER_PAGE,
    ) -> dict[str, Any]:
        """Return paginated list of dashboards (without widget details)."""
        validate_pagination(page, per_page)

        items, total = self._dashboards.list_all(page=page, per_page=per_page)
        pages = max(1, math.ceil(total / per_page))

        return {
            "items": [_dashboard_to_list_item(row) for row in items],
            "pagination": PaginationMeta(
                page=page,
                per_page=per_page,
                total=total,
                pages=pages,
            ).to_dict(),
        }

    def update_dashboard(
        self,
        dashboard_id: str,
        data: dict[str, Any],
    ) -> dict[str, Any]:
        """Full replacement of dashboard and its widgets."""
        if not self._dashboards.check_name_unique(data["name"], exclude_id=dashboard_id):
            raise ConflictError(f"Dashboard with name '{data['name']}' already exists")

        widgets_data = _extract_widgets(data.pop("widgets", []))
        dashboard_data = {
            "name": data["name"],
            "description": data.get("description"),
        }
        dashboard = self._dashboards.update(dashboard_id, dashboard_data, widgets_data)
        self._dashboards._session.commit()
        return _dashboard_to_detail(dashboard)

    def delete_dashboard(self, dashboard_id: str) -> None:
        """Delete a dashboard and all its widgets."""
        self._dashboards.delete(dashboard_id)
        self._dashboards._session.commit()

    def get_dashboard_with_data(
        self,
        dashboard_id: str,
        timerange: str,
    ) -> dict[str, Any]:
        """Return dashboard definition enriched with metric data for each widget."""
        if self._analytics is None:
            raise RuntimeError("AnalyticsService is required for get_dashboard_with_data")

        dashboard = self._dashboards.get_by_id(dashboard_id)
        result = _dashboard_to_detail(dashboard)

        for widget_dict in result["widgets"]:
            analytics_data = self._analytics.get_dashboard(
                timerange=timerange,
                metrics_filter=[widget_dict["metric_name"]],
                tags_filter=widget_dict.get("tags_filter") or None,
            )
            widget_dict["data"] = analytics_data.get("series", [])

        return result


# ── Module-level helpers ─────────────────────────────────────────────────


def _extract_widgets(raw_widgets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Flatten widget dicts from API format (nested position) to DB column format."""
    result: list[dict[str, Any]] = []
    for w in raw_widgets:
        position = w.get("position", {})
        result.append(
            {
                "title": w["title"],
                "type": w["type"],
                "metric_name": w["metric_name"],
                "aggregation": w["aggregation"],
                "tags_filter": w.get("tags_filter") or {},
                "position_x": position["x"],
                "position_y": position["y"],
                "position_w": position["w"],
                "position_h": position["h"],
            }
        )
    return result


def _dashboard_to_detail(dashboard: Dashboard) -> dict[str, Any]:
    """Full dashboard representation with all widgets."""
    return {
        "id": dashboard.id,
        "name": dashboard.name,
        "description": dashboard.description,
        "widgets": [_widget_to_dict(w) for w in dashboard.widgets],
        "created_at": dashboard.created_at.isoformat() if dashboard.created_at else None,
        "updated_at": dashboard.updated_at.isoformat() if dashboard.updated_at else None,
    }


def _widget_to_dict(widget: Any) -> dict[str, Any]:
    return {
        "id": widget.id,
        "title": widget.title,
        "type": widget.type,
        "metric_name": widget.metric_name,
        "aggregation": widget.aggregation,
        "tags_filter": widget.tags_filter or {},
        "position": {
            "x": widget.position_x,
            "y": widget.position_y,
            "w": widget.position_w,
            "h": widget.position_h,
        },
    }


def _dashboard_to_list_item(row: dict[str, Any]) -> dict[str, Any]:
    """Compact dashboard for list responses (no widgets, but with count)."""
    dashboard = row["dashboard"]
    return {
        "id": dashboard.id,
        "name": dashboard.name,
        "description": dashboard.description,
        "widgets_count": row["widgets_count"],
        "created_at": dashboard.created_at.isoformat() if dashboard.created_at else None,
        "updated_at": dashboard.updated_at.isoformat() if dashboard.updated_at else None,
    }
