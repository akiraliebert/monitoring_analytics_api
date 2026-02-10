from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from app.repositories.metrics_repo import MetricsRepository

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


_NOW = datetime.now(tz=UTC).replace(microsecond=0)


def _event(
    name: str = "http_request_duration_ms",
    value: float = 100.0,
    offset_seconds: int = 0,
    tags: dict[str, str] | None = None,
) -> dict[str, object]:
    return {
        "time": _NOW - timedelta(seconds=offset_seconds),
        "name": name,
        "value": value,
        **({"tags": tags} if tags else {}),
    }


def _custom_metric(
    name: str = "orders_total",
    metric_type: str = "counter",
    value: float = 1.0,
    offset_seconds: int = 0,
    tags: dict[str, str] | None = None,
) -> dict[str, object]:
    return {
        "time": _NOW - timedelta(seconds=offset_seconds),
        "name": name,
        "type": metric_type,
        "value": value,
        **({"tags": tags} if tags else {}),
    }


class TestBulkInsertEvents:
    def test_insert_single_event(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        events = [_event(value=42.5)]

        count = repo.bulk_insert_events(events)

        assert count == 1

    def test_insert_batch(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        events = [
            _event(value=10.0, offset_seconds=0),
            _event(value=20.0, offset_seconds=1),
            _event(value=30.0, offset_seconds=2),
        ]

        count = repo.bulk_insert_events(events)

        assert count == 3

    def test_insert_empty_list(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)

        count = repo.bulk_insert_events([])

        assert count == 0

    def test_insert_with_tags(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        events = [
            _event(tags={"service": "api", "endpoint": "/health"}),
        ]

        count = repo.bulk_insert_events(events)

        assert count == 1
        rows = repo.get_raw_events(
            name="http_request_duration_ms",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
        )
        assert rows[0]["tags"] == {"service": "api", "endpoint": "/health"}

    def test_inserted_events_are_readable(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        events = [_event(name="test_readable", value=99.9)]

        repo.bulk_insert_events(events)
        rows = repo.get_raw_events(
            name="test_readable",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
        )

        assert len(rows) == 1
        assert rows[0]["value"] == 99.9
        assert rows[0]["name"] == "test_readable"


class TestBulkInsertCustomMetrics:
    def test_insert_counter(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        metrics = [_custom_metric(name="orders_total", metric_type="counter", value=1)]

        count = repo.bulk_insert_custom_metrics(metrics)

        assert count == 1

    def test_insert_mixed_types(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        metrics = [
            _custom_metric(name="orders_total", metric_type="counter", value=5, offset_seconds=0),
            _custom_metric(
                name="memory_usage_bytes", metric_type="gauge", value=734003200, offset_seconds=1
            ),
            _custom_metric(
                name="response_size_bytes",
                metric_type="histogram",
                value=4096,
                offset_seconds=2,
            ),
        ]

        count = repo.bulk_insert_custom_metrics(metrics)

        assert count == 3

    def test_insert_empty_list(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)

        count = repo.bulk_insert_custom_metrics([])

        assert count == 0


class TestGetRawEvents:
    def test_filter_by_name(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        repo.bulk_insert_events(
            [
                _event(name="metric_a", value=1.0, offset_seconds=0),
                _event(name="metric_b", value=2.0, offset_seconds=1),
                _event(name="metric_a", value=3.0, offset_seconds=2),
            ]
        )

        rows = repo.get_raw_events(
            name="metric_a",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
        )

        assert len(rows) == 2
        assert all(r["name"] == "metric_a" for r in rows)

    def test_filter_by_time_range(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        repo.bulk_insert_events(
            [
                _event(name="time_test", value=1.0, offset_seconds=3600),  # 1h ago
                _event(name="time_test", value=2.0, offset_seconds=1800),  # 30m ago
                _event(name="time_test", value=3.0, offset_seconds=600),  # 10m ago
                _event(name="time_test", value=4.0, offset_seconds=60),  # 1m ago
            ]
        )

        # Query last 20 minutes only
        rows = repo.get_raw_events(
            name="time_test",
            start=_NOW - timedelta(minutes=20),
            end=_NOW + timedelta(minutes=1),
        )

        assert len(rows) == 2
        values = {r["value"] for r in rows}
        assert values == {3.0, 4.0}

    def test_start_inclusive_end_exclusive(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        exact_time = _NOW - timedelta(minutes=5)
        repo.bulk_insert_events(
            [
                {"time": exact_time, "name": "boundary_test", "value": 1.0},
            ]
        )

        # start == exact_time → inclusive → should find it
        rows_incl = repo.get_raw_events(
            name="boundary_test",
            start=exact_time,
            end=exact_time + timedelta(seconds=1),
        )
        assert len(rows_incl) == 1

        # end == exact_time → exclusive → should NOT find it
        rows_excl = repo.get_raw_events(
            name="boundary_test",
            start=exact_time - timedelta(seconds=1),
            end=exact_time,
        )
        assert len(rows_excl) == 0

    def test_filter_by_tags_containment(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        repo.bulk_insert_events(
            [
                _event(
                    name="tag_test",
                    value=1.0,
                    offset_seconds=0,
                    tags={"service": "api", "endpoint": "/health"},
                ),
                _event(
                    name="tag_test",
                    value=2.0,
                    offset_seconds=1,
                    tags={"service": "api", "endpoint": "/checkout"},
                ),
                _event(
                    name="tag_test",
                    value=3.0,
                    offset_seconds=2,
                    tags={"service": "worker"},
                ),
            ]
        )

        rows = repo.get_raw_events(
            name="tag_test",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
            tags_filter={"service": "api"},
        )

        assert len(rows) == 2
        assert all(r["tags"]["service"] == "api" for r in rows)

    def test_filter_by_multiple_tags(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        repo.bulk_insert_events(
            [
                _event(
                    name="multi_tag",
                    value=1.0,
                    offset_seconds=0,
                    tags={"service": "api", "region": "eu"},
                ),
                _event(
                    name="multi_tag",
                    value=2.0,
                    offset_seconds=1,
                    tags={"service": "api", "region": "us"},
                ),
            ]
        )

        rows = repo.get_raw_events(
            name="multi_tag",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
            tags_filter={"service": "api", "region": "eu"},
        )

        assert len(rows) == 1
        assert rows[0]["value"] == 1.0

    def test_no_tags_filter_returns_all(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        repo.bulk_insert_events(
            [
                _event(name="no_filter", value=1.0, offset_seconds=0, tags={"a": "1"}),
                _event(name="no_filter", value=2.0, offset_seconds=1),
            ]
        )

        rows = repo.get_raw_events(
            name="no_filter",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
        )

        assert len(rows) == 2

    def test_ordered_by_time_descending(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        repo.bulk_insert_events(
            [
                _event(name="order_test", value=1.0, offset_seconds=100),  # oldest
                _event(name="order_test", value=2.0, offset_seconds=50),
                _event(name="order_test", value=3.0, offset_seconds=10),  # newest
            ]
        )

        rows = repo.get_raw_events(
            name="order_test",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
        )

        values = [r["value"] for r in rows]
        assert values == [3.0, 2.0, 1.0]

    def test_limit(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        repo.bulk_insert_events(
            [_event(name="limit_test", value=float(i), offset_seconds=i) for i in range(5)]
        )

        rows = repo.get_raw_events(
            name="limit_test",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
            limit=2,
        )

        assert len(rows) == 2

    def test_offset(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        repo.bulk_insert_events(
            [_event(name="offset_test", value=float(i), offset_seconds=i) for i in range(5)]
        )

        all_rows = repo.get_raw_events(
            name="offset_test",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
        )
        offset_rows = repo.get_raw_events(
            name="offset_test",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
            offset=2,
        )

        assert len(offset_rows) == 3
        assert offset_rows[0] == all_rows[2]

    def test_empty_result(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)

        rows = repo.get_raw_events(
            name="nonexistent_metric",
            start=_NOW - timedelta(hours=1),
            end=_NOW + timedelta(hours=1),
        )

        assert rows == []


class TestGetMetricNames:
    def test_returns_unique_names(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        repo.bulk_insert_events(
            [
                _event(name="metric_x", offset_seconds=0),
                _event(name="metric_y", offset_seconds=1),
                _event(name="metric_x", offset_seconds=2),  # duplicate name
                _event(name="metric_z", offset_seconds=3),
            ]
        )

        names = repo.get_metric_names()

        assert names == ["metric_x", "metric_y", "metric_z"]

    def test_sorted_alphabetically(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)
        repo.bulk_insert_events(
            [
                _event(name="cpu_usage", offset_seconds=0),
                _event(name="api_latency", offset_seconds=1),
                _event(name="memory_usage", offset_seconds=2),
            ]
        )

        names = repo.get_metric_names()

        assert names == sorted(names)

    def test_empty_table(self, db_session: Session) -> None:
        repo = MetricsRepository(db_session)

        names = repo.get_metric_names()

        assert names == []
