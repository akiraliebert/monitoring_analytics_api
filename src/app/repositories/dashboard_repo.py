from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from app.common.exceptions import NotFoundError
from app.models.dashboard import Dashboard
from app.models.widget import Widget

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


class DashboardRepository:
    """Data access layer for dashboards and widgets (regular PostgreSQL tables)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    # ── CRUD ──────────────────────────────────────────────────────────────

    def create(
        self,
        dashboard_data: dict[str, Any],
        widgets_data: list[dict[str, Any]],
    ) -> Dashboard:
        """Create a dashboard with its widgets in a single flush."""
        dashboard = Dashboard(**dashboard_data)
        self._session.add(dashboard)
        self._session.flush()

        for w_data in widgets_data:
            widget = Widget(dashboard_id=dashboard.id, **w_data)
            self._session.add(widget)
        self._session.flush()

        return dashboard

    def get_by_id(self, dashboard_id: str) -> Dashboard:
        """Return a dashboard with eagerly loaded widgets, or raise NotFoundError."""
        stmt = (
            select(Dashboard)
            .options(joinedload(Dashboard.widgets))
            .where(Dashboard.id == dashboard_id)
        )
        dashboard = self._session.execute(stmt).unique().scalar_one_or_none()
        if dashboard is None:
            raise NotFoundError("Dashboard", dashboard_id)
        return dashboard

    def list_all(
        self,
        page: int = 1,
        per_page: int = 50,
    ) -> tuple[list[dict[str, Any]], int]:
        """Return a paginated list of dashboards with widget counts.

        Returns:
            Tuple of (list of dicts with 'dashboard' and 'widgets_count', total count).
        """
        count_stmt = select(func.count()).select_from(Dashboard)
        total: int = self._session.execute(count_stmt).scalar() or 0

        offset = (page - 1) * per_page
        widget_count_sub = (
            select(
                Widget.dashboard_id,
                func.count().label("widgets_count"),
            )
            .group_by(Widget.dashboard_id)
            .subquery()
        )
        stmt = (
            select(
                Dashboard,
                func.coalesce(widget_count_sub.c.widgets_count, 0).label("widgets_count"),
            )
            .outerjoin(widget_count_sub, Dashboard.id == widget_count_sub.c.dashboard_id)
            .order_by(Dashboard.created_at.desc())
            .offset(offset)
            .limit(per_page)
        )
        rows = self._session.execute(stmt).all()
        items: list[dict[str, Any]] = []
        for row in rows:
            items.append(
                {
                    "dashboard": row[0],
                    "widgets_count": row[1],
                }
            )

        return items, total

    def update(
        self,
        dashboard_id: str,
        data: dict[str, Any],
        widgets_data: list[dict[str, Any]],
    ) -> Dashboard:
        """Full replacement: update dashboard fields and replace all widgets."""
        dashboard = self.get_by_id(dashboard_id)

        for key, value in data.items():
            setattr(dashboard, key, value)

        # Delete existing widgets and create new ones
        for widget in list(dashboard.widgets):
            self._session.delete(widget)
        self._session.flush()

        for w_data in widgets_data:
            widget = Widget(dashboard_id=dashboard.id, **w_data)
            self._session.add(widget)
        self._session.flush()

        # Expire cached relationship so fresh widgets are loaded on next access
        self._session.expire(dashboard, ["widgets"])

        return dashboard

    def delete(self, dashboard_id: str) -> None:
        """Delete a dashboard (widgets cascade-deleted via FK)."""
        dashboard = self.get_by_id(dashboard_id)
        self._session.delete(dashboard)
        self._session.flush()

    def check_name_unique(
        self,
        name: str,
        exclude_id: str | None = None,
    ) -> bool:
        """Return True if the name is available (not taken by another dashboard)."""
        stmt = select(Dashboard.id).where(Dashboard.name == name)
        if exclude_id is not None:
            stmt = stmt.where(Dashboard.id != exclude_id)
        existing = self._session.execute(stmt).scalar_one_or_none()
        return existing is None
