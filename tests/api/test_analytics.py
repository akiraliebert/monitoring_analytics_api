from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

if TYPE_CHECKING:
    from flask.testing import FlaskClient


def _mock_service(return_value: dict) -> MagicMock:  # type: ignore[type-arg]
    """Create a mock AnalyticsService with all methods returning the given value."""
    svc = MagicMock()
    svc.get_dashboard.return_value = return_value
    svc.get_report.return_value = return_value
    svc.get_realtime.return_value = return_value
    return svc


# ── Dashboard ────────────────────────────────────────────────────────────


class TestGetDashboard:
    url = "/api/v1/analytics/dashboard"

    def _dashboard_response(self) -> dict:  # type: ignore[type-arg]
        return {
            "timerange": "1h",
            "start": "2025-01-15T09:30:00+00:00",
            "end": "2025-01-15T10:30:00+00:00",
            "granularity": "1m",
            "series": [],
            "summary": {"total_datapoints": 0, "metrics_count": 0},
        }

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_valid_timerange(self, mock_build: MagicMock, client: FlaskClient) -> None:
        svc = _mock_service(self._dashboard_response())
        mock_build.return_value = svc

        resp = client.get(f"{self.url}/1h")

        assert resp.status_code == 200
        data = resp.get_json()
        assert data["timerange"] == "1h"
        assert data["series"] == []

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_all_valid_timeranges(self, mock_build: MagicMock, client: FlaskClient) -> None:
        for tr in ["1h", "6h", "24h", "7d", "30d", "90d"]:
            response = self._dashboard_response()
            response["timerange"] = tr
            svc = _mock_service(response)
            mock_build.return_value = svc

            resp = client.get(f"{self.url}/{tr}")
            assert resp.status_code == 200, f"Failed for timerange={tr}"

    def test_invalid_timerange(self, client: FlaskClient) -> None:
        resp = client.get(f"{self.url}/2h")
        assert resp.status_code == 400

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_with_metrics_filter(self, mock_build: MagicMock, client: FlaskClient) -> None:
        svc = _mock_service(self._dashboard_response())
        mock_build.return_value = svc

        resp = client.get(f"{self.url}/1h?metrics=cpu_usage,memory_usage")

        assert resp.status_code == 200
        call_kwargs = svc.get_dashboard.call_args[1]
        assert call_kwargs["metrics_filter"] == ["cpu_usage", "memory_usage"]

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_with_tags_filter(self, mock_build: MagicMock, client: FlaskClient) -> None:
        svc = _mock_service(self._dashboard_response())
        mock_build.return_value = svc

        resp = client.get(f"{self.url}/1h?tags=service:api,region:eu")

        assert resp.status_code == 200
        call_kwargs = svc.get_dashboard.call_args[1]
        assert call_kwargs["tags_filter"] == {"service": "api", "region": "eu"}

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_with_granularity(self, mock_build: MagicMock, client: FlaskClient) -> None:
        svc = _mock_service(self._dashboard_response())
        mock_build.return_value = svc

        resp = client.get(f"{self.url}/7d?granularity=1d")

        assert resp.status_code == 200
        call_kwargs = svc.get_dashboard.call_args[1]
        assert call_kwargs["granularity"] == "1d"

    def test_invalid_granularity_rejected(self, client: FlaskClient) -> None:
        resp = client.get(f"{self.url}/1h?granularity=10m")
        assert resp.status_code == 422

    def test_invalid_tags_format(self, client: FlaskClient) -> None:
        resp = client.get(f"{self.url}/1h?tags=invalid_format")
        assert resp.status_code == 422

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_response_has_series_and_summary(
        self,
        mock_build: MagicMock,
        client: FlaskClient,
    ) -> None:
        response = self._dashboard_response()
        response["series"] = [
            {
                "name": "http_requests",
                "tags": {"service": "api"},
                "datapoints": [
                    {
                        "timestamp": "2025-01-15T10:00:00+00:00",
                        "avg": 100.0,
                        "min": 50.0,
                        "max": 200.0,
                        "p95": 180.0,
                        "p99": 195.0,
                        "count": 10,
                    }
                ],
            }
        ]
        response["summary"] = {"total_datapoints": 1, "metrics_count": 1}
        svc = _mock_service(response)
        mock_build.return_value = svc

        resp = client.get(f"{self.url}/1h")

        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data["series"]) == 1
        assert data["series"][0]["name"] == "http_requests"
        assert data["summary"]["metrics_count"] == 1


# ── Reports ──────────────────────────────────────────────────────────────


