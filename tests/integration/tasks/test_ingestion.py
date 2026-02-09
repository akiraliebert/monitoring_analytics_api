from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING
from unittest.mock import patch

from sqlalchemy import select, text

from app.models.custom_metric import CustomMetric
from app.models.metric_event import MetricEvent
from app.services.metrics_service import _rows_to_json, rows_from_json
from app.tasks.ingestion import process_custom_metrics, process_events_batch

if TYPE_CHECKING:
    from flask import Flask
    from sqlalchemy.orm import Session


_NOW = datetime.now(tz=UTC).replace(microsecond=0)


def _make_event_rows(
    count: int = 1,
    name: str = "http_request_duration_ms",
    base_value: float = 100.0,
    tags: dict[str, str] | None = None,
) -> list[dict[str, object]]:
    """Create pre-validated event rows in JSON-serialisable form (ISO timestamps)."""
    rows = []
    for i in range(count):
        row: dict[str, object] = {
            "time": (_NOW - timedelta(seconds=i)).isoformat(),
            "name": name,
            "value": base_value + i,
        }
        if tags:
            row["tags"] = tags
        rows.append(row)
    return rows


def _make_custom_metric_rows(
    count: int = 1,
    name: str = "orders_total",
    metric_type: str = "counter",
    base_value: float = 1.0,
    tags: dict[str, str] | None = None,
) -> list[dict[str, object]]:
    """Create pre-validated custom metric rows in JSON-serialisable form."""
    rows = []
    for i in range(count):
        row: dict[str, object] = {
            "time": (_NOW - timedelta(seconds=i)).isoformat(),
            "name": name,
            "type": metric_type,
            "value": base_value + i,
        }
        if tags:
            row["tags"] = tags
        rows.append(row)
    return rows


class TestProcessEventsBatch:
    """Integration tests for the process_events_batch Celery task.

    CELERY_TASK_ALWAYS_EAGER=True in TestingConfig makes tasks run
    synchronously within the calling process.
    """

    def test_writes_single_event_to_db(self, app: Flask, db_session: Session) -> None:
        events = _make_event_rows(count=1, name="task_test_single")

        result = process_events_batch.apply(args=[events]).get()

        assert result["inserted"] == 1
        rows = db_session.execute(
            select(MetricEvent.name, MetricEvent.value).where(
                MetricEvent.name == "task_test_single"
            )
        ).all()
        assert len(rows) == 1
        assert rows[0].value == 100.0

    def test_writes_batch_to_db(self, app: Flask, db_session: Session) -> None:
        events = _make_event_rows(count=5, name="task_test_batch")

        result = process_events_batch.apply(args=[events]).get()

        assert result["inserted"] == 5
        count = db_session.execute(
            text("SELECT count(*) FROM metric_events WHERE name = 'task_test_batch'")
        ).scalar()
        assert count == 5

    def test_preserves_tags(self, app: Flask, db_session: Session) -> None:
        events = _make_event_rows(
            count=1,
            name="task_test_tags",
            tags={"service": "payment-api", "endpoint": "/checkout"},
        )

        process_events_batch.apply(args=[events]).get()

        row = db_session.execute(
            select(MetricEvent.tags).where(MetricEvent.name == "task_test_tags")
        ).scalar_one()
        assert row == {"service": "payment-api", "endpoint": "/checkout"}

    def test_empty_batch_returns_zero(self, app: Flask) -> None:
        result = process_events_batch.apply(args=[[]]).get()

        assert result["inserted"] == 0

    def test_retries_on_operational_error(self, app: Flask) -> None:
        """Verify task retry is triggered on a transient DB error."""
        from psycopg import OperationalError

        events = _make_event_rows(count=1, name="retry_test")

        with patch(
            "app.tasks.ingestion.MetricsRepository.bulk_insert_events",
            side_effect=[OperationalError("connection lost"), 1],
        ) as mock_insert:
            result = process_events_batch.apply(args=[events]).get()

        assert mock_insert.call_count == 2
        assert result["inserted"] == 1


class TestProcessCustomMetrics:
    def test_writes_counter_metric(self, app: Flask, db_session: Session) -> None:
        metrics = _make_custom_metric_rows(
            count=1, name="task_test_counter", metric_type="counter", base_value=42.0
        )

        result = process_custom_metrics.apply(args=[metrics]).get()

        assert result["inserted"] == 1
        row = db_session.execute(
            select(CustomMetric.value, CustomMetric.type).where(
                CustomMetric.name == "task_test_counter"
            )
        ).one()
        assert row.value == 42.0
        assert row.type == "counter"

    def test_writes_gauge_metric(self, app: Flask, db_session: Session) -> None:
        metrics = _make_custom_metric_rows(
            count=1, name="task_test_gauge", metric_type="gauge", base_value=734003200.0
        )

        result = process_custom_metrics.apply(args=[metrics]).get()

        assert result["inserted"] == 1

    def test_writes_batch_of_mixed_types(self, app: Flask, db_session: Session) -> None:
        metrics = [
            {
                "time": _NOW.isoformat(),
                "name": "task_mixed_counter",
                "type": "counter",
                "value": 1.0,
            },
            {
                "time": (_NOW - timedelta(seconds=1)).isoformat(),
                "name": "task_mixed_gauge",
                "type": "gauge",
                "value": -20.5,
            },
            {
                "time": (_NOW - timedelta(seconds=2)).isoformat(),
                "name": "task_mixed_histogram",
                "type": "histogram",
                "value": 4096.0,
            },
        ]

        result = process_custom_metrics.apply(args=[metrics]).get()

        assert result["inserted"] == 3

    def test_empty_batch_returns_zero(self, app: Flask) -> None:
        result = process_custom_metrics.apply(args=[[]]).get()

        assert result["inserted"] == 0

    def test_retries_on_operational_error(self, app: Flask) -> None:
        from psycopg import OperationalError

        metrics = _make_custom_metric_rows(count=1, name="retry_custom_test")

        with patch(
            "app.tasks.ingestion.MetricsRepository.bulk_insert_custom_metrics",
            side_effect=[OperationalError("connection lost"), 1],
        ) as mock_insert:
            result = process_custom_metrics.apply(args=[metrics]).get()

        assert mock_insert.call_count == 2
        assert result["inserted"] == 1


class TestRowsSerialization:
    """Verify datetime round-trip through JSON serialization."""

    def test_datetime_roundtrip(self) -> None:
        original = [{"time": _NOW, "name": "test", "value": 1.0}]
        serialized = _rows_to_json(original)
        deserialized = rows_from_json(serialized)

        assert deserialized[0]["time"] == _NOW
        assert isinstance(deserialized[0]["time"], datetime)

    def test_preserves_non_datetime_fields(self) -> None:
        original = [
            {"time": _NOW, "name": "metric_a", "type": "counter", "value": 42.0, "tags": {"a": "b"}}
        ]
        serialized = _rows_to_json(original)
        deserialized = rows_from_json(serialized)

        assert deserialized[0]["name"] == "metric_a"
        assert deserialized[0]["type"] == "counter"
        assert deserialized[0]["value"] == 42.0
        assert deserialized[0]["tags"] == {"a": "b"}
