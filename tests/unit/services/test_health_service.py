from __future__ import annotations

import time
from unittest.mock import MagicMock

from app.services.health_service import HealthService


def _make_service(
    db_session: MagicMock | None = None,
    redis_client: MagicMock | None = None,
    celery_app: MagicMock | None = None,
    start_time: float | None = None,
    retention_raw_days: int = 7,
) -> HealthService:
    return HealthService(
        db_session=db_session or MagicMock(),
        redis_client=redis_client or MagicMock(),
        celery_app=celery_app or MagicMock(),
        app_start_time=start_time if start_time is not None else time.monotonic(),
        retention_raw_days=retention_raw_days,
    )


class TestCheckHealth:
    def test_all_healthy(self) -> None:
        db_session = MagicMock()
        redis_client = MagicMock()
        redis_client.ping.return_value = True

        celery_app = MagicMock()
        inspector = MagicMock()
        inspector.ping.return_value = {"worker1@host": []}
        celery_app.control.inspect.return_value = inspector

        service = _make_service(
            db_session=db_session,
            redis_client=redis_client,
            celery_app=celery_app,
            start_time=time.monotonic() - 100,
        )

        result, status_code = service.check_health()

        assert status_code == 200
        assert result["status"] == "healthy"
        assert result["version"] == "1.0.0"
        assert result["uptime_seconds"] >= 100
        assert result["checks"]["timescaledb"]["status"] == "healthy"
        assert result["checks"]["timescaledb"]["latency_ms"] >= 0
        assert result["checks"]["redis"]["status"] == "healthy"
        assert result["checks"]["redis"]["latency_ms"] >= 0
        assert result["checks"]["celery"]["status"] == "healthy"
        assert result["checks"]["celery"]["active_workers"] == 1

    def test_degraded_when_db_fails(self) -> None:
        db_session = MagicMock()
        db_session.execute.side_effect = Exception("connection refused")

        redis_client = MagicMock()
        redis_client.ping.return_value = True

        celery_app = MagicMock()
        inspector = MagicMock()
        inspector.ping.return_value = {"worker1@host": []}
        celery_app.control.inspect.return_value = inspector

        service = _make_service(
            db_session=db_session,
            redis_client=redis_client,
            celery_app=celery_app,
        )

        result, status_code = service.check_health()

        assert status_code == 503
        assert result["status"] == "degraded"
        assert result["checks"]["timescaledb"]["status"] == "unhealthy"
        assert result["checks"]["redis"]["status"] == "healthy"
        assert result["checks"]["celery"]["status"] == "healthy"

    def test_degraded_when_redis_fails(self) -> None:
        redis_client = MagicMock()
        redis_client.ping.side_effect = Exception("redis down")

        celery_app = MagicMock()
        inspector = MagicMock()
        inspector.ping.return_value = {"worker1@host": []}
        celery_app.control.inspect.return_value = inspector

        service = _make_service(redis_client=redis_client, celery_app=celery_app)

        result, status_code = service.check_health()

        assert status_code == 503
        assert result["status"] == "degraded"
        assert result["checks"]["redis"]["status"] == "unhealthy"
        assert result["checks"]["redis"]["latency_ms"] is None

    def test_degraded_when_celery_fails(self) -> None:
        redis_client = MagicMock()
        redis_client.ping.return_value = True

        celery_app = MagicMock()
        celery_app.control.inspect.side_effect = Exception("broker unreachable")

        service = _make_service(redis_client=redis_client, celery_app=celery_app)

        result, status_code = service.check_health()

        assert status_code == 503
        assert result["status"] == "degraded"
        assert result["checks"]["celery"]["status"] == "unhealthy"
        assert result["checks"]["celery"]["active_workers"] == 0

    def test_celery_unhealthy_when_no_workers(self) -> None:
        redis_client = MagicMock()
        redis_client.ping.return_value = True

        celery_app = MagicMock()
        inspector = MagicMock()
        inspector.ping.return_value = None
        celery_app.control.inspect.return_value = inspector

        service = _make_service(redis_client=redis_client, celery_app=celery_app)

        result, status_code = service.check_health()

        assert status_code == 503
        assert result["checks"]["celery"]["status"] == "unhealthy"
        assert result["checks"]["celery"]["active_workers"] == 0

    def test_all_unhealthy(self) -> None:
        db_session = MagicMock()
        db_session.execute.side_effect = Exception("db error")

        redis_client = MagicMock()
        redis_client.ping.side_effect = Exception("redis error")

        celery_app = MagicMock()
        celery_app.control.inspect.side_effect = Exception("celery error")

        service = _make_service(
            db_session=db_session,
            redis_client=redis_client,
            celery_app=celery_app,
        )

        result, status_code = service.check_health()

        assert status_code == 503
        assert result["status"] == "degraded"
        for check in result["checks"].values():
            assert check["status"] == "unhealthy"

    def test_uptime_calculation(self) -> None:
        start = time.monotonic() - 3600
        service = _make_service(start_time=start)

        result, _ = service.check_health()

        assert result["uptime_seconds"] >= 3600

    def test_celery_multiple_workers(self) -> None:
        redis_client = MagicMock()
        redis_client.ping.return_value = True

        celery_app = MagicMock()
        inspector = MagicMock()
        inspector.ping.return_value = {
            "worker1@host": [],
            "worker2@host": [],
            "worker3@host": [],
        }
        celery_app.control.inspect.return_value = inspector

        service = _make_service(redis_client=redis_client, celery_app=celery_app)

        result, status_code = service.check_health()

        assert status_code == 200
        assert result["checks"]["celery"]["active_workers"] == 3


