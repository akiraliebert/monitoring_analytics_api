from __future__ import annotations

from datetime import UTC, datetime
from unittest.mock import MagicMock

import pytest

from app.common.exceptions import ConflictError, NotFoundError
from app.services.dashboard_service import DashboardService


def _make_widget(**overrides: object) -> MagicMock:
    """Create a mock Widget with sensible defaults."""
    defaults = {
        "id": "wg_test_widget_id_0000000000",
        "title": "Request Latency (p95)",
        "type": "timeseries",
        "metric_name": "http_request_duration_ms",
        "aggregation": "p95",
        "tags_filter": {"service": "payment-api"},
        "position_x": 0,
        "position_y": 0,
        "position_w": 6,
        "position_h": 4,
    }
    defaults.update(overrides)
    widget = MagicMock()
    for key, value in defaults.items():
        setattr(widget, key, value)
    return widget


def _make_dashboard(**overrides: object) -> MagicMock:
    """Create a mock Dashboard with sensible defaults."""
    defaults = {
        "id": "db_test_dashboard_id_000000",
        "name": "Payment Service Overview",
        "description": "Key metrics for the payment processing pipeline",
        "widgets": [_make_widget()],
        "created_at": datetime(2025, 1, 10, 8, 0, 0, tzinfo=UTC),
        "updated_at": datetime(2025, 1, 14, 15, 30, 0, tzinfo=UTC),
    }
    defaults.update(overrides)
    dashboard = MagicMock()
    for key, value in defaults.items():
        setattr(dashboard, key, value)
    return dashboard


def _valid_create_data(**overrides: object) -> dict:
    data: dict = {
        "name": "Payment Service Overview",
        "description": "Key metrics",
        "widgets": [
            {
                "title": "Request Latency (p95)",
                "type": "timeseries",
                "metric_name": "http_request_duration_ms",
                "aggregation": "p95",
                "tags_filter": {"service": "payment-api"},
                "position": {"x": 0, "y": 0, "w": 6, "h": 4},
            },
        ],
    }
    data.update(overrides)
    return data


class TestCreateDashboard:
    def setup_method(self) -> None:
        self.dashboard_repo = MagicMock()
        self.service = DashboardService(self.dashboard_repo)

    def test_creates_successfully(self) -> None:
        self.dashboard_repo.check_name_unique.return_value = True
        dashboard = _make_dashboard()
        self.dashboard_repo.create.return_value = dashboard

        result = self.service.create_dashboard(_valid_create_data())

        assert result["id"] == dashboard.id
        assert result["name"] == "Payment Service Overview"
        assert len(result["widgets"]) == 1
        assert result["widgets"][0]["position"]["w"] == 6
        self.dashboard_repo.create.assert_called_once()

    def test_conflict_on_duplicate_name(self) -> None:
        self.dashboard_repo.check_name_unique.return_value = False

        with pytest.raises(ConflictError, match="already exists"):
            self.service.create_dashboard(_valid_create_data())

        self.dashboard_repo.create.assert_not_called()

    def test_widget_tags_filter_defaults_to_empty(self) -> None:
        self.dashboard_repo.check_name_unique.return_value = True
        dashboard = _make_dashboard(
            widgets=[_make_widget(tags_filter=None)],
        )
        self.dashboard_repo.create.return_value = dashboard

        data = _valid_create_data()
        data["widgets"][0].pop("tags_filter", None)
        result = self.service.create_dashboard(data)

        assert result["widgets"][0]["tags_filter"] == {}


class TestGetDashboard:
    def setup_method(self) -> None:
        self.dashboard_repo = MagicMock()
        self.service = DashboardService(self.dashboard_repo)

    def test_returns_full_dashboard(self) -> None:
        dashboard = _make_dashboard()
        self.dashboard_repo.get_by_id.return_value = dashboard

        result = self.service.get_dashboard(dashboard.id)

        assert result["id"] == dashboard.id
        assert result["name"] == dashboard.name
        assert len(result["widgets"]) == 1
        self.dashboard_repo.get_by_id.assert_called_once_with(dashboard.id)

    def test_not_found_propagates(self) -> None:
        self.dashboard_repo.get_by_id.side_effect = NotFoundError(
            "Dashboard",
            "db_nonexistent000000000000",
        )

        with pytest.raises(NotFoundError):
            self.service.get_dashboard("db_nonexistent000000000000")


