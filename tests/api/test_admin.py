from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

if TYPE_CHECKING:
    from flask.testing import FlaskClient


class TestGetHealth:
    """Tests for GET /api/v1/admin/health."""

    url = "/api/v1/admin/health"

    def test_healthy_response(self, client: FlaskClient) -> None:
        mock_inspector = MagicMock()
        mock_inspector.active.return_value = {"worker1@host": []}

        with patch("app.services.health_service.HealthService._check_celery") as mock_celery:
            mock_celery.return_value = {"status": "healthy", "active_workers": 1}
            resp = client.get(self.url)

        assert resp.status_code == 200
        data = resp.get_json()
        assert data["status"] == "healthy"
        assert data["version"] == "1.0.0"
        assert "uptime_seconds" in data
        assert "checks" in data
        assert data["checks"]["timescaledb"]["status"] == "healthy"
        assert "latency_ms" in data["checks"]["timescaledb"]
        assert data["checks"]["redis"]["status"] == "healthy"
        assert "latency_ms" in data["checks"]["redis"]

    def test_no_auth_required(self, raw_client: FlaskClient) -> None:
        """Health check must work without JWT authentication."""
        with patch("app.services.health_service.HealthService._check_celery") as mock_celery:
            mock_celery.return_value = {"status": "healthy", "active_workers": 1}
            resp = raw_client.get(self.url)

        assert resp.status_code == 200

    def test_degraded_when_celery_unavailable(self, client: FlaskClient) -> None:
        with patch("app.services.health_service.HealthService._check_celery") as mock_celery:
            mock_celery.return_value = {"status": "unhealthy", "active_workers": 0}
            resp = client.get(self.url)

        assert resp.status_code == 503
        data = resp.get_json()
        assert data["status"] == "degraded"
        assert data["checks"]["celery"]["status"] == "unhealthy"

    def test_response_has_correct_structure(self, client: FlaskClient) -> None:
        with patch("app.services.health_service.HealthService._check_celery") as mock_celery:
            mock_celery.return_value = {"status": "healthy", "active_workers": 1}
            resp = client.get(self.url)

        data = resp.get_json()
        assert isinstance(data["status"], str)
        assert isinstance(data["version"], str)
        assert isinstance(data["uptime_seconds"], (int, float))
        assert isinstance(data["checks"], dict)
        assert set(data["checks"].keys()) == {"timescaledb", "redis", "celery"}


class TestGetInternalMetrics:
    """Tests for GET /api/v1/admin/metrics."""

    url = "/api/v1/admin/metrics"

    def test_requires_auth(self, raw_client: FlaskClient) -> None:
        """Internal metrics endpoint requires JWT authentication."""
        resp = raw_client.get(self.url)
        assert resp.status_code == 401

    def test_returns_metrics(self, client: FlaskClient) -> None:
        with patch("app.services.health_service.HealthService._get_celery_queue_depth") as mock_q:
            mock_q.return_value = 0
            resp = client.get(self.url)

        assert resp.status_code == 200
        data = resp.get_json()
        assert "requests" in data
        assert "ingestion" in data
        assert "storage" in data
        assert "cache" in data

    def test_request_metrics_structure(self, client: FlaskClient) -> None:
        with patch("app.services.health_service.HealthService._get_celery_queue_depth") as mock_q:
            mock_q.return_value = 0
            resp = client.get(self.url)

        data = resp.get_json()
        requests = data["requests"]
        assert "total" in requests
        assert "by_status" in requests
        assert "avg_latency_ms" in requests

    def test_ingestion_metrics_structure(self, client: FlaskClient) -> None:
        with patch("app.services.health_service.HealthService._get_celery_queue_depth") as mock_q:
            mock_q.return_value = 0
            resp = client.get(self.url)

        data = resp.get_json()
        ingestion = data["ingestion"]
        assert "events_received_total" in ingestion
        assert "events_processed_total" in ingestion
        assert "queue_depth" in ingestion
        assert "avg_processing_time_ms" in ingestion

    def test_storage_metrics_structure(self, client: FlaskClient) -> None:
        with patch("app.services.health_service.HealthService._get_celery_queue_depth") as mock_q:
            mock_q.return_value = 0
            resp = client.get(self.url)

        data = resp.get_json()
        storage = data["storage"]
        assert "timescaledb_size_bytes" in storage
        assert "retention_policy" in storage

    def test_cache_metrics_structure(self, client: FlaskClient) -> None:
        with patch("app.services.health_service.HealthService._get_celery_queue_depth") as mock_q:
            mock_q.return_value = 0
            resp = client.get(self.url)

        data = resp.get_json()
        cache = data["cache"]
        assert "redis_memory_bytes" in cache
        assert "hit_rate" in cache
        assert "keys_count" in cache