class TestGetInternalMetrics:
    def test_returns_all_sections(self) -> None:
        redis_client = MagicMock()
        redis_client.get.return_value = "0"
        redis_client.info.return_value = {
            "used_memory": 1024,
            "keyspace_hits": 10,
            "keyspace_misses": 2,
        }
        redis_client.dbsize.return_value = 42

        db_session = MagicMock()
        row_size = MagicMock()
        row_size.size = 5368709120
        row_oldest = MagicMock()
        row_oldest.oldest = None
        db_session.execute.return_value.fetchone.side_effect = [row_size, row_oldest]

        celery_app = MagicMock()
        inspector = MagicMock()
        inspector.reserved.return_value = {}
        celery_app.control.inspect.return_value = inspector

        service = _make_service(
            db_session=db_session,
            redis_client=redis_client,
            celery_app=celery_app,
        )

        result = service.get_internal_metrics()

        assert "requests" in result
        assert "ingestion" in result
        assert "storage" in result
        assert "cache" in result

    def test_request_metrics_from_redis(self) -> None:
        redis_client = MagicMock()

        def redis_get(key: str) -> str | None:
            return {
                "admin:metrics:requests:total": "1500",
                "admin:metrics:requests:2xx": "1400",
                "admin:metrics:requests:4xx": "80",
                "admin:metrics:requests:5xx": "20",
                "admin:metrics:requests:avg_latency_ms": "45.2",
            }.get(key)

        redis_client.get.side_effect = redis_get
        redis_client.info.return_value = {
            "used_memory": 0,
            "keyspace_hits": 0,
            "keyspace_misses": 0,
        }
        redis_client.dbsize.return_value = 0

        celery_app = MagicMock()
        inspector = MagicMock()
        inspector.reserved.return_value = {}
        celery_app.control.inspect.return_value = inspector

        service = _make_service(redis_client=redis_client, celery_app=celery_app)

        result = service.get_internal_metrics()

        assert result["requests"]["total"] == 1500
        assert result["requests"]["by_status"]["2xx"] == 1400
        assert result["requests"]["by_status"]["4xx"] == 80
        assert result["requests"]["by_status"]["5xx"] == 20
        assert result["requests"]["avg_latency_ms"] == 45.2

    def test_request_metrics_zero_when_redis_fails(self) -> None:
        redis_client = MagicMock()
        redis_client.get.side_effect = Exception("redis error")
        redis_client.info.return_value = {
            "used_memory": 0,
            "keyspace_hits": 0,
            "keyspace_misses": 0,
        }
        redis_client.dbsize.return_value = 0

        celery_app = MagicMock()
        inspector = MagicMock()
        inspector.reserved.return_value = {}
        celery_app.control.inspect.return_value = inspector

        service = _make_service(redis_client=redis_client, celery_app=celery_app)

        result = service.get_internal_metrics()

        assert result["requests"]["total"] == 0
        assert result["ingestion"]["events_received_total"] == 0

    def test_storage_metrics(self) -> None:
        db_session = MagicMock()
        row_size = MagicMock()
        row_size.size = 5368709120
        row_oldest = MagicMock()
        row_oldest.oldest = None
        db_session.execute.return_value.fetchone.side_effect = [row_size, row_oldest]

        redis_client = MagicMock()
        redis_client.get.return_value = "0"
        redis_client.info.return_value = {
            "used_memory": 0,
            "keyspace_hits": 0,
            "keyspace_misses": 0,
        }
        redis_client.dbsize.return_value = 0

        celery_app = MagicMock()
        inspector = MagicMock()
        inspector.reserved.return_value = {}
        celery_app.control.inspect.return_value = inspector

        service = _make_service(
            db_session=db_session,
            redis_client=redis_client,
            celery_app=celery_app,
        )

        result = service.get_internal_metrics()

        assert result["storage"]["timescaledb_size_bytes"] == 5368709120
        assert result["storage"]["oldest_datapoint"] is None
        assert result["storage"]["retention_policy"] == "7d"

    def test_cache_metrics(self) -> None:
        redis_client = MagicMock()
        redis_client.get.return_value = "0"
        redis_client.info.side_effect = [
            {"used_memory": 134217728},
            {"keyspace_hits": 87, "keyspace_misses": 13},
        ]
        redis_client.dbsize.return_value = 15420

        celery_app = MagicMock()
        inspector = MagicMock()
        inspector.reserved.return_value = {}
        celery_app.control.inspect.return_value = inspector

        service = _make_service(redis_client=redis_client, celery_app=celery_app)

        result = service.get_internal_metrics()

        assert result["cache"]["redis_memory_bytes"] == 134217728
        assert result["cache"]["hit_rate"] == 0.87
        assert result["cache"]["keys_count"] == 15420

    def test_cache_hit_rate_zero_when_no_requests(self) -> None:
        redis_client = MagicMock()
        redis_client.get.return_value = "0"
        redis_client.info.side_effect = [
            {"used_memory": 0},
            {"keyspace_hits": 0, "keyspace_misses": 0},
        ]
        redis_client.dbsize.return_value = 0

        celery_app = MagicMock()
        inspector = MagicMock()
        inspector.reserved.return_value = {}
        celery_app.control.inspect.return_value = inspector

        service = _make_service(redis_client=redis_client, celery_app=celery_app)

        result = service.get_internal_metrics()

        assert result["cache"]["hit_rate"] == 0.0

    def test_celery_queue_depth(self) -> None:
        redis_client = MagicMock()
        redis_client.get.return_value = "0"
        redis_client.info.return_value = {
            "used_memory": 0,
            "keyspace_hits": 0,
            "keyspace_misses": 0,
        }
        redis_client.dbsize.return_value = 0

        celery_app = MagicMock()
        inspector = MagicMock()
        inspector.reserved.return_value = {
            "worker1@host": [{"id": "task1"}, {"id": "task2"}],
            "worker2@host": [{"id": "task3"}],
        }
        celery_app.control.inspect.return_value = inspector

        service = _make_service(redis_client=redis_client, celery_app=celery_app)

        result = service.get_internal_metrics()

        assert result["ingestion"]["queue_depth"] == 3

    def test_celery_queue_depth_zero_on_failure(self) -> None:
        redis_client = MagicMock()
        redis_client.get.return_value = "0"
        redis_client.info.return_value = {
            "used_memory": 0,
            "keyspace_hits": 0,
            "keyspace_misses": 0,
        }
        redis_client.dbsize.return_value = 0

        celery_app = MagicMock()
        celery_app.control.inspect.side_effect = Exception("broker down")

        service = _make_service(redis_client=redis_client, celery_app=celery_app)

        result = service.get_internal_metrics()

        assert result["ingestion"]["queue_depth"] == 0
