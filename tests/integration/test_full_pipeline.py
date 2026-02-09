"""End-to-end integration test: ingestion → storage → aggregation → analytics.

Validates the complete data flow:
  1. POST events via MetricsService (async dispatch → Celery ingestion task)
  2. Raw data lands in metric_events (TimescaleDB hypertable)
  3. refresh_continuous_aggregates populates continuous aggregate views
  4. AnalyticsService reads aggregated data from continuous aggregates
  5. update_realtime_cache populates Redis for low-latency reads

Uses CELERY_TASK_ALWAYS_EAGER=True so Celery tasks run synchronously.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import text

from app.extensions import db
from app.repositories.analytics_repo import AnalyticsRepository
from app.repositories.cache_repo import CacheRepository
from app.services.analytics_service import AnalyticsService
from app.services.metrics_service import MetricsService
from app.tasks.aggregation import (
    compute_tags_hash,
    refresh_continuous_aggregates,
    update_realtime_cache,
)

if TYPE_CHECKING:
    import redis as redis_lib
    from flask import Flask


def _cleanup_all_data() -> None:
    """Remove all test data and refresh aggregates."""
    conn = db.engine.connect().execution_options(isolation_level="AUTOCOMMIT")
    try:
        conn.execute(text("DELETE FROM metric_events"))
        conn.execute(text("DELETE FROM custom_metrics"))
        for view in ("metrics_1m", "metrics_1h", "metrics_1d"):
            conn.execute(
                text(
                    f"CALL refresh_continuous_aggregate('{view}',"
                    " '2020-01-01'::timestamptz, '2030-01-01'::timestamptz)"
                )
            )
    finally:
        conn.close()


class TestFullPipeline:
    """End-to-end: ingest events → TimescaleDB → aggregates → analytics."""

    @pytest.fixture(autouse=True)
    def _cleanup(self, app: Flask) -> None:
        """Ensure a clean slate before and after each test."""
        with app.app_context():
            _cleanup_all_data()
        yield  # type: ignore[misc]
        with app.app_context():
            _cleanup_all_data()

    def test_events_to_dashboard_analytics(
        self,
        app: Flask,
        redis_client: redis_lib.Redis[str],
    ) -> None:
        """Full pipeline: dispatch events → ingestion task → refresh → dashboard query."""
        now = datetime.now(UTC)
        base = now.replace(second=0, microsecond=0) - timedelta(seconds=30)

        events = [
            {
                "name": "pipeline_latency",
                "value": 100.0,
                "timestamp": base.isoformat(),
                "tags": {"service": "checkout", "method": "POST"},
            },
            {
                "name": "pipeline_latency",
                "value": 200.0,
                "timestamp": (base + timedelta(seconds=5)).isoformat(),
                "tags": {"service": "checkout", "method": "POST"},
            },
            {
                "name": "pipeline_latency",
                "value": 300.0,
                "timestamp": (base + timedelta(seconds=10)).isoformat(),
                "tags": {"service": "checkout", "method": "POST"},
            },
        ]

        with app.app_context():
            # Step 1: Dispatch events through MetricsService → Celery ingestion (eager)
            svc = MetricsService()
            result = svc.dispatch_events_async(events)

            assert result["accepted"] == 3
            assert result["rejected"] == 0

            # Step 2: Verify raw data landed in TimescaleDB
            count = db.session.execute(
                text(
                    "SELECT count(*) FROM metric_events"
                    " WHERE name = 'pipeline_latency'"
                )
            ).scalar()
            db.session.remove()
            assert count == 3

            # Step 3: Refresh continuous aggregates
            refresh_result = refresh_continuous_aggregates.apply().get()
            assert "metrics_1m" in refresh_result["refreshed"]

            # Step 4: Query dashboard via AnalyticsService
            analytics_repo = AnalyticsRepository(db.session)
            cache_repo = CacheRepository(redis_client)
            analytics_svc = AnalyticsService(analytics_repo, cache_repo)

            dashboard = analytics_svc.get_dashboard(
                timerange="1h",
                metrics_filter=["pipeline_latency"],
                granularity="1m",
            )

            assert dashboard["timerange"] == "1h"
            assert dashboard["granularity"] == "1m"
            assert dashboard["summary"]["metrics_count"] >= 1

            series = [
                s for s in dashboard["series"]
                if s["name"] == "pipeline_latency"
            ]
            assert len(series) == 1
            dp = series[0]["datapoints"][0]
            assert dp["avg"] == pytest.approx(200.0, rel=0.01)
            assert dp["min"] == pytest.approx(100.0)
            assert dp["max"] == pytest.approx(300.0)
            assert dp["count"] == 3

            db.session.remove()

    def test_events_to_realtime_cache(
        self,
        app: Flask,
        redis_client: redis_lib.Redis[str],
    ) -> None:
        """Full pipeline: dispatch events → ingestion → realtime cache update."""
        now = datetime.now(UTC)
        tags = {"service": "pipeline-rt"}

        events = [
            {
                "name": "pipeline_rt_metric",
                "value": 50.0,
                "timestamp": (now - timedelta(seconds=30)).isoformat(),
                "tags": tags,
            },
            {
                "name": "pipeline_rt_metric",
                "value": 150.0,
                "timestamp": (now - timedelta(seconds=60)).isoformat(),
                "tags": tags,
            },
        ]

        with app.app_context():
            # Step 1: Ingest events
            svc = MetricsService()
            result = svc.dispatch_events_async(events)
            assert result["accepted"] == 2

            # Step 2: Update realtime cache
            cache_result = update_realtime_cache.apply().get()
            assert cache_result["updated"] >= 1

            # Step 3: Verify Redis
            tags_hash = compute_tags_hash(tags)
            cache_repo = CacheRepository(redis_client)
            cached = cache_repo.get_realtime("pipeline_rt_metric", tags_hash)

            assert cached is not None
            assert float(cached["avg"]) == pytest.approx(100.0, rel=0.01)
            assert float(cached["min"]) == pytest.approx(50.0)
            assert float(cached["max"]) == pytest.approx(150.0)
            assert int(float(cached["count"])) == 2
            assert float(cached["rate_per_sec"]) == pytest.approx(2 / 300, rel=0.01)

            db.session.remove()

    def test_report_from_raw_events(
        self,
        app: Flask,
        redis_client: redis_lib.Redis[str],
    ) -> None:
        """Full pipeline: dispatch events → report query grouped by tag."""
        now = datetime.now(UTC)

        events = [
            {
                "name": "pipeline_rpt",
                "value": 100.0,
                "timestamp": (now - timedelta(seconds=30)).isoformat(),
                "tags": {"endpoint": "/checkout"},
            },
            {
                "name": "pipeline_rpt",
                "value": 200.0,
                "timestamp": (now - timedelta(seconds=40)).isoformat(),
                "tags": {"endpoint": "/checkout"},
            },
            {
                "name": "pipeline_rpt",
                "value": 50.0,
                "timestamp": (now - timedelta(seconds=50)).isoformat(),
                "tags": {"endpoint": "/products"},
            },
        ]

        with app.app_context():
            svc = MetricsService()
            svc.dispatch_events_async(events)

            analytics_repo = AnalyticsRepository(db.session)
            cache_repo = CacheRepository(redis_client)
            analytics_svc = AnalyticsService(analytics_repo, cache_repo)

            report = analytics_svc.get_report(
                metric_name="pipeline_rpt",
                start=now - timedelta(hours=1),
                end=now + timedelta(hours=1),
                group_by="endpoint",
            )

            assert report["metric_type"] == "pipeline_rpt"
            groups = {g["key"]: g["stats"] for g in report["groups"]}
            assert "/checkout" in groups
            assert "/products" in groups
            assert groups["/checkout"]["avg"] == pytest.approx(150.0, rel=0.01)
            assert groups["/checkout"]["count"] == 2
            assert groups["/products"]["count"] == 1

            db.session.remove()
