from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

import structlog

if TYPE_CHECKING:
    from celery import Celery
    from redis import Redis
    from sqlalchemy.orm import Session

log = structlog.get_logger()

APP_VERSION = "1.0.0"


class HealthService:
    """Health checks and internal metrics for the admin endpoints."""

    def __init__(
        self,
        db_session: Session,
        redis_client: Redis,
        celery_app: Celery,
        app_start_time: float,
        retention_raw_days: int = 7,
    ) -> None:
        self._db = db_session
        self._redis = redis_client
        self._celery = celery_app
        self._app_start_time = app_start_time
        self._retention_raw_days = retention_raw_days

    @classmethod
    def create(cls, app_start_time: float, retention_raw_days: int = 7) -> HealthService:
        from app.extensions import db, redis_client
        from app.tasks import celery

        return cls(
            db_session=db.session,  # type: ignore[arg-type]
            redis_client=redis_client.client,
            celery_app=celery,
            app_start_time=app_start_time,
            retention_raw_days=retention_raw_days,
        )

    # ── Health check ──────────────────────────────────────────────────────

    def check_health(self) -> tuple[dict[str, Any], int]:
        """Check health of all dependencies.

        Returns a (response_dict, http_status_code) tuple.
        HTTP 200 when all healthy, 503 when at least one is unhealthy.
        """
        checks: dict[str, dict[str, Any]] = {}

        checks["timescaledb"] = self._check_timescaledb()
        checks["redis"] = self._check_redis()
        checks["celery"] = self._check_celery()

        all_healthy = all(c["status"] == "healthy" for c in checks.values())
        overall_status = "healthy" if all_healthy else "degraded"
        http_code = 200 if all_healthy else 503

        uptime = time.monotonic() - self._app_start_time

        result: dict[str, Any] = {
            "status": overall_status,
            "version": APP_VERSION,
            "uptime_seconds": round(uptime, 1),
            "checks": checks,
        }

        return result, http_code

    # ── Internal metrics ──────────────────────────────────────────────────

    def get_internal_metrics(self) -> dict[str, Any]:
        """Collect internal service metrics for monitoring."""
        return {
            "requests": self._collect_request_metrics(),
            "ingestion": self._collect_ingestion_metrics(),
            "storage": self._collect_storage_metrics(),
            "cache": self._collect_cache_metrics(),
        }

    # ── Private: health check helpers ─────────────────────────────────────

    def _check_timescaledb(self) -> dict[str, Any]:
        from sqlalchemy import text

        try:
            start = time.monotonic()
            self._db.execute(text("SELECT 1"))
            latency_ms = round((time.monotonic() - start) * 1000, 1)
            return {"status": "healthy", "latency_ms": latency_ms}
        except Exception:
            log.warning("timescaledb_health_check_failed", exc_info=True)
            return {"status": "unhealthy", "latency_ms": None}

    def _check_redis(self) -> dict[str, Any]:
        try:
            start = time.monotonic()
            self._redis.ping()
            latency_ms = round((time.monotonic() - start) * 1000, 1)
            return {"status": "healthy", "latency_ms": latency_ms}
        except Exception:
            log.warning("redis_health_check_failed", exc_info=True)
            return {"status": "unhealthy", "latency_ms": None}

    def _check_celery(self) -> dict[str, Any]:
        try:
            inspector = self._celery.control.inspect(timeout=2.0)
            pong = inspector.ping()
            if pong is None:
                return {"status": "unhealthy", "active_workers": 0}
            worker_count = len(pong)
            return {"status": "healthy", "active_workers": worker_count}
        except Exception:
            log.warning("celery_health_check_failed", exc_info=True)
            return {"status": "unhealthy", "active_workers": 0}

    # ── Private: internal metrics helpers ─────────────────────────────────

    def _collect_request_metrics(self) -> dict[str, Any]:
        """Collect request counters from Redis (best-effort)."""
        try:
            total = int(self._redis.get("admin:metrics:requests:total") or 0)  # type: ignore[arg-type]
            by_2xx = int(self._redis.get("admin:metrics:requests:2xx") or 0)  # type: ignore[arg-type]
            by_4xx = int(self._redis.get("admin:metrics:requests:4xx") or 0)  # type: ignore[arg-type]
            by_5xx = int(self._redis.get("admin:metrics:requests:5xx") or 0)  # type: ignore[arg-type]
            avg_latency = float(self._redis.get("admin:metrics:requests:avg_latency_ms") or 0)  # type: ignore[arg-type]
        except Exception:
            log.warning("request_metrics_collection_failed", exc_info=True)
            return {"total": 0, "by_status": {"2xx": 0, "4xx": 0, "5xx": 0}, "avg_latency_ms": 0}

        return {
            "total": total,
            "by_status": {"2xx": by_2xx, "4xx": by_4xx, "5xx": by_5xx},
            "avg_latency_ms": avg_latency,
        }

    def _collect_ingestion_metrics(self) -> dict[str, Any]:
        """Collect ingestion pipeline metrics."""
        try:
            received = int(self._redis.get("admin:metrics:ingestion:received") or 0)  # type: ignore[arg-type]
            processed = int(self._redis.get("admin:metrics:ingestion:processed") or 0)  # type: ignore[arg-type]
            avg_time = float(self._redis.get("admin:metrics:ingestion:avg_processing_time_ms") or 0)  # type: ignore[arg-type]
        except Exception:
            log.warning("ingestion_metrics_collection_failed", exc_info=True)
            received = 0
            processed = 0
            avg_time = 0

        queue_depth = self._get_celery_queue_depth()

        return {
            "events_received_total": received,
            "events_processed_total": processed,
            "queue_depth": queue_depth,
            "avg_processing_time_ms": avg_time,
        }

    def _collect_storage_metrics(self) -> dict[str, Any]:
        """Collect TimescaleDB storage metrics."""
        from sqlalchemy import text

        result: dict[str, Any] = {
            "timescaledb_size_bytes": 0,
            "oldest_datapoint": None,
            "retention_policy": f"{self._retention_raw_days}d",
        }

        try:
            row = self._db.execute(
                text("SELECT pg_database_size(current_database()) AS size")
            ).fetchone()
            if row:
                result["timescaledb_size_bytes"] = row.size
        except Exception:
            log.warning("storage_size_query_failed", exc_info=True)

        try:
            row = self._db.execute(text("SELECT MIN(time) AS oldest FROM metric_events")).fetchone()
            if row and row.oldest is not None:
                result["oldest_datapoint"] = row.oldest.isoformat()
        except Exception:
            log.warning("oldest_datapoint_query_failed", exc_info=True)

        return result

    def _collect_cache_metrics(self) -> dict[str, Any]:
        """Collect Redis cache metrics."""
        result: dict[str, Any] = {
            "redis_memory_bytes": 0,
            "hit_rate": 0.0,
            "keys_count": 0,
        }

        try:
            info: dict[str, Any] = self._redis.info("memory")  # type: ignore[assignment]
            result["redis_memory_bytes"] = info.get("used_memory", 0)
        except Exception:
            log.warning("redis_memory_info_failed", exc_info=True)

        try:
            result["keys_count"] = self._redis.dbsize()
        except Exception:
            log.warning("redis_dbsize_failed", exc_info=True)

        try:
            info_stats: dict[str, Any] = self._redis.info("stats")  # type: ignore[assignment]
            hits = info_stats.get("keyspace_hits", 0)
            misses = info_stats.get("keyspace_misses", 0)
            total = hits + misses
            result["hit_rate"] = round(hits / total, 2) if total > 0 else 0.0
        except Exception:
            log.warning("redis_hit_rate_failed", exc_info=True)

        return result

    def _get_celery_queue_depth(self) -> int:
        """Get approximate number of tasks waiting in the Celery queue."""
        try:
            inspector = self._celery.control.inspect(timeout=2.0)
            reserved = inspector.reserved()
            if reserved is None:
                return 0
            return sum(len(tasks) for tasks in reserved.values())
        except Exception:
            log.warning("celery_queue_depth_failed", exc_info=True)
            return 0
