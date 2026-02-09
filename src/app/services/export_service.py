from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from app.common.exceptions import AppError, NotFoundError, ValidationError
from app.common.id_utils import generate_prefixed_id
from app.common.time_utils import parse_iso8601, validate_time_range

if TYPE_CHECKING:
    from app.repositories.cache_repo import CacheRepository

VALID_FORMATS = frozenset({"csv", "json"})
MAX_RANGE_DAYS = 90
_EXPORT_STATUS_TTL = 86400  # 24 hours


class GoneError(AppError):
    """Resource expired or no longer available (410)."""

    def __init__(self, message: str) -> None:
        super().__init__(message, "GONE", 410)


class ExportService:
    """Business logic for asynchronous data export."""

    def __init__(
        self,
        cache: CacheRepository,
        export_dir: str,
        export_ttl_hours: int,
    ) -> None:
        self._cache = cache
        self._export_dir = export_dir
        self._export_ttl_hours = export_ttl_hours

    def create_export(
        self,
        metric_name: str,
        start: str,
        end: str,
        fmt: str,
        tags_filter: dict[str, str] | None = None,
        columns: list[str] | None = None,
    ) -> dict[str, Any]:
        """Validate parameters, enqueue a Celery task, return export metadata."""
        if fmt not in VALID_FORMATS:
            raise ValidationError(
                f"Invalid format: '{fmt}'",
                details=[{"field": "format", "message": "Must be 'csv' or 'json'"}],
            )

        start_dt = parse_iso8601(start)
        end_dt = parse_iso8601(end)
        validate_time_range(start_dt, end_dt, max_duration=timedelta(days=MAX_RANGE_DAYS))

        export_id = generate_prefixed_id("exp_")

        status_data: dict[str, Any] = {
            "export_id": export_id,
            "status": "processing",
            "format": fmt,
            "metric_name": metric_name,
            "created_at": datetime.now(UTC).isoformat(),
        }
        self._cache.set(
            f"export:{export_id}:status",
            status_data,
            ttl_seconds=_EXPORT_STATUS_TTL,
        )

        from app.tasks.export import generate_export

        generate_export.delay(
            export_id=export_id,
            metric_name=metric_name,
            start=start,
            end=end,
            fmt=fmt,
            tags_filter=tags_filter,
            columns=columns,
        )

        return {
            "export_id": export_id,
            "status": "processing",
            "status_url": f"/api/v1/export/{export_id}/status",
        }

    def get_export_status(self, export_id: str) -> dict[str, Any]:
        """Read export status from Redis."""
        data = self._cache.get(f"export:{export_id}:status")
        if data is None:
            raise NotFoundError("Export", export_id)
        return data

    def get_export_file_path(self, export_id: str) -> str:
        """Return the file path for a completed export.

        Raises:
            NotFoundError: If the export_id does not exist.
            ValidationError: If the export is not yet completed.
            GoneError: If the export file has expired or been deleted.
        """
        data = self.get_export_status(export_id)

        if data["status"] != "completed":
            raise ValidationError(
                f"Export is not ready: status='{data['status']}'",
                details=[{"field": "status", "message": "Export must be 'completed' to download"}],
            )

        fmt = data.get("format", "csv")
        ext = "jsonl" if fmt == "json" else "csv"
        file_path = os.path.join(self._export_dir, f"{export_id}.{ext}")

        if not os.path.isfile(file_path):
            raise GoneError(f"Export file '{export_id}' has expired or been deleted")

        return file_path
