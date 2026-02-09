from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import insert, select, type_coerce
from sqlalchemy.dialects.postgresql import JSONB

from app.models.custom_metric import CustomMetric
from app.models.metric_event import MetricEvent

if TYPE_CHECKING:
    from collections.abc import Iterator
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

    def stream_events(
        self,
        name: str,
        start: datetime,
        end: datetime,
        tags_filter: dict[str, str] | None = None,
        columns: list[str] | None = None,
        batch_size: int = 5000,
    ) -> Iterator[list[dict[str, Any]]]:
        """Yield batches of metric events for streaming export.

        Args:
            name: Metric name to filter by.
            start: Start of time range (inclusive).
            end: End of time range (exclusive).
            tags_filter: Optional JSONB containment filter.
            columns: Columns to select. Default: all.
            batch_size: Number of rows per yielded batch.

        Yields:
            Lists of event dicts ordered by time ascending.
        """
        all_columns = {
            "time": MetricEvent.time,
            "name": MetricEvent.name,
            "value": MetricEvent.value,
            "tags": MetricEvent.tags,
        }

        if columns:
            selected = []
            for col in columns:
                if col in all_columns:
                    selected.append(all_columns[col])
                elif col.startswith("tags."):
                    selected.append(
                        MetricEvent.tags[col.removeprefix("tags.")].as_string().label(col)
                    )
            if not selected:
                selected = list(all_columns.values())
        else:
            selected = list(all_columns.values())

        stmt = (
            select(*selected)
            .where(
                MetricEvent.name == name,
                MetricEvent.time >= start,
                MetricEvent.time < end,
            )
            .order_by(MetricEvent.time.asc())
        )

        if tags_filter:
            stmt = stmt.where(
                MetricEvent.tags.op("@>")(type_coerce(tags_filter, JSONB))
            )

        result = self._session.execute(
            stmt,
            execution_options={"stream_results": True, "yield_per": batch_size},
        )

        batch: list[dict[str, Any]] = []
        for row in result:
            batch.append(dict(row._mapping))
            if len(batch) >= batch_size:
                yield batch
                batch = []

        if batch:
            yield batch

    def get_metric_names(self) -> list[str]:
        """Return a sorted list of unique metric event names."""
        stmt = select(MetricEvent.name).distinct().order_by(MetricEvent.name)
        result = self._session.execute(stmt)
        return [row[0] for row in result.all()]
