from __future__ import annotations

import hashlib
import json
import math
from datetime import UTC, datetime
from itertools import groupby
from operator import itemgetter
from typing import TYPE_CHECKING, Any

from app.common.exceptions import ValidationError
from app.common.pagination import DEFAULT_PER_PAGE, PaginationMeta, validate_pagination
from app.common.time_utils import (
    VALID_GRANULARITIES,
    auto_granularity,
    parse_timerange,
    validate_time_range,
)

if TYPE_CHECKING:
    from app.repositories.analytics_repo import AnalyticsRepository
    from app.repositories.cache_repo import CacheRepository

# Cache TTL per timerange (seconds).
# Short ranges change fast → short TTL; long ranges are more stable → longer TTL.
_DASHBOARD_TTL: dict[str, int] = {
    "1h": 60,
    "6h": 60,
    "24h": 120,
    "7d": 300,
    "30d": 300,
    "90d": 300,
}
_REPORT_TTL = 300  # 5 minutes
_REALTIME_TTL = 15  # 15 seconds — balance between freshness and DB load


class AnalyticsService:
    """Business logic for analytics: dashboards, reports, and realtime metrics."""

    def __init__(
        self,
        analytics_repo: AnalyticsRepository,
        cache_repo: CacheRepository,
    ) -> None:
        self._analytics = analytics_repo
        self._cache = cache_repo

    @classmethod
    def create(cls) -> AnalyticsService:
        from app.extensions import db, redis_client
        from app.repositories.analytics_repo import AnalyticsRepository as AnalyticsRepo
        from app.repositories.cache_repo import CacheRepository as CacheRepo

        return cls(
            AnalyticsRepo(db.session),  # type: ignore[arg-type]
            CacheRepo(redis_client.client),
        )

    # ── Dashboard ────────────────────────────────────────────────────────

    def get_dashboard(
        self,
        timerange: str,
        metrics_filter: list[str] | None = None,
        tags_filter: dict[str, str] | None = None,
        granularity: str | None = None,
    ) -> dict[str, Any]:
        """Return aggregated time series data for a dashboard view."""
        td = parse_timerange(timerange)  # validates timerange

        if granularity is not None and granularity not in VALID_GRANULARITIES:
            allowed = ", ".join(sorted(VALID_GRANULARITIES))
            raise ValidationError(
                f"Invalid granularity: '{granularity}'",
                details=[{"field": "granularity", "message": f"Must be one of: {allowed}"}],
            )

        resolved = granularity or auto_granularity(timerange)

        cache_key = _cache_key(
            "cache:dashboard",
            timerange,
            metrics_filter,
            tags_filter,
            resolved,
        )
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        end = datetime.now(UTC)
        start = end - td

        rows = self._analytics.get_dashboard_data(
            timerange=timerange,
            metrics_filter=metrics_filter,
            tags_filter=tags_filter,
            granularity=resolved,
        )

        series = _group_into_series(rows)
        total_datapoints = sum(len(s["datapoints"]) for s in series)

        result: dict[str, Any] = {
            "timerange": timerange,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "granularity": resolved,
            "series": series,
            "summary": {
                "total_datapoints": total_datapoints,
                "metrics_count": len(series),
            },
        }

        ttl = _DASHBOARD_TTL.get(timerange, 300)
        self._cache.set(cache_key, result, ttl)
        return result

    # ── Reports ──────────────────────────────────────────────────────────

    def get_report(
        self,
        metric_name: str,
        start: datetime,
        end: datetime,
        group_by: str | None = None,
        page: int = 1,
        per_page: int = DEFAULT_PER_PAGE,
    ) -> dict[str, Any]:
        """Return an aggregated report for a specific metric."""
        validate_time_range(start, end)
        validate_pagination(page, per_page)

        cache_key = _cache_key(
            "cache:report",
            metric_name,
            start.isoformat(),
            end.isoformat(),
            group_by,
            str(page),
            str(per_page),
        )
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        data = self._analytics.get_report(
            metric_name=metric_name,
            start=start,
            end=end,
            group_by=group_by,
            page=page,
            per_page=per_page,
        )

        groups = _format_report_groups(data["groups"])
        total: int = data["total"]
        pages = max(1, math.ceil(total / per_page))

        result: dict[str, Any] = {
            "metric_type": metric_name,
            "time_range": {
                "start": start.isoformat(),
                "end": end.isoformat(),
            },
            "group_by": group_by,
            "groups": groups,
            "pagination": PaginationMeta(
                page=page,
                per_page=per_page,
                total=total,
                pages=pages,
            ).to_dict(),
        }

        self._cache.set(cache_key, result, _REPORT_TTL)
        return result

    # ── Realtime ─────────────────────────────────────────────────────────

    def get_realtime(
        self,
        metrics_filter: list[str] | None = None,
        tags_filter: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Return metrics for the last 5 minutes (low latency)."""
        cache_key = _cache_key("cache:realtime", metrics_filter, tags_filter)
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached

        rows = self._analytics.get_realtime_data(
            metrics_filter=metrics_filter,
            tags_filter=tags_filter,
        )

        metrics = _format_realtime_metrics(rows)
        now = datetime.now(UTC)

        result: dict[str, Any] = {
            "window": "5m",
            "updated_at": now.isoformat(),
            "metrics": metrics,
        }

        self._cache.set(cache_key, result, _REALTIME_TTL)
        return result


# ── Module-level helpers ─────────────────────────────────────────────────


def _cache_key(prefix: str, *parts: Any) -> str:
    """Build a deterministic cache key from prefix and arbitrary parts."""
    raw = json.dumps(parts, sort_keys=True, default=str)
    digest = hashlib.md5(raw.encode(), usedforsecurity=False).hexdigest()[:12]
    return f"{prefix}:{digest}"


def _group_into_series(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group flat datapoint rows into series by (name, tags)."""
    series: list[dict[str, Any]] = []
    key_fn = itemgetter("name", "tags")

    for (name, tags), group in groupby(rows, key=key_fn):
        datapoints = []
        for row in group:
            dp: dict[str, Any] = {
                "timestamp": row["timestamp"],
                "avg": row["avg"],
                "min": row["min"],
                "max": row["max"],
                "p95": row["p95"],
                "p99": row["p99"],
                "count": row["count"],
            }
            datapoints.append(dp)

        series.append(
            {
                "name": name,
                "tags": tags if isinstance(tags, dict) else {},
                "datapoints": datapoints,
            }
        )

    return series


def _format_report_groups(raw_groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Reshape flat repo rows into the API response format with nested stats."""
    formatted = []
    for group in raw_groups:
        formatted.append(
            {
                "key": group["key"],
                "stats": {
                    "avg": group["avg"],
                    "min": group["min"],
                    "max": group["max"],
                    "p95": group["p95"],
                    "p99": group["p99"],
                    "count": group["count"],
                },
            }
        )
    return formatted


def _format_realtime_metrics(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Reshape flat repo rows into the realtime API response format."""
    metrics = []
    for row in rows:
        metrics.append(
            {
                "name": row["name"],
                "tags": row["tags"] if isinstance(row["tags"], dict) else {},
                "current": {
                    "avg": row["avg"],
                    "min": row["min"],
                    "max": row["max"],
                    "count": row["count"],
                    "rate_per_sec": row["rate_per_sec"],
                },
                "trend": row["trend"],
            }
        )
    return metrics
