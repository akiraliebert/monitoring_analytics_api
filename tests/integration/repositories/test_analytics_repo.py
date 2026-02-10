from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session as SASession

from app.extensions import db
from app.repositories.analytics_repo import AnalyticsRepository, _compute_trend
from app.repositories.metrics_repo import MetricsRepository

if TYPE_CHECKING:
    from collections.abc import Generator

    from flask import Flask
    from sqlalchemy.orm import Session


_NOW = datetime.now(tz=UTC).replace(microsecond=0)


# ── Helpers ──────────────────────────────────────────────────────────────


def _event(
    name: str = "http_request_duration_ms",
    value: float = 100.0,
    offset_seconds: int = 0,
    tags: dict[str, str] | None = None,
) -> dict[str, Any]:
    return {
        "time": _NOW - timedelta(seconds=offset_seconds),
        "name": name,
        "value": value,
        **({"tags": tags} if tags else {}),
    }


def _fresh_event(
    name: str = "http_request_duration_ms",
    value: float = 100.0,
    offset_seconds: int = 0,
    tags: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Create event with timestamp relative to *current* time (for realtime tests)."""
    return {
        "time": datetime.now(UTC) - timedelta(seconds=offset_seconds),
        "name": name,
        "value": value,
        **({"tags": tags} if tags else {}),
    }


def _insert_events(session: Session, events: list[dict[str, Any]]) -> None:
    repo = MetricsRepository(session)
    repo.bulk_insert_events(events)


def _refresh_aggregates() -> None:
    """Refresh all continuous aggregates using an autocommit connection.

    ``CALL refresh_continuous_aggregate(...)`` cannot run inside a transaction
    block, so we open a dedicated autocommit connection from the engine pool.
    """
    conn = db.engine.connect().execution_options(isolation_level="AUTOCOMMIT")
    try:
        for view in ("metrics_1m", "metrics_1h", "metrics_1d"):
            conn.execute(
                text(
                    f"CALL refresh_continuous_aggregate('{view}',"
                    " '2020-01-01'::timestamptz, '2030-01-01'::timestamptz)"
                )
            )
    finally:
        conn.close()


# ── Fixtures ─────────────────────────────────────────────────────────────


@pytest.fixture()
def committed_session(app: Flask) -> Generator[Session, None, None]:
    """Provide a session that commits data — required for continuous aggregate queries.

    Unlike the regular ``db_session`` (which rolls back), this fixture commits
    inserted data so that ``CALL refresh_continuous_aggregate(...)`` can see it.
    Cleans up by deleting all data and refreshing aggregates in teardown.
    """
    with app.app_context():
        connection = db.engine.connect()
        session = SASession(bind=connection)

        yield session

        session.close()
        connection.close()

        # Cleanup: delete committed data and clear aggregates
        cleanup_conn = db.engine.connect().execution_options(isolation_level="AUTOCOMMIT")
        try:
            cleanup_conn.execute(text("DELETE FROM metric_events"))
            for view in ("metrics_1m", "metrics_1h", "metrics_1d"):
                cleanup_conn.execute(
                    text(
                        f"CALL refresh_continuous_aggregate('{view}',"
                        " '2020-01-01'::timestamptz, '2030-01-01'::timestamptz)"
                    )
                )
        finally:
            cleanup_conn.close()


# ── Tests: get_dashboard_data (continuous aggregates) ────────────────────


class TestGetDashboardData:
    def test_returns_aggregated_datapoints(self, committed_session: Session) -> None:
        """Insert events in the same 1-minute bucket, verify aggregation."""
        base = _NOW.replace(second=0) - timedelta(minutes=5)
        events = [
            {
                "time": base + timedelta(seconds=10),
                "name": "latency",
                "value": 100.0,
                "tags": {"service": "api"},
            },
            {
                "time": base + timedelta(seconds=20),
                "name": "latency",
                "value": 200.0,
                "tags": {"service": "api"},
            },
            {
                "time": base + timedelta(seconds=30),
                "name": "latency",
                "value": 300.0,
                "tags": {"service": "api"},
            },
        ]
        _insert_events(committed_session, events)
        committed_session.commit()
        _refresh_aggregates()

        repo = AnalyticsRepository(committed_session)
        result = repo.get_dashboard_data(timerange="1h", granularity="1m")

        assert len(result) >= 1
        bucket = next(r for r in result if r["name"] == "latency")
        assert bucket["avg"] == pytest.approx(200.0, rel=0.01)
        assert bucket["min"] == pytest.approx(100.0)
        assert bucket["max"] == pytest.approx(300.0)
        assert bucket["count"] == 3
        assert bucket["p95"] is not None
        assert bucket["p99"] is not None

    def test_filters_by_metric_name(self, committed_session: Session) -> None:
        base = _NOW.replace(second=0) - timedelta(minutes=5)
        events = [
            {
                "time": base + timedelta(seconds=5),
                "name": "metric_a",
                "value": 10.0,
                "tags": {"s": "1"},
            },
            {
                "time": base + timedelta(seconds=5),
                "name": "metric_b",
                "value": 20.0,
                "tags": {"s": "1"},
            },
        ]
        _insert_events(committed_session, events)
        committed_session.commit()
        _refresh_aggregates()

        repo = AnalyticsRepository(committed_session)
        result = repo.get_dashboard_data(
            timerange="1h",
            granularity="1m",
            metrics_filter=["metric_a"],
        )

        names = {r["name"] for r in result}
        assert names == {"metric_a"}

    def test_filters_by_tags(self, committed_session: Session) -> None:
        base = _NOW.replace(second=0) - timedelta(minutes=5)
        events = [
            {
                "time": base + timedelta(seconds=5),
                "name": "m",
                "value": 1.0,
                "tags": {"service": "api", "region": "eu"},
            },
            {
                "time": base + timedelta(seconds=6),
                "name": "m",
                "value": 2.0,
                "tags": {"service": "worker", "region": "us"},
            },
        ]
        _insert_events(committed_session, events)
        committed_session.commit()
        _refresh_aggregates()

        repo = AnalyticsRepository(committed_session)
        result = repo.get_dashboard_data(
            timerange="1h",
            granularity="1m",
            tags_filter={"service": "api"},
        )

        assert len(result) == 1
        assert result[0]["tags"]["service"] == "api"

    def test_auto_granularity(self, committed_session: Session) -> None:
        """Without explicit granularity, auto-selects based on timerange."""
        base = _NOW.replace(second=0) - timedelta(minutes=5)
        events = [
            {
                "time": base + timedelta(seconds=5),
                "name": "auto_g",
                "value": 42.0,
                "tags": {"k": "v"},
            },
        ]
        _insert_events(committed_session, events)
        committed_session.commit()
        _refresh_aggregates()

        repo = AnalyticsRepository(committed_session)
        # timerange="1h" -> auto granularity "1m" -> metrics_1m
        result = repo.get_dashboard_data(timerange="1h")

        matched = [r for r in result if r["name"] == "auto_g"]
        assert len(matched) == 1
        assert matched[0]["avg"] == pytest.approx(42.0)

    def test_empty_result(self, committed_session: Session) -> None:
        repo = AnalyticsRepository(committed_session)
        result = repo.get_dashboard_data(
            timerange="1h",
            metrics_filter=["nonexistent_metric"],
        )

        assert result == []


# ── Tests: get_report (raw metric_events for range <= 7 days) ────────────


class TestGetReport:
    def test_groups_by_tag(self, db_session: Session) -> None:
        events = [
            _event(name="rpt", value=100.0, offset_seconds=60, tags={"endpoint": "/checkout"}),
            _event(name="rpt", value=200.0, offset_seconds=61, tags={"endpoint": "/checkout"}),
            _event(name="rpt", value=50.0, offset_seconds=62, tags={"endpoint": "/products"}),
        ]
        _insert_events(db_session, events)

        repo = AnalyticsRepository(db_session)
        result = repo.get_report(
            metric_name="rpt",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
            group_by="endpoint",
        )

        assert result["total"] == 2
        groups = {g["key"]: g for g in result["groups"]}
        assert "/checkout" in groups
        assert "/products" in groups
        assert groups["/checkout"]["avg"] == pytest.approx(150.0)
        assert groups["/checkout"]["count"] == 2
        assert groups["/products"]["avg"] == pytest.approx(50.0)
        assert groups["/products"]["count"] == 1

    def test_no_group_by_returns_overall_stats(self, db_session: Session) -> None:
        events = [
            _event(name="overall", value=10.0, offset_seconds=60),
            _event(name="overall", value=30.0, offset_seconds=61),
        ]
        _insert_events(db_session, events)

        repo = AnalyticsRepository(db_session)
        result = repo.get_report(
            metric_name="overall",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
        )

        assert result["total"] == 1
        assert len(result["groups"]) == 1
        stats = result["groups"][0]
        assert stats["key"] is None
        assert stats["avg"] == pytest.approx(20.0)
        assert stats["min"] == pytest.approx(10.0)
        assert stats["max"] == pytest.approx(30.0)
        assert stats["count"] == 2

    def test_report_has_percentiles_for_raw_source(self, db_session: Session) -> None:
        events = [_event(name="pct_test", value=float(i), offset_seconds=i) for i in range(1, 101)]
        _insert_events(db_session, events)

        repo = AnalyticsRepository(db_session)
        result = repo.get_report(
            metric_name="pct_test",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
        )

        stats = result["groups"][0]
        assert stats["p95"] is not None
        assert stats["p99"] is not None
        # p95 should be around 95 for values 1..100
        assert stats["p95"] == pytest.approx(95.0, abs=5)

    def test_pagination(self, db_session: Session) -> None:
        events = [
            _event(name="pag", value=float(i), offset_seconds=i, tags={"group": f"g{i:02d}"})
            for i in range(1, 6)
        ]
        _insert_events(db_session, events)

        repo = AnalyticsRepository(db_session)
        page1 = repo.get_report(
            metric_name="pag",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
            group_by="group",
            page=1,
            per_page=2,
        )

        assert page1["total"] == 5
        assert len(page1["groups"]) == 2

        page2 = repo.get_report(
            metric_name="pag",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
            group_by="group",
            page=2,
            per_page=2,
        )

        assert len(page2["groups"]) == 2
        keys_p1 = {g["key"] for g in page1["groups"]}
        keys_p2 = {g["key"] for g in page2["groups"]}
        assert keys_p1.isdisjoint(keys_p2)

    def test_empty_result(self, db_session: Session) -> None:
        repo = AnalyticsRepository(db_session)
        result = repo.get_report(
            metric_name="nonexistent",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
        )

        assert result["total"] == 0
        assert result["groups"] == []


# ── Tests: get_realtime_data (raw metric_events) ────────────────────────
# These tests use _fresh_event() so timestamps are relative to the actual
# current time, not the module-level _NOW which drifts during long test runs.


class TestGetRealtimeData:
    def test_returns_recent_data(self, db_session: Session) -> None:
        events = [
            _fresh_event(name="rt_metric", value=100.0, offset_seconds=60, tags={"service": "api"}),
            _fresh_event(
                name="rt_metric", value=200.0, offset_seconds=120, tags={"service": "api"}
            ),
        ]
        _insert_events(db_session, events)

        repo = AnalyticsRepository(db_session)
        result = repo.get_realtime_data()

        matched = [r for r in result if r["name"] == "rt_metric"]
        assert len(matched) == 1
        assert matched[0]["avg"] == pytest.approx(150.0)
        assert matched[0]["min"] == pytest.approx(100.0)
        assert matched[0]["max"] == pytest.approx(200.0)
        assert matched[0]["count"] == 2
        assert matched[0]["rate_per_sec"] == pytest.approx(2 / 300, rel=0.01)

    def test_excludes_old_data(self, db_session: Session) -> None:
        """Data older than 10 minutes should not appear at all."""
        events = [
            _fresh_event(name="old_data", value=999.0, offset_seconds=700),
        ]
        _insert_events(db_session, events)

        repo = AnalyticsRepository(db_session)
        result = repo.get_realtime_data()

        matched = [r for r in result if r["name"] == "old_data"]
        assert matched == []

    def test_trend_up(self, db_session: Session) -> None:
        """Current window significantly higher than previous -> 'up'."""
        events = [
            # Previous window (6-7 min ago)
            _fresh_event(name="trend_up", value=100.0, offset_seconds=400, tags={"s": "1"}),
            # Current window (1 min ago)
            _fresh_event(name="trend_up", value=200.0, offset_seconds=60, tags={"s": "1"}),
        ]
        _insert_events(db_session, events)

        repo = AnalyticsRepository(db_session)
        result = repo.get_realtime_data()

        matched = next(r for r in result if r["name"] == "trend_up")
        assert matched["trend"] == "up"

    def test_trend_down(self, db_session: Session) -> None:
        """Current window significantly lower than previous -> 'down'."""
        events = [
            # Previous window (6-7 min ago)
            _fresh_event(name="trend_down", value=200.0, offset_seconds=400, tags={"s": "1"}),
            # Current window (1 min ago)
            _fresh_event(name="trend_down", value=100.0, offset_seconds=60, tags={"s": "1"}),
        ]
        _insert_events(db_session, events)

        repo = AnalyticsRepository(db_session)
        result = repo.get_realtime_data()

        matched = next(r for r in result if r["name"] == "trend_down")
        assert matched["trend"] == "down"

    def test_trend_stable_no_previous(self, db_session: Session) -> None:
        """No previous window data -> 'stable'."""
        events = [
            _fresh_event(name="trend_stable", value=100.0, offset_seconds=60, tags={"s": "1"}),
        ]
        _insert_events(db_session, events)

        repo = AnalyticsRepository(db_session)
        result = repo.get_realtime_data()

        matched = next(r for r in result if r["name"] == "trend_stable")
        assert matched["trend"] == "stable"

    def test_filters_by_metric_name(self, db_session: Session) -> None:
        events = [
            _fresh_event(name="rt_a", value=1.0, offset_seconds=60, tags={"s": "1"}),
            _fresh_event(name="rt_b", value=2.0, offset_seconds=60, tags={"s": "1"}),
        ]
        _insert_events(db_session, events)

        repo = AnalyticsRepository(db_session)
        result = repo.get_realtime_data(metrics_filter=["rt_a"])

        names = {r["name"] for r in result}
        assert "rt_a" in names
        assert "rt_b" not in names

    def test_filters_by_tags(self, db_session: Session) -> None:
        events = [
            _fresh_event(name="rt_tag", value=1.0, offset_seconds=60, tags={"service": "api"}),
            _fresh_event(name="rt_tag", value=2.0, offset_seconds=61, tags={"service": "worker"}),
        ]
        _insert_events(db_session, events)

        repo = AnalyticsRepository(db_session)
        result = repo.get_realtime_data(tags_filter={"service": "api"})

        assert len(result) == 1
        assert result[0]["tags"]["service"] == "api"


# ── Tests: _compute_trend helper ────────────────────────────────────────


class TestComputeTrend:
    def test_up(self) -> None:
        assert _compute_trend(110.0, 100.0) == "up"

    def test_down(self) -> None:
        assert _compute_trend(90.0, 100.0) == "down"

    def test_stable(self) -> None:
        assert _compute_trend(102.0, 100.0) == "stable"

    def test_none_current(self) -> None:
        assert _compute_trend(None, 100.0) == "stable"

    def test_none_previous(self) -> None:
        assert _compute_trend(100.0, None) == "stable"

    def test_zero_previous(self) -> None:
        assert _compute_trend(100.0, 0.0) == "stable"
