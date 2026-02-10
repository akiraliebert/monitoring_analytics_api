from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from app.common.exceptions import ValidationError
from app.services.analytics_service import AnalyticsService


class TestGetDashboard:
    def setup_method(self) -> None:
        self.analytics_repo = MagicMock()
        self.cache_repo = MagicMock()
        self.service = AnalyticsService(self.analytics_repo, self.cache_repo)

    # -- Cache behaviour -------------------------------------------------------

    def test_cache_hit_returns_cached_data(self) -> None:
        cached = {"timerange": "1h", "series": [], "summary": {}}
        self.cache_repo.get.return_value = cached

        result = self.service.get_dashboard("1h")

        assert result is cached
        self.analytics_repo.get_dashboard_data.assert_not_called()

    def test_cache_miss_queries_repo_and_caches(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_dashboard_data.return_value = []

        result = self.service.get_dashboard("1h")

        self.analytics_repo.get_dashboard_data.assert_called_once()
        self.cache_repo.set.assert_called_once()
        assert result["timerange"] == "1h"

    def test_cache_ttl_1h(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_dashboard_data.return_value = []

        self.service.get_dashboard("1h")

        _, _, ttl = self.cache_repo.set.call_args[0]
        assert ttl == 60

    def test_cache_ttl_7d(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_dashboard_data.return_value = []

        self.service.get_dashboard("7d")

        _, _, ttl = self.cache_repo.set.call_args[0]
        assert ttl == 300

    # -- Auto-granularity ------------------------------------------------------

    def test_auto_granularity_1h(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_dashboard_data.return_value = []

        result = self.service.get_dashboard("1h")

        assert result["granularity"] == "1m"

    def test_auto_granularity_6h(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_dashboard_data.return_value = []

        result = self.service.get_dashboard("6h")

        assert result["granularity"] == "5m"

    def test_auto_granularity_90d(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_dashboard_data.return_value = []

        result = self.service.get_dashboard("90d")

        assert result["granularity"] == "1d"

    def test_explicit_granularity_overrides_auto(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_dashboard_data.return_value = []

        result = self.service.get_dashboard("7d", granularity="1d")

        assert result["granularity"] == "1d"

    # -- Validation ------------------------------------------------------------

    def test_invalid_timerange_raises(self) -> None:
        with pytest.raises(ValidationError, match="Invalid timerange"):
            self.service.get_dashboard("2h")

    def test_invalid_granularity_raises(self) -> None:
        with pytest.raises(ValidationError, match="Invalid granularity"):
            self.service.get_dashboard("1h", granularity="10m")

    # -- Response format -------------------------------------------------------

    def test_response_structure_empty(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_dashboard_data.return_value = []

        result = self.service.get_dashboard("24h")

        assert "timerange" in result
        assert "start" in result
        assert "end" in result
        assert "granularity" in result
        assert result["series"] == []
        assert result["summary"]["total_datapoints"] == 0
        assert result["summary"]["metrics_count"] == 0

    def test_response_groups_rows_into_series(self) -> None:
        self.cache_repo.get.return_value = None
        now = datetime.now(UTC)
        rows = [
            {
                "timestamp": now.isoformat(),
                "name": "metric_a",
                "tags": {"service": "api"},
                "avg": 100.0,
                "min": 50.0,
                "max": 200.0,
                "p95": 180.0,
                "p99": 195.0,
                "count": 10,
            },
            {
                "timestamp": (now + timedelta(minutes=1)).isoformat(),
                "name": "metric_a",
                "tags": {"service": "api"},
                "avg": 110.0,
                "min": 55.0,
                "max": 210.0,
                "p95": 190.0,
                "p99": 205.0,
                "count": 12,
            },
            {
                "timestamp": now.isoformat(),
                "name": "metric_b",
                "tags": {"service": "web"},
                "avg": 50.0,
                "min": 10.0,
                "max": 90.0,
                "p95": 80.0,
                "p99": 85.0,
                "count": 5,
            },
        ]
        self.analytics_repo.get_dashboard_data.return_value = rows

        result = self.service.get_dashboard("1h")

        assert len(result["series"]) == 2
        assert result["series"][0]["name"] == "metric_a"
        assert len(result["series"][0]["datapoints"]) == 2
        assert result["series"][1]["name"] == "metric_b"
        assert len(result["series"][1]["datapoints"]) == 1
        assert result["summary"]["total_datapoints"] == 3
        assert result["summary"]["metrics_count"] == 2

    def test_datapoint_contains_all_fields(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_dashboard_data.return_value = [
            {
                "timestamp": "2025-01-15T10:00:00+00:00",
                "name": "http_requests",
                "tags": {},
                "avg": 100.0,
                "min": 50.0,
                "max": 200.0,
                "p95": 180.0,
                "p99": 195.0,
                "count": 10,
            }
        ]

        result = self.service.get_dashboard("1h")

        dp = result["series"][0]["datapoints"][0]
        assert set(dp.keys()) == {"timestamp", "avg", "min", "max", "p95", "p99", "count"}

    # -- Filters passed to repo ------------------------------------------------

    def test_filters_passed_to_repo(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_dashboard_data.return_value = []

        self.service.get_dashboard(
            "24h",
            metrics_filter=["cpu_usage"],
            tags_filter={"service": "api"},
            granularity="1h",
        )

        call_kwargs = self.analytics_repo.get_dashboard_data.call_args[1]
        assert call_kwargs["metrics_filter"] == ["cpu_usage"]
        assert call_kwargs["tags_filter"] == {"service": "api"}
        assert call_kwargs["granularity"] == "1h"


class TestGetReport:
    def setup_method(self) -> None:
        self.analytics_repo = MagicMock()
        self.cache_repo = MagicMock()
        self.service = AnalyticsService(self.analytics_repo, self.cache_repo)
        self.now = datetime.now(UTC)
        self.start = self.now - timedelta(hours=24)

    # -- Cache behaviour -------------------------------------------------------

    def test_cache_hit_returns_cached(self) -> None:
        cached = {"metric_type": "test", "groups": []}
        self.cache_repo.get.return_value = cached

        result = self.service.get_report("test_metric", self.start, self.now)

        assert result is cached
        self.analytics_repo.get_report.assert_not_called()

    def test_cache_miss_queries_repo_and_caches(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_report.return_value = {"groups": [], "total": 0}

        self.service.get_report("test_metric", self.start, self.now)

        self.analytics_repo.get_report.assert_called_once()
        self.cache_repo.set.assert_called_once()
        _, _, ttl = self.cache_repo.set.call_args[0]
        assert ttl == 300

    # -- Response format -------------------------------------------------------

    def test_response_structure(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_report.return_value = {"groups": [], "total": 0}

        result = self.service.get_report("http_duration", self.start, self.now)

        assert result["metric_type"] == "http_duration"
        assert result["time_range"]["start"] == self.start.isoformat()
        assert result["time_range"]["end"] == self.now.isoformat()
        assert result["group_by"] is None
        assert result["groups"] == []
        assert result["pagination"]["page"] == 1
        assert result["pagination"]["per_page"] == 50
        assert result["pagination"]["total"] == 0
        assert result["pagination"]["pages"] == 1

    def test_groups_formatted_with_nested_stats(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_report.return_value = {
            "groups": [
                {
                    "key": "/checkout",
                    "avg": 145.0,
                    "min": 23.0,
                    "max": 1250.0,
                    "p95": 450.0,
                    "p99": 980.0,
                    "count": 100,
                },
            ],
            "total": 1,
        }

        result = self.service.get_report(
            "http_duration",
            self.start,
            self.now,
            group_by="endpoint",
        )

        assert len(result["groups"]) == 1
        group = result["groups"][0]
        assert group["key"] == "/checkout"
        assert group["stats"]["avg"] == 145.0
        assert group["stats"]["count"] == 100
        assert result["group_by"] == "endpoint"

    def test_pagination_calculated(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_report.return_value = {"groups": [], "total": 120}

        result = self.service.get_report(
            "test_metric",
            self.start,
            self.now,
            page=2,
            per_page=50,
        )

        assert result["pagination"]["page"] == 2
        assert result["pagination"]["total"] == 120
        assert result["pagination"]["pages"] == 3

    # -- Validation ------------------------------------------------------------

    def test_start_after_end_raises(self) -> None:
        with pytest.raises(ValidationError, match="start must be before end"):
            self.service.get_report("test", self.now, self.start)

    def test_invalid_page_raises(self) -> None:
        with pytest.raises(ValidationError, match="pagination"):
            self.service.get_report("test", self.start, self.now, page=0)

    def test_per_page_too_large_raises(self) -> None:
        with pytest.raises(ValidationError, match="pagination"):
            self.service.get_report("test", self.start, self.now, per_page=201)

    # -- Params passed through -------------------------------------------------

    def test_params_passed_to_repo(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_report.return_value = {"groups": [], "total": 0}

        self.service.get_report(
            "http_duration",
            self.start,
            self.now,
            group_by="endpoint",
            page=3,
            per_page=25,
        )

        call_kwargs = self.analytics_repo.get_report.call_args[1]
        assert call_kwargs["metric_name"] == "http_duration"
        assert call_kwargs["group_by"] == "endpoint"
        assert call_kwargs["page"] == 3
        assert call_kwargs["per_page"] == 25


class TestGetRealtime:
    def setup_method(self) -> None:
        self.analytics_repo = MagicMock()
        self.cache_repo = MagicMock()
        self.service = AnalyticsService(self.analytics_repo, self.cache_repo)

    # -- Cache behaviour -------------------------------------------------------

    def test_cache_hit_returns_cached(self) -> None:
        cached = {"window": "5m", "metrics": []}
        self.cache_repo.get.return_value = cached

        result = self.service.get_realtime()

        assert result is cached
        self.analytics_repo.get_realtime_data.assert_not_called()

    def test_cache_miss_queries_repo_and_caches(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_realtime_data.return_value = []

        self.service.get_realtime()

        self.analytics_repo.get_realtime_data.assert_called_once()
        self.cache_repo.set.assert_called_once()
        _, _, ttl = self.cache_repo.set.call_args[0]
        assert ttl == 15

    # -- Response format -------------------------------------------------------

    def test_response_structure_empty(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_realtime_data.return_value = []

        result = self.service.get_realtime()

        assert result["window"] == "5m"
        assert "updated_at" in result
        assert result["metrics"] == []

    def test_response_formats_metrics(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_realtime_data.return_value = [
            {
                "name": "http_requests",
                "tags": {"service": "api"},
                "avg": 100.0,
                "min": 10.0,
                "max": 500.0,
                "count": 200,
                "rate_per_sec": 0.67,
                "trend": "up",
            },
        ]

        result = self.service.get_realtime()

        assert len(result["metrics"]) == 1
        m = result["metrics"][0]
        assert m["name"] == "http_requests"
        assert m["tags"] == {"service": "api"}
        assert m["current"]["avg"] == 100.0
        assert m["current"]["rate_per_sec"] == 0.67
        assert m["trend"] == "up"

    def test_current_contains_expected_keys(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_realtime_data.return_value = [
            {
                "name": "cpu",
                "tags": {},
                "avg": 50.0,
                "min": 10.0,
                "max": 90.0,
                "count": 100,
                "rate_per_sec": 0.33,
                "trend": "stable",
            },
        ]

        result = self.service.get_realtime()

        current = result["metrics"][0]["current"]
        assert set(current.keys()) == {"avg", "min", "max", "count", "rate_per_sec"}

    # -- Filters passed --------------------------------------------------------

    def test_filters_passed_to_repo(self) -> None:
        self.cache_repo.get.return_value = None
        self.analytics_repo.get_realtime_data.return_value = []

        self.service.get_realtime(
            metrics_filter=["cpu_usage"],
            tags_filter={"service": "api"},
        )

        call_kwargs = self.analytics_repo.get_realtime_data.call_args[1]
        assert call_kwargs["metrics_filter"] == ["cpu_usage"]
        assert call_kwargs["tags_filter"] == {"service": "api"}
