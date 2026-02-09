from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import bindparam, text

from app.common.time_utils import auto_granularity, parse_timerange

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

# Mapping: granularity -> (source_view, has_percentiles)
_GRANULARITY_SOURCE: dict[str, tuple[str, bool]] = {
    "1m": ("metrics_1m", True),
    "5m": ("metrics_1m", True),  # re-bucketed from 1m data
    "1h": ("metrics_1h", False),
    "1d": ("metrics_1d", False),
}

_GRANULARITY_INTERVAL: dict[str, str] = {
    "1m": "1 minute",
    "5m": "5 minutes",
    "1h": "1 hour",
    "1d": "1 day",
}

_REALTIME_WINDOW = timedelta(minutes=5)
_TREND_THRESHOLD = 0.05  # 5% change triggers up/down trend

# Alert rule window → timedelta
_ALERT_WINDOW: dict[str, timedelta] = {
    "1m": timedelta(minutes=1),
    "5m": timedelta(minutes=5),
    "15m": timedelta(minutes=15),
    "1h": timedelta(hours=1),
}

# Aggregation function → SQL expression (applied to metric_events.value)
_AGGREGATION_SQL: dict[str, str] = {
    "avg": "avg(value)",
    "min": "min(value)",
    "max": "max(value)",
    "sum": "sum(value)",
    "count": "count(*)::double precision",
    "p95": "approx_percentile(0.95, percentile_agg(value))",
    "p99": "approx_percentile(0.99, percentile_agg(value))",
}


