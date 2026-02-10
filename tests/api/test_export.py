from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flask import Flask
    from flask.testing import FlaskClient


class TestPostExportCsv:
    """Tests for POST /api/v1/export/csv."""

    url = "/api/v1/export/csv"

    def test_creates_export(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "metric_name": "http_requests",
                "start": "2025-01-01T00:00:00Z",
                "end": "2025-01-15T00:00:00Z",
            },
        )

        assert resp.status_code == 202
        data = resp.get_json()
        assert data["status"] == "processing"
        assert data["export_id"].startswith("exp_")
        assert "/status" in data["status_url"]

    def test_creates_export_with_tags_and_columns(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "metric_name": "http_requests",
                "start": "2025-01-01T00:00:00Z",
                "end": "2025-01-15T00:00:00Z",
                "tags_filter": {"service": "api"},
                "columns": ["time", "value"],
            },
        )

        assert resp.status_code == 202
        data = resp.get_json()
        assert data["export_id"].startswith("exp_")

    def test_missing_metric_name(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "start": "2025-01-01T00:00:00Z",
                "end": "2025-01-15T00:00:00Z",
            },
        )

        assert resp.status_code == 422

    def test_missing_start(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "metric_name": "http_requests",
                "end": "2025-01-15T00:00:00Z",
            },
        )

        assert resp.status_code == 422

    def test_missing_end(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "metric_name": "http_requests",
                "start": "2025-01-01T00:00:00Z",
            },
        )

        assert resp.status_code == 422

    def test_invalid_start_timestamp(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "metric_name": "http_requests",
                "start": "not-a-date",
                "end": "2025-01-15T00:00:00Z",
            },
        )

        assert resp.status_code == 422

    def test_start_after_end(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "metric_name": "http_requests",
                "start": "2025-01-15T00:00:00Z",
                "end": "2025-01-01T00:00:00Z",
            },
        )

        assert resp.status_code == 400

    def test_invalid_metric_name_returns_422(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "metric_name": "INVALID",
                "start": "2025-01-01T00:00:00Z",
                "end": "2025-01-15T00:00:00Z",
            },
        )
        assert resp.status_code == 422

    def test_too_many_tags_returns_422(self, client: FlaskClient) -> None:
        tags = {f"key{i}": f"val{i}" for i in range(21)}
        resp = client.post(
            self.url,
            json={
                "metric_name": "http_requests",
                "start": "2025-01-01T00:00:00Z",
                "end": "2025-01-15T00:00:00Z",
                "tags_filter": tags,
            },
        )
        assert resp.status_code == 422

    def test_range_exceeds_90_days(self, client: FlaskClient) -> None:
        start = datetime.now(UTC) - timedelta(days=91)
        end = datetime.now(UTC)
        resp = client.post(
            self.url,
            json={
                "metric_name": "http_requests",
                "start": start.isoformat(),
                "end": end.isoformat(),
            },
        )

        assert resp.status_code == 400


class TestPostExportJson:
    """Tests for POST /api/v1/export/json."""

    url = "/api/v1/export/json"

    def test_creates_export(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "metric_name": "http_requests",
                "start": "2025-01-01T00:00:00Z",
                "end": "2025-01-15T00:00:00Z",
            },
        )

        assert resp.status_code == 202
        data = resp.get_json()
        assert data["status"] == "processing"
        assert data["export_id"].startswith("exp_")


class TestGetExportStatus:
    """Tests for GET /api/v1/export/{export_id}/status."""

    def _url(self, export_id: str) -> str:
        return f"/api/v1/export/{export_id}/status"

    def test_returns_status_after_creation(self, client: FlaskClient) -> None:
        # Create an export first
        create_resp = client.post(
            "/api/v1/export/csv",
            json={
                "metric_name": "http_requests",
                "start": "2025-01-01T00:00:00Z",
                "end": "2025-01-15T00:00:00Z",
            },
        )
        export_id = create_resp.get_json()["export_id"]

        # Check status
        resp = client.get(self._url(export_id))

        assert resp.status_code == 200
        data = resp.get_json()
        assert data["export_id"] == export_id
        # In eager mode the Celery task runs synchronously, so the status
        # may already be "completed" by the time we check.
        assert data["status"] in {"processing", "completed"}

    def test_not_found(self, client: FlaskClient) -> None:
        resp = client.get(self._url("exp_nonexistent"))

        assert resp.status_code == 404


class TestGetExportDownload:
    """Tests for GET /api/v1/export/{export_id}/download."""

    def _url(self, export_id: str) -> str:
        return f"/api/v1/export/{export_id}/download"

    def test_download_completed_csv(self, client: FlaskClient, app: Flask) -> None:
        export_id = "exp_01DOWNLOAD"
        export_dir = app.config["EXPORT_DIR"]
        os.makedirs(export_dir, exist_ok=True)

        # Write a test file
        file_path = os.path.join(export_dir, f"{export_id}.csv")
        with open(file_path, "w") as f:
            f.write("time,value\n2025-01-01T00:00:00+00:00,42.0\n")

        # Set status in Redis
        from app.extensions import redis_client
        from app.repositories.cache_repo import CacheRepository

        with app.app_context():
            cache = CacheRepository(redis_client.client)
            cache.set(
                f"export:{export_id}:status",
                {
                    "export_id": export_id,
                    "status": "completed",
                    "format": "csv",
                },
                ttl_seconds=300,
            )

        resp = client.get(self._url(export_id))

        assert resp.status_code == 200
        assert b"time,value" in resp.data
        resp.close()

        # Cleanup
        if os.path.isfile(file_path):
            os.unlink(file_path)

    def test_download_not_completed(self, client: FlaskClient, app: Flask) -> None:
        export_id = "exp_01NOTREADY"

        from app.extensions import redis_client
        from app.repositories.cache_repo import CacheRepository

        with app.app_context():
            cache = CacheRepository(redis_client.client)
            cache.set(
                f"export:{export_id}:status",
                {
                    "export_id": export_id,
                    "status": "processing",
                    "format": "csv",
                },
                ttl_seconds=300,
            )

        resp = client.get(self._url(export_id))

        assert resp.status_code == 400

    def test_download_not_found(self, client: FlaskClient) -> None:
        resp = client.get(self._url("exp_nonexistent"))

        assert resp.status_code == 404

    def test_download_expired_file(self, client: FlaskClient, app: Flask) -> None:
        export_id = "exp_01EXPIRED"

        from app.extensions import redis_client
        from app.repositories.cache_repo import CacheRepository

        with app.app_context():
            cache = CacheRepository(redis_client.client)
            cache.set(
                f"export:{export_id}:status",
                {
                    "export_id": export_id,
                    "status": "completed",
                    "format": "csv",
                },
                ttl_seconds=300,
            )

        resp = client.get(self._url(export_id))

        assert resp.status_code == 410