class TestGetReports:
    url = "/api/v1/analytics/reports"

    def _report_response(self) -> dict:  # type: ignore[type-arg]
        return {
            "metric_type": "http_duration",
            "time_range": {
                "start": "2025-01-14T00:00:00+00:00",
                "end": "2025-01-15T00:00:00+00:00",
            },
            "group_by": None,
            "groups": [],
            "pagination": {"page": 1, "per_page": 50, "total": 0, "pages": 1},
        }

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_basic_report(self, mock_build: MagicMock, client: FlaskClient) -> None:
        svc = _mock_service(self._report_response())
        mock_build.return_value = svc

        resp = client.get(f"{self.url}/http_duration")

        assert resp.status_code == 200
        data = resp.get_json()
        assert data["metric_type"] == "http_duration"

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_with_time_range(self, mock_build: MagicMock, client: FlaskClient) -> None:
        svc = _mock_service(self._report_response())
        mock_build.return_value = svc

        start = "2025-01-14T00:00:00Z"
        end = "2025-01-15T00:00:00Z"
        resp = client.get(f"{self.url}/http_duration?start={start}&end={end}")

        assert resp.status_code == 200

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_with_group_by(self, mock_build: MagicMock, client: FlaskClient) -> None:
        response = self._report_response()
        response["group_by"] = "endpoint"
        svc = _mock_service(response)
        mock_build.return_value = svc

        resp = client.get(f"{self.url}/http_duration?group_by=endpoint")

        assert resp.status_code == 200
        call_kwargs = svc.get_report.call_args[1]
        assert call_kwargs["group_by"] == "endpoint"

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_with_pagination(self, mock_build: MagicMock, client: FlaskClient) -> None:
        response = self._report_response()
        response["pagination"] = {"page": 2, "per_page": 25, "total": 100, "pages": 4}
        svc = _mock_service(response)
        mock_build.return_value = svc

        resp = client.get(f"{self.url}/http_duration?page=2&per_page=25")

        assert resp.status_code == 200
        call_kwargs = svc.get_report.call_args[1]
        assert call_kwargs["page"] == 2
        assert call_kwargs["per_page"] == 25

    def test_invalid_page(self, client: FlaskClient) -> None:
        resp = client.get(f"{self.url}/http_duration?page=0")
        assert resp.status_code == 422

    def test_per_page_too_large(self, client: FlaskClient) -> None:
        resp = client.get(f"{self.url}/http_duration?per_page=201")
        assert resp.status_code == 422

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_response_with_groups(self, mock_build: MagicMock, client: FlaskClient) -> None:
        response = self._report_response()
        response["group_by"] = "endpoint"
        response["groups"] = [
            {
                "key": "/checkout",
                "stats": {
                    "avg": 145.0,
                    "min": 23.0,
                    "max": 1250.0,
                    "p95": 450.0,
                    "p99": 980.0,
                    "count": 100,
                },
            }
        ]
        response["pagination"]["total"] = 1
        svc = _mock_service(response)
        mock_build.return_value = svc

        resp = client.get(f"{self.url}/http_duration?group_by=endpoint")

        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data["groups"]) == 1
        assert data["groups"][0]["key"] == "/checkout"
        assert data["groups"][0]["stats"]["avg"] == 145.0

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_default_time_range_is_24h(
        self,
        mock_build: MagicMock,
        client: FlaskClient,
    ) -> None:
        svc = _mock_service(self._report_response())
        mock_build.return_value = svc

        resp = client.get(f"{self.url}/http_duration")

        assert resp.status_code == 200
        call_kwargs = svc.get_report.call_args[1]
        start = call_kwargs["start"]
        end = call_kwargs["end"]
        delta = end - start
        assert timedelta(hours=23, minutes=59) < delta < timedelta(hours=24, minutes=1)


# ── Realtime ─────────────────────────────────────────────────────────────


class TestGetRealtime:
    url = "/api/v1/analytics/realtime"

    def _realtime_response(self) -> dict:  # type: ignore[type-arg]
        return {
            "window": "5m",
            "updated_at": datetime.now(UTC).isoformat(),
            "metrics": [],
        }

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_basic_request(self, mock_build: MagicMock, client: FlaskClient) -> None:
        svc = _mock_service(self._realtime_response())
        mock_build.return_value = svc

        resp = client.get(self.url)

        assert resp.status_code == 200
        data = resp.get_json()
        assert data["window"] == "5m"

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_with_metrics_filter(self, mock_build: MagicMock, client: FlaskClient) -> None:
        svc = _mock_service(self._realtime_response())
        mock_build.return_value = svc

        resp = client.get(f"{self.url}?metrics=cpu_usage,memory_usage")

        assert resp.status_code == 200
        call_kwargs = svc.get_realtime.call_args[1]
        assert call_kwargs["metrics_filter"] == ["cpu_usage", "memory_usage"]

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_with_tags_filter(self, mock_build: MagicMock, client: FlaskClient) -> None:
        svc = _mock_service(self._realtime_response())
        mock_build.return_value = svc

        resp = client.get(f"{self.url}?tags=service:api")

        assert resp.status_code == 200
        call_kwargs = svc.get_realtime.call_args[1]
        assert call_kwargs["tags_filter"] == {"service": "api"}

    @patch("app.services.analytics_service.AnalyticsService.create")
    def test_response_with_metrics(self, mock_build: MagicMock, client: FlaskClient) -> None:
        response = self._realtime_response()
        response["metrics"] = [
            {
                "name": "http_requests",
                "tags": {"service": "api"},
                "current": {
                    "avg": 100.0,
                    "min": 10.0,
                    "max": 500.0,
                    "count": 200,
                    "rate_per_sec": 0.67,
                },
                "trend": "up",
            }
        ]
        svc = _mock_service(response)
        mock_build.return_value = svc

        resp = client.get(self.url)

        assert resp.status_code == 200
        data = resp.get_json()
        assert len(data["metrics"]) == 1
        assert data["metrics"][0]["trend"] == "up"
        assert data["metrics"][0]["current"]["rate_per_sec"] == 0.67

    def test_invalid_tags_format(self, client: FlaskClient) -> None:
        resp = client.get(f"{self.url}?tags=no_colon")
        assert resp.status_code == 422
