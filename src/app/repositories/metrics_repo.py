from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import insert, select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB

from app.models.custom_metric import CustomMetric
from app.models.metric_event import MetricEvent

if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy.orm import Session


class MetricsRepository:
    """Data access layer for metric events and custom metrics (TimescaleDB hypertables).

    All writes use SQLAlchemy Core API (executemany) — never ``session.add()`` —
    because hypertable models use composite PK with ``implicit_returning=False``.
    """

    def __init__(self, session: Session) -> None:
        self._session = session

    def bulk_insert_events(self, events: list[dict[str, Any]]) -> int:
        """Bulk insert raw metric events into the metric_events hypertable.

        Each dict must contain keys: ``time``, ``name``, ``value``.
        Optional: ``tags`` (defaults to ``{}`` via server default).

        Returns:
            Number of inserted rows.
        """
        if not events:
            return 0
        self._session.execute(insert(MetricEvent), events)
        return len(events)

    def bulk_insert_custom_metrics(self, metrics: list[dict[str, Any]]) -> int:
        """Bulk insert custom metrics into the custom_metrics hypertable.

        Each dict must contain keys: ``time``, ``name``, ``type``, ``value``.
        Optional: ``tags`` (defaults to ``{}`` via server default).

        Returns:
            Number of inserted rows.
        """
        if not metrics:
            return 0
        self._session.execute(insert(CustomMetric), metrics)
        return len(metrics)

    def get_raw_events(
        self,
        name: str,
        start: datetime,
        end: datetime,
        tags_filter: dict[str, str] | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Query raw metric events with filtering.

        Args:
            name: Metric name to filter by.
            start: Start of time range (inclusive).
            end: End of time range (exclusive).
            tags_filter: Optional JSONB containment filter (``tags @> filter``).
            limit: Maximum number of rows to return.
            offset: Number of rows to skip.

        Returns:
            List of event dicts ordered by time descending.
        """
        stmt = (
            select(
                MetricEvent.time,
                MetricEvent.name,
                MetricEvent.value,
                MetricEvent.tags,
            )
            .where(
                MetricEvent.name == name,
                MetricEvent.time >= start,
                MetricEvent.time < end,
            )
            .order_by(MetricEvent.time.desc())
            .limit(limit)
            .offset(offset)
        )

        if tags_filter:
            stmt = stmt.where(
                MetricEvent.tags.op("@>")(type_coerce(tags_filter, JSONB))
            )

        result = self._session.execute(stmt)
        return [dict(row._mapping) for row in result.all()]

    def get_metric_names(self) -> list[str]:
        """Return a sorted list of unique metric event names."""
        stmt = select(MetricEvent.name).distinct().order_by(MetricEvent.name)
        result = self._session.execute(stmt)
        return [row[0] for row in result.all()]