class TestListDashboards:
    def setup_method(self) -> None:
        self.dashboard_repo = MagicMock()
        self.service = DashboardService(self.dashboard_repo)

    def test_returns_paginated(self) -> None:
        items = [
            {"dashboard": _make_dashboard(id=f"db_{i:026d}"), "widgets_count": 2} for i in range(3)
        ]
        self.dashboard_repo.list_all.return_value = (items, 3)

        result = self.service.list_dashboards()

        assert len(result["items"]) == 3
        assert result["pagination"]["total"] == 3
        assert result["pagination"]["page"] == 1
        assert result["pagination"]["pages"] == 1

    def test_list_item_format(self) -> None:
        dashboard = _make_dashboard()
        items = [{"dashboard": dashboard, "widgets_count": 2}]
        self.dashboard_repo.list_all.return_value = (items, 1)

        result = self.service.list_dashboards()
        item = result["items"][0]

        expected_keys = {"id", "name", "description", "widgets_count", "created_at", "updated_at"}
        assert set(item.keys()) == expected_keys
        assert item["widgets_count"] == 2

    def test_passes_pagination(self) -> None:
        self.dashboard_repo.list_all.return_value = ([], 0)

        self.service.list_dashboards(page=2, per_page=25)

        call_kwargs = self.dashboard_repo.list_all.call_args[1]
        assert call_kwargs["page"] == 2
        assert call_kwargs["per_page"] == 25


class TestUpdateDashboard:
    def setup_method(self) -> None:
        self.dashboard_repo = MagicMock()
        self.service = DashboardService(self.dashboard_repo)

    def test_updates_successfully(self) -> None:
        self.dashboard_repo.check_name_unique.return_value = True
        updated = _make_dashboard(name="Updated Name")
        self.dashboard_repo.update.return_value = updated

        result = self.service.update_dashboard(
            updated.id,
            _valid_create_data(name="Updated Name"),
        )

        assert result["name"] == "Updated Name"
        self.dashboard_repo.update.assert_called_once()

    def test_not_found_propagates(self) -> None:
        self.dashboard_repo.check_name_unique.return_value = True
        self.dashboard_repo.update.side_effect = NotFoundError(
            "Dashboard",
            "db_nonexistent000000000000",
        )

        with pytest.raises(NotFoundError):
            self.service.update_dashboard(
                "db_nonexistent000000000000",
                _valid_create_data(),
            )

    def test_conflict_on_name_change(self) -> None:
        self.dashboard_repo.check_name_unique.return_value = False

        with pytest.raises(ConflictError, match="already exists"):
            self.service.update_dashboard(
                "db_test_dashboard_id_000000",
                _valid_create_data(name="Taken Name"),
            )

        self.dashboard_repo.update.assert_not_called()


class TestDeleteDashboard:
    def setup_method(self) -> None:
        self.dashboard_repo = MagicMock()
        self.service = DashboardService(self.dashboard_repo)

    def test_deletes_successfully(self) -> None:
        self.service.delete_dashboard("db_test_dashboard_id_000000")

        self.dashboard_repo.delete.assert_called_once_with("db_test_dashboard_id_000000")

    def test_not_found_propagates(self) -> None:
        self.dashboard_repo.delete.side_effect = NotFoundError(
            "Dashboard",
            "db_nonexistent000000000000",
        )

        with pytest.raises(NotFoundError):
            self.service.delete_dashboard("db_nonexistent000000000000")


class TestGetDashboardWithData:
    def setup_method(self) -> None:
        self.dashboard_repo = MagicMock()
        self.analytics_service = MagicMock()
        self.service = DashboardService(self.dashboard_repo, self.analytics_service)

    def test_enriches_widgets_with_data(self) -> None:
        dashboard = _make_dashboard()
        self.dashboard_repo.get_by_id.return_value = dashboard
        self.analytics_service.get_dashboard.return_value = {
            "series": [{"name": "http_request_duration_ms", "datapoints": []}],
        }

        result = self.service.get_dashboard_with_data(dashboard.id, "24h")

        assert "data" in result["widgets"][0]
        self.analytics_service.get_dashboard.assert_called_once()

    def test_raises_without_analytics_service(self) -> None:
        service = DashboardService(self.dashboard_repo, analytics_service=None)
        self.dashboard_repo.get_by_id.return_value = _make_dashboard()

        with pytest.raises(RuntimeError, match="AnalyticsService is required"):
            service.get_dashboard_with_data("db_test_dashboard_id_000000", "24h")