class AnalyticsRepository:
    """Data access layer for analytics queries on TimescaleDB continuous aggregates."""

    def __init__(self, session: Session) -> None:
        self._session = session

    # ── Dashboard ────────────────────────────────────────────────────────

    def get_dashboard_data(
        self,
        timerange: str,
        metrics_filter: list[str] | None = None,
        tags_filter: dict[str, str] | None = None,
        granularity: str | None = None,
    ) -> list[dict[str, Any]]:
        """Query time series data from the appropriate continuous aggregate.

        Selects the source view based on granularity:
        - 1m -> metrics_1m (has p95/p99)
        - 5m -> metrics_1m re-bucketed (has p95/p99, approximated)
        - 1h -> metrics_1h (no p95/p99)
        - 1d -> metrics_1d (no p95/p99)

        Returns:
            List of datapoint dicts ordered by name, tags, timestamp.
            Each dict has: timestamp, name, tags, avg, min, max, p95, p99, count.
        """
        if granularity is None:
            granularity = auto_granularity(timerange)

        td = parse_timerange(timerange)
        end = datetime.now(UTC)
        start = end - td

        source, has_percentiles = _GRANULARITY_SOURCE[granularity]
        interval = _GRANULARITY_INTERVAL[granularity]
        needs_rebucket = granularity == "5m"

        return self._query_timeseries(
            source=source,
            interval=interval,
            start=start,
            end=end,
            has_percentiles=has_percentiles,
            needs_rebucket=needs_rebucket,
            metrics_filter=metrics_filter,
            tags_filter=tags_filter,
        )

    # ── Reports ──────────────────────────────────────────────────────────

    def get_report(
        self,
        metric_name: str,
        start: datetime,
        end: datetime,
        group_by: str | None = None,
        page: int = 1,
        per_page: int = 50,
    ) -> dict[str, Any]:
        """Generate an aggregated report for a metric, optionally grouped by tag.

        Source selection based on time range length:
        - <= 7 days: raw metric_events (true percentiles via percentile_agg)
        - <= 30 days: metrics_1m (has p95/p99, approximated)
        - <= 365 days: metrics_1h (no percentiles)
        - > 365 days: metrics_1d (no percentiles)

        Returns:
            Dict with ``groups`` (list of stat dicts) and ``total`` (group count).
        """
        range_seconds = (end - start).total_seconds()
        source, has_pct = _source_for_range(range_seconds)

        offset = (page - 1) * per_page
        params: dict[str, Any] = {
            "metric_name": metric_name,
            "start": start,
            "end": end,
            "limit": per_page,
            "offset": offset,
        }

        if source == "metric_events":
            return self._report_from_raw(params, group_by)
        return self._report_from_aggregate(source, params, group_by, has_pct)

    # ── Realtime ─────────────────────────────────────────────────────────

    def get_realtime_data(
        self,
        metrics_filter: list[str] | None = None,
        tags_filter: dict[str, str] | None = None,
    ) -> list[dict[str, Any]]:
        """Query realtime metrics from raw metric_events (last 5 minutes).

        Compares current 5-minute window with previous 5 minutes to determine trend.

        Returns:
            List of dicts with: name, tags, avg, min, max, count, rate_per_sec, trend.
        """
        now = datetime.now(UTC)
        current_start = now - _REALTIME_WINDOW
        prev_start = current_start - _REALTIME_WINDOW
        window_seconds = _REALTIME_WINDOW.total_seconds()

        params: dict[str, Any] = {
            "prev_start": prev_start,
            "current_start": current_start,
            "end": now,
        }
        conditions = ["time >= :prev_start", "time < :end"]

        if metrics_filter:
            conditions.append("name IN :metrics")
            params["metrics"] = metrics_filter

        if tags_filter:
            conditions.append("tags @> CAST(:tags_filter AS jsonb)")
            params["tags_filter"] = json.dumps(tags_filter)

        where = " AND ".join(conditions)

        sql = f"""
            SELECT
                name,
                tags,
                avg(CASE WHEN time >= :current_start THEN value END) AS avg,
                min(CASE WHEN time >= :current_start THEN value END) AS min,
                max(CASE WHEN time >= :current_start THEN value END) AS max,
                count(CASE WHEN time >= :current_start THEN 1 END) AS count,
                count(CASE WHEN time >= :current_start THEN 1 END)::double precision
                    / {window_seconds} AS rate_per_sec,
                avg(CASE WHEN time < :current_start THEN value END) AS prev_avg
            FROM metric_events
            WHERE {where}
            GROUP BY name, tags
            HAVING count(CASE WHEN time >= :current_start THEN 1 END) > 0
            ORDER BY name, tags
        """

        stmt = text(sql)
        if metrics_filter:
            stmt = stmt.bindparams(bindparam("metrics", expanding=True))

        result = self._session.execute(stmt, params)
        rows = []
        for row in result.all():
            m = dict(row._mapping)
            prev_avg = m.pop("prev_avg")
            m["trend"] = _compute_trend(m["avg"], prev_avg)
            rows.append(m)
        return rows

    # ── Alert aggregate ──────────────────────────────────────────────────

    def get_metric_aggregate(
        self,
        metric_name: str,
        aggregation: str,
        window: str,
        tags_filter: dict[str, str] | None = None,
    ) -> float | None:
        """Query a single aggregated value for a metric over a recent time window.

        Always queries raw ``metric_events`` (all alert windows are within the
        7-day raw data retention). This gives true percentiles via
        ``percentile_agg`` from timescaledb_toolkit.

        Returns:
            Aggregated value as float, or ``None`` if no data matched.
        """
        td = _ALERT_WINDOW.get(window)
        if td is None:
            return None

        agg_expr = _AGGREGATION_SQL.get(aggregation)
        if agg_expr is None:
            return None

        now = datetime.now(UTC)
        start = now - td

        params: dict[str, Any] = {
            "metric_name": metric_name,
            "start": start,
            "end": now,
        }
        conditions = ["name = :metric_name", "time >= :start", "time < :end"]

        if tags_filter:
            conditions.append("tags @> CAST(:tags_filter AS jsonb)")
            params["tags_filter"] = json.dumps(tags_filter)

        where = " AND ".join(conditions)

        sql = f"""
            SELECT {agg_expr} AS agg_value
            FROM metric_events
            WHERE {where}
        """

        result = self._session.execute(text(sql), params)
        value = result.scalar()
        return float(value) if value is not None else None

    # ── Private helpers ──────────────────────────────────────────────────

    def _query_timeseries(
        self,
        *,
        source: str,
        interval: str,
        start: datetime,
        end: datetime,
        has_percentiles: bool,
        needs_rebucket: bool,
        metrics_filter: list[str] | None,
        tags_filter: dict[str, str] | None,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"start": start, "end": end}
        conditions = ["bucket >= :start", "bucket < :end"]

        if metrics_filter:
            conditions.append("name IN :metrics")
            params["metrics"] = metrics_filter

        if tags_filter:
            conditions.append("tags @> CAST(:tags_filter AS jsonb)")
            params["tags_filter"] = json.dumps(tags_filter)

        where = " AND ".join(conditions)

        if needs_rebucket:
            pct_cols = _rebucket_pct_cols(has_percentiles)
            sql = f"""
                SELECT
                    time_bucket('{interval}', bucket) AS timestamp,
                    name,
                    tags,
                    sum(avg_value * sample_count)
                        / NULLIF(sum(sample_count), 0) AS avg,
                    min(min_value) AS min,
                    max(max_value) AS max,
                    {pct_cols},
                    sum(sample_count) AS count
                FROM {source}
                WHERE {where}
                GROUP BY time_bucket('{interval}', bucket), name, tags
                ORDER BY name, tags, timestamp
            """
        else:
            pct_cols = _direct_pct_cols(has_percentiles)
            sql = f"""
                SELECT
                    bucket AS timestamp,
                    name,
                    tags,
                    avg_value AS avg,
                    min_value AS min,
                    max_value AS max,
                    {pct_cols},
                    sample_count AS count
                FROM {source}
                WHERE {where}
                ORDER BY name, tags, bucket
            """

        stmt = text(sql)
        if metrics_filter:
            stmt = stmt.bindparams(bindparam("metrics", expanding=True))

        result = self._session.execute(stmt, params)
        return [dict(row._mapping) for row in result.all()]

    def _report_from_raw(
        self,
        params: dict[str, Any],
        group_by: str | None,
    ) -> dict[str, Any]:
        """Build report from raw metric_events (true percentiles)."""
        conditions = [
            "name = :metric_name",
            "time >= :start",
            "time < :end",
        ]
        pct_select = (
            "approx_percentile(0.95, percentile_agg(value)) AS p95,\n"
            "                approx_percentile(0.99, percentile_agg(value)) AS p99"
        )

        if group_by:
            params["group_by_key"] = group_by
            conditions.append("tags ? :group_by_key")
            where = " AND ".join(conditions)

            count_sql = f"""
                SELECT count(DISTINCT tags->>:group_by_key)
                FROM metric_events
                WHERE {where}
            """
            total = self._session.execute(text(count_sql), params).scalar() or 0

            sql = f"""
                SELECT
                    tags->>:group_by_key AS key,
                    avg(value) AS avg,
                    min(value) AS min,
                    max(value) AS max,
                    {pct_select},
                    count(*) AS count
                FROM metric_events
                WHERE {where}
                GROUP BY tags->>:group_by_key
                ORDER BY tags->>:group_by_key
                LIMIT :limit OFFSET :offset
            """
        else:
            where = " AND ".join(conditions)

            count_sql = f"""
                SELECT CASE WHEN EXISTS (
                    SELECT 1 FROM metric_events WHERE {where}
                ) THEN 1 ELSE 0 END
            """
            total = self._session.execute(text(count_sql), params).scalar() or 0

            sql = f"""
                SELECT
                    NULL AS key,
                    avg(value) AS avg,
                    min(value) AS min,
                    max(value) AS max,
                    {pct_select},
                    count(*) AS count
                FROM metric_events
                WHERE {where}
                HAVING count(*) > 0
            """

        result = self._session.execute(text(sql), params)
        groups = [dict(row._mapping) for row in result.all()]
        return {"groups": groups, "total": total}

    def _report_from_aggregate(
        self,
        source: str,
        params: dict[str, Any],
        group_by: str | None,
        has_pct: bool,
    ) -> dict[str, Any]:
        """Build report from a continuous aggregate view."""
        conditions = [
            "name = :metric_name",
            "bucket >= :start",
            "bucket < :end",
        ]

        if has_pct:
            pct_select = (
                "sum(p95 * sample_count)"
                " / NULLIF(sum(sample_count), 0) AS p95,\n"
                "                sum(p99 * sample_count)"
                " / NULLIF(sum(sample_count), 0) AS p99"
            )
        else:
            pct_select = (
                "NULL::double precision AS p95,\n"
                "                NULL::double precision AS p99"
            )

        if group_by:
            params["group_by_key"] = group_by
            conditions.append("tags ? :group_by_key")
            where = " AND ".join(conditions)

            count_sql = f"""
                SELECT count(DISTINCT tags->>:group_by_key)
                FROM {source}
                WHERE {where}
            """
            total = self._session.execute(text(count_sql), params).scalar() or 0

            sql = f"""
                SELECT
                    tags->>:group_by_key AS key,
                    sum(avg_value * sample_count)
                        / NULLIF(sum(sample_count), 0) AS avg,
                    min(min_value) AS min,
                    max(max_value) AS max,
                    {pct_select},
                    sum(sample_count) AS count
                FROM {source}
                WHERE {where}
                GROUP BY tags->>:group_by_key
                ORDER BY tags->>:group_by_key
                LIMIT :limit OFFSET :offset
            """
        else:
            where = " AND ".join(conditions)

            count_sql = f"""
                SELECT CASE WHEN EXISTS (
                    SELECT 1 FROM {source} WHERE {where}
                ) THEN 1 ELSE 0 END
            """
            total = self._session.execute(text(count_sql), params).scalar() or 0

            sql = f"""
                SELECT
                    NULL AS key,
                    sum(avg_value * sample_count)
                        / NULLIF(sum(sample_count), 0) AS avg,
                    min(min_value) AS min,
                    max(max_value) AS max,
                    {pct_select},
                    sum(sample_count) AS count
                FROM {source}
                WHERE {where}
                HAVING sum(sample_count) > 0
            """

        result = self._session.execute(text(sql), params)
        groups = [dict(row._mapping) for row in result.all()]
        return {"groups": groups, "total": total}


