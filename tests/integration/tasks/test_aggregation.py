from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

import pytest
from sqlalchemy import text

from app.repositories.cache_repo import CacheRepository
from app.repositories.metrics_repo import MetricsRepository
from app.tasks.aggregation import (
    compute_tags_hash,
    refresh_continuous_aggregates,
    update_realtime_cache,
)

if TYPE_CHECKING:
    import redis
    from flask import Flask
    from sqlalchemy.orm import Session


def _insert_and_commit(
    session: Session,
    events: list[dict[str, object]],
) -> None:
    """Insert raw metric events and commit so aggregates can see them."""
    repo = MetricsRepository(session)
    repo.bulk_insert_events(events)  # type: ignore[arg-type]
    session.commit()


class TestRefreshContinuousAggregates:
    """Integration tests for the refresh_continuous_aggregates Celery task."""

    def test_refreshes_and_populates_aggregates(
        self,
        app: Flask,
        committed_session: Session,
    ) -> None:
        """Insert recent events, run the task, verify data in metrics_1m."""
        now = datetime.now(UTC)
        base = now.replace(second=0, microsecond=0) - timedelta(seconds=30)
        events = [
            {"time": base, "name": "agg_test", "value": 100.0, "tags": {"service": "api"}},
            {
                "time": base + timedelta(seconds=5),
                "name": "agg_test",
                "value": 200.0,
                "tags": {"service": "api"},
            },
            {
                "time": base + timedelta(seconds=10),
                "name": "agg_test",
                "value": 300.0,
                "tags": {"service": "api"},
            },
        ]
        _insert_and_commit(committed_session, events)

        result = refresh_continuous_aggregates.apply().get()

        assert result["refreshed"] == ["metrics_1m", "metrics_1h", "metrics_1d"]

        rows = committed_session.execute(
            text(
                "SELECT avg_value, min_value, max_value, sample_count "
                "FROM metrics_1m WHERE name = 'agg_test'"
            )
        ).all()
        assert len(rows) >= 1
        row = rows[0]
        assert row.avg_value == pytest.approx(200.0, rel=0.01)
        assert row.min_value == pytest.approx(100.0)
        assert row.max_value == pytest.approx(300.0)
        assert row.sample_count == 3

    def test_succeeds_on_empty_db(self, app: Flask) -> None:
        """Task should run without errors even when no data exists."""
        result = refresh_continuous_aggregates.apply().get()

        assert result["refreshed"] == ["metrics_1m", "metrics_1h", "metrics_1d"]

    def test_multiple_metrics_in_same_bucket(
        self,
        app: Flask,
        committed_session: Session,
    ) -> None:
        """Different metric names in the same time bucket are aggregated separately."""
        now = datetime.now(UTC)
        base = now.replace(second=0, microsecond=0) - timedelta(seconds=30)
        events = [
            {"time": base, "name": "metric_a", "value": 10.0, "tags": {"k": "v"}},
            {"time": base, "name": "metric_b", "value": 90.0, "tags": {"k": "v"}},
        ]
        _insert_and_commit(committed_session, events)

        refresh_continuous_aggregates.apply().get()

        for name, expected_val in [("metric_a", 10.0), ("metric_b", 90.0)]:
            row = committed_session.execute(
                text("SELECT avg_value FROM metrics_1m WHERE name = :name"),
                {"name": name},
            ).one()
            assert row.avg_value == pytest.approx(expected_val)


class TestUpdateRealtimeCache:
    """Integration tests for the update_realtime_cache Celery task."""

    def test_populates_redis_with_metrics(
        self,
        app: Flask,
        committed_session: Session,
        redis_client: redis.Redis[str],
    ) -> None:
        """Insert fresh events, run task, verify Redis hash contents."""
        now = datetime.now(UTC)
        tags = {"service": "payment-api"}
        events = [
            {
                "time": now - timedelta(seconds=60),
                "name": "rt_task_test",
                "value": 100.0,
                "tags": tags,
            },
            {
                "time": now - timedelta(seconds=90),
                "name": "rt_task_test",
                "value": 200.0,
                "tags": tags,
            },
        ]
        _insert_and_commit(committed_session, events)

        result = update_realtime_cache.apply().get()

        assert result["updated"] >= 1

        tags_hash = compute_tags_hash(tags)
        cache_repo = CacheRepository(redis_client)
        cached = cache_repo.get_realtime("rt_task_test", tags_hash)
        assert cached is not None
        assert float(cached["avg"]) == pytest.approx(150.0, rel=0.01)
        assert float(cached["min"]) == pytest.approx(100.0)
        assert float(cached["max"]) == pytest.approx(200.0)
        assert int(float(cached["count"])) == 2

    def test_sets_ttl_on_redis_keys(
        self,
        app: Flask,
        committed_session: Session,
        redis_client: redis.Redis[str],
    ) -> None:
        """Verify realtime keys have a TTL set."""
        now = datetime.now(UTC)
        tags = {"service": "ttl-test"}
        events = [
            {
                "time": now - timedelta(seconds=30),
                "name": "ttl_metric",
                "value": 42.0,
                "tags": tags,
            },
        ]
        _insert_and_commit(committed_session, events)

        update_realtime_cache.apply().get()

        tags_hash = compute_tags_hash(tags)
        key = f"realtime:ttl_metric:{tags_hash}"
        ttl = redis_client.ttl(key)
        assert 0 < ttl <= 300

    def test_empty_db_produces_no_cache(
        self,
        app: Flask,
        redis_client: redis.Redis[str],
    ) -> None:
        """No data → no Redis entries, no errors."""
        result = update_realtime_cache.apply().get()

        assert result["updated"] == 0

    def test_trend_detection(
        self,
        app: Flask,
        committed_session: Session,
        redis_client: redis.Redis[str],
    ) -> None:
        """Current window significantly higher than previous → trend 'up'."""
        now = datetime.now(UTC)
        tags = {"service": "trend-test"}
        events = [
            # Previous window (6-7 min ago)
            {
                "time": now - timedelta(seconds=400),
                "name": "trend_metric",
                "value": 100.0,
                "tags": tags,
            },
            # Current window (1 min ago)
            {
                "time": now - timedelta(seconds=60),
                "name": "trend_metric",
                "value": 200.0,
                "tags": tags,
            },
        ]
        _insert_and_commit(committed_session, events)

        update_realtime_cache.apply().get()

        tags_hash = compute_tags_hash(tags)
        cached = CacheRepository(redis_client).get_realtime("trend_metric", tags_hash)
        assert cached is not None
        assert cached["trend"] == "up"


class TestComputeTagsHash:
    def test_deterministic(self) -> None:
        tags = {"service": "api", "region": "eu"}
        assert compute_tags_hash(tags) == compute_tags_hash(tags)

    def test_key_order_independent(self) -> None:
        assert compute_tags_hash({"a": "1", "b": "2"}) == compute_tags_hash({"b": "2", "a": "1"})

    def test_different_tags_different_hash(self) -> None:
        assert compute_tags_hash({"a": "1"}) != compute_tags_hash({"a": "2"})

    def test_empty_tags(self) -> None:
        h = compute_tags_hash({})
        assert isinstance(h, str)
        assert len(h) == 12
