"""Celery tasks for continuous aggregate refresh and realtime cache updates.

``refresh_continuous_aggregates`` periodically refreshes TimescaleDB
continuous aggregate views so that recent raw data is reflected in
pre-aggregated form.

``update_realtime_cache`` queries the last 5 minutes of raw metric events,
computes per-(name, tags) aggregates, and stores them in Redis hashes for
low-latency reads by the ``GET /analytics/realtime`` endpoint.
"""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING

import structlog
from psycopg import OperationalError
from redis import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db, redis_client
from app.repositories.analytics_repo import AnalyticsRepository
from app.repositories.cache_repo import CacheRepository
from app.tasks import celery

if TYPE_CHECKING:
    from celery import Task

logger = structlog.get_logger(__name__)

_AUTORETRY_FOR = (OperationalError, ConnectionError, RedisError, SQLAlchemyError)

# (view_name, refresh_lookback_interval)
# Each interval is intentionally wider than the beat period to ensure overlap
# and avoid gaps in aggregated data.
_AGGREGATE_VIEWS = [
    ("metrics_1m", "2 minutes"),
    ("metrics_1h", "2 hours"),
    ("metrics_1d", "2 days"),
]

_REALTIME_TTL = 300  # 5 minutes


@celery.task(
    bind=True,
    autoretry_for=_AUTORETRY_FOR,
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=5,
    acks_late=True,
    reject_on_worker_lost=True,
)
def refresh_continuous_aggregates(
    self: Task,
) -> dict[str, object]:
    """Refresh TimescaleDB continuous aggregates for recent data.

    Each view is refreshed over a lookback window slightly wider than the
    beat period to guarantee coverage.  Uses an AUTOCOMMIT connection
    because ``CALL refresh_continuous_aggregate(...)`` cannot execute
    inside a transaction block.
    """
    conn = db.engine.connect().execution_options(isolation_level="AUTOCOMMIT")
    refreshed: list[str] = []
    failed: list[str] = []
    try:
        for view, interval in _AGGREGATE_VIEWS:
            try:
                conn.execute(
                    text(
                        f"CALL refresh_continuous_aggregate('{view}',"
                        f" now() - INTERVAL '{interval}', now())"
                    )
                )
                refreshed.append(view)
            except Exception:
                logger.exception("aggregate_refresh_failed", view=view)
                failed.append(view)
    finally:
        conn.close()

    logger.info(
        "continuous_aggregates_refreshed",
        refreshed=refreshed,
        failed=failed,
        task_id=self.request.id,
    )

    if failed:
        raise RuntimeError(f"Failed to refresh continuous aggregates: {', '.join(failed)}")

    return {"refreshed": refreshed}


@celery.task(
    bind=True,
    autoretry_for=_AUTORETRY_FOR,
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=5,
    acks_late=True,
    reject_on_worker_lost=True,
)
def update_realtime_cache(
    self: Task,
) -> dict[str, object]:
    """Populate Redis realtime cache from raw metric events.

    Queries the last 10 minutes of ``metric_events`` (current + previous
    5-minute window for trend detection), computes aggregates per unique
    ``(name, tags)`` pair, and writes each entry to a Redis hash at
    ``realtime:{name}:{tags_hash}`` with a 5-minute TTL.
    """
    analytics_repo = AnalyticsRepository(db.session)  # type: ignore[arg-type]
    cache_repo = CacheRepository(redis_client.client)

    rows = analytics_repo.get_realtime_data()

    for row in rows:
        tags = row["tags"] if isinstance(row["tags"], dict) else {}
        tags_hash = compute_tags_hash(tags)
        data: dict[str, str | int | float] = {
            "avg": row["avg"],
            "min": row["min"],
            "max": row["max"],
            "count": row["count"],
            "rate_per_sec": row["rate_per_sec"],
            "trend": row["trend"],
        }
        cache_repo.set_realtime(row["name"], tags_hash, data, ttl=_REALTIME_TTL)

    logger.info(
        "realtime_cache_updated",
        metrics_count=len(rows),
        task_id=self.request.id,
    )
    return {"updated": len(rows)}


def compute_tags_hash(tags: dict[str, object]) -> str:
    """Compute a deterministic short hash for a tags dictionary."""
    raw = json.dumps(tags, sort_keys=True, default=str)
    return hashlib.md5(raw.encode(), usedforsecurity=False).hexdigest()[:12]
