from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch

import pytest

from app.common.exceptions import NotFoundError, ValidationError
from app.services.export_service import ExportService, GoneError


class TestCreateExport:
    def setup_method(self) -> None:
        self.cache = MagicMock()
        self.service = ExportService(
            cache=self.cache,
            export_dir="/tmp/test-exports",
            export_ttl_hours=24,
        )

    @patch("app.services.export_service.generate_prefixed_id", return_value="exp_01TEST")
    def test_creates_csv_export(self, mock_id: MagicMock) -> None:
        with patch("app.tasks.export.generate_export") as mock_task:
            result = self.service.create_export(
                metric_name="http_requests",
                start="2025-01-01T00:00:00Z",
                end="2025-01-15T00:00:00Z",
                fmt="csv",
            )

        assert result["export_id"] == "exp_01TEST"
        assert result["status"] == "processing"
        assert result["status_url"] == "/api/v1/export/exp_01TEST/status"
        self.cache.set.assert_called_once()
        mock_task.delay.assert_called_once()

    @patch("app.services.export_service.generate_prefixed_id", return_value="exp_01TEST")
    def test_creates_json_export(self, mock_id: MagicMock) -> None:
        with patch("app.tasks.export.generate_export") as mock_task:
            result = self.service.create_export(
                metric_name="http_requests",
                start="2025-01-01T00:00:00Z",
                end="2025-01-15T00:00:00Z",
                fmt="json",
            )

        assert result["export_id"] == "exp_01TEST"
        mock_task.delay.assert_called_once()
        call_kwargs = mock_task.delay.call_args[1]
        assert call_kwargs["fmt"] == "json"

    def test_passes_tags_and_columns_to_task(self) -> None:
        with patch("app.tasks.export.generate_export") as mock_task:
            self.service.create_export(
                metric_name="http_requests",
                start="2025-01-01T00:00:00Z",
                end="2025-01-15T00:00:00Z",
                fmt="csv",
                tags_filter={"service": "api"},
                columns=["time", "value"],
            )

        call_kwargs = mock_task.delay.call_args[1]
        assert call_kwargs["tags_filter"] == {"service": "api"}
        assert call_kwargs["columns"] == ["time", "value"]

    def test_invalid_format_raises(self) -> None:
        with pytest.raises(ValidationError, match="Invalid format"):
            self.service.create_export(
                metric_name="http_requests",
                start="2025-01-01T00:00:00Z",
                end="2025-01-15T00:00:00Z",
                fmt="xml",
            )

    def test_start_after_end_raises(self) -> None:
        with pytest.raises(ValidationError, match="start must be before end"):
            self.service.create_export(
                metric_name="http_requests",
                start="2025-01-15T00:00:00Z",
                end="2025-01-01T00:00:00Z",
                fmt="csv",
            )

    def test_range_exceeds_90_days_raises(self) -> None:
        start = datetime.now(UTC) - timedelta(days=91)
        end = datetime.now(UTC)
        with pytest.raises(ValidationError, match="exceeds maximum"):
            self.service.create_export(
                metric_name="http_requests",
                start=start.isoformat(),
                end=end.isoformat(),
                fmt="csv",
            )

    def test_invalid_timestamp_raises(self) -> None:
        with pytest.raises(ValidationError, match="Invalid ISO 8601"):
            self.service.create_export(
                metric_name="http_requests",
                start="not-a-date",
                end="2025-01-15T00:00:00Z",
                fmt="csv",
            )

    def test_saves_status_to_redis(self) -> None:
        with patch("app.tasks.export.generate_export"):
            self.service.create_export(
                metric_name="http_requests",
                start="2025-01-01T00:00:00Z",
                end="2025-01-15T00:00:00Z",
                fmt="csv",
            )

        cache_call = self.cache.set.call_args
        key = cache_call[0][0]
        data = cache_call[0][1]
        assert key.startswith("export:")
        assert key.endswith(":status")
        assert data["status"] == "processing"
        assert data["format"] == "csv"


class TestGetExportStatus:
    def setup_method(self) -> None:
        self.cache = MagicMock()
        self.service = ExportService(
            cache=self.cache,
            export_dir="/tmp/test-exports",
            export_ttl_hours=24,
        )

    def test_returns_status_from_redis(self) -> None:
        self.cache.get.return_value = {
            "export_id": "exp_01TEST",
            "status": "processing",
            "format": "csv",
        }

        result = self.service.get_export_status("exp_01TEST")

        assert result["export_id"] == "exp_01TEST"
        assert result["status"] == "processing"
        self.cache.get.assert_called_once_with("export:exp_01TEST:status")

    def test_not_found_raises(self) -> None:
        self.cache.get.return_value = None

        with pytest.raises(NotFoundError):
            self.service.get_export_status("exp_nonexistent")


class TestGetExportFilePath:
    def setup_method(self) -> None:
        self.cache = MagicMock()
        self.service = ExportService(
            cache=self.cache,
            export_dir="/tmp/test-exports",
            export_ttl_hours=24,
        )

    def test_returns_path_for_completed_csv(self, tmp_path: object) -> None:
        export_dir = str(tmp_path)
        self.service._export_dir = export_dir

        # Create the export file
        file_path = os.path.join(export_dir, "exp_01TEST.csv")
        with open(file_path, "w") as f:
            f.write("time,value\n")

        self.cache.get.return_value = {
            "export_id": "exp_01TEST",
            "status": "completed",
            "format": "csv",
        }

        result = self.service.get_export_file_path("exp_01TEST")
        assert result == file_path

    def test_returns_path_for_completed_json(self, tmp_path: object) -> None:
        export_dir = str(tmp_path)
        self.service._export_dir = export_dir

        file_path = os.path.join(export_dir, "exp_01TEST.jsonl")
        with open(file_path, "w") as f:
            f.write("{}\n")

        self.cache.get.return_value = {
            "export_id": "exp_01TEST",
            "status": "completed",
            "format": "json",
        }

        result = self.service.get_export_file_path("exp_01TEST")
        assert result == file_path

    def test_not_completed_raises_validation_error(self) -> None:
        self.cache.get.return_value = {
            "export_id": "exp_01TEST",
            "status": "processing",
            "format": "csv",
        }

        with pytest.raises(ValidationError, match="not ready"):
            self.service.get_export_file_path("exp_01TEST")

    def test_file_missing_raises_gone_error(self) -> None:
        self.cache.get.return_value = {
            "export_id": "exp_01TEST",
            "status": "completed",
            "format": "csv",
        }

        with pytest.raises(GoneError, match="expired"):
            self.service.get_export_file_path("exp_01TEST")

    def test_not_found_raises(self) -> None:
        self.cache.get.return_value = None

        with pytest.raises(NotFoundError):
            self.service.get_export_file_path("exp_nonexistent")