# ── Module-level helpers ─────────────────────────────────────────────────


def _source_for_range(range_seconds: float) -> tuple[str, bool]:
    """Select best data source based on time range length.

    Returns:
        ``(source_name, has_percentiles)``
    """
    if range_seconds <= 7 * 86400:  # raw data retention: 7 days
        return "metric_events", True
    if range_seconds <= 30 * 86400:  # metrics_1m retention: 30 days
        return "metrics_1m", True
    if range_seconds <= 365 * 86400:  # metrics_1h retention: 365 days
        return "metrics_1h", False
    return "metrics_1d", False


def _compute_trend(current_avg: float | None, prev_avg: float | None) -> str:
    if current_avg is None or prev_avg is None or prev_avg == 0:
        return "stable"
    change = (current_avg - prev_avg) / abs(prev_avg)
    if change > _TREND_THRESHOLD:
        return "up"
    if change < -_TREND_THRESHOLD:
        return "down"
    return "stable"


def _rebucket_pct_cols(has_percentiles: bool) -> str:
    if has_percentiles:
        return (
            "sum(p95 * sample_count)"
            " / NULLIF(sum(sample_count), 0) AS p95,\n"
            "                    sum(p99 * sample_count)"
            " / NULLIF(sum(sample_count), 0) AS p99"
        )
    return (
        "NULL::double precision AS p95,\n"
        "                    NULL::double precision AS p99"
    )


def _direct_pct_cols(has_percentiles: bool) -> str:
    if has_percentiles:
        return "p95, p99"
    return "NULL::double precision AS p95, NULL::double precision AS p99"
