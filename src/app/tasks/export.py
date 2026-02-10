"""Celery task for asynchronous data export (CSV / JSON Lines).

Streams metric events from TimescaleDB in batches and writes them to a file.
Export status is tracked in Redis so the API can report progress.
"""

from __future__ import annotations

import csv
import json
import os
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import structlog
from flask import current_app
from psycopg import OperationalError
from redis import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.common.constants import EXPORT_STATUS_TTL
from app.extensions import db, redis_client
from app.repositories.cache_repo import CacheRepository
from app.repositories.metrics_repo import MetricsRepository
from app.tasks import celery

if TYPE_CHECKING:
    from celery import Task

logger = structlog.get_logger(__name__)

_AUTORETRY_FOR = (OperationalError, ConnectionError, RedisError, SQLAlchemyError)


def _parse_iso(value: str) -> datetime:
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


@celery.task(
    bind=True,
    autoretry_for=_AUTORETRY_FOR,
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=3,
    acks_late=True,
    reject_on_worker_lost=True,
)
def generate_export(
    self: Task,
    *,
    export_id: str,
    metric_name: str,
    start: str,
    end: str,
    fmt: str,
    tags_filter: dict[str, str] | None = None,
    columns: list[str] | None = None,
) -> dict[str, object]:
    """Stream metric events from TimescaleDB and write to a file.

    Updates Redis status on completion or failure.
    """
    cache = CacheRepository(redis_client.client)
    export_dir: str = current_app.config["EXPORT_DIR"]
    max_rows: int = current_app.config["EXPORT_MAX_ROWS"]

    os.makedirs(export_dir, exist_ok=True)

    ext = "jsonl" if fmt == "json" else "csv"
    file_path = os.path.join(export_dir, f"{export_id}.{ext}")

    start_dt = _parse_iso(start)
    end_dt = _parse_iso(end)

    try:
        repo = MetricsRepository(db.session)  # type: ignore[arg-type]
        rows_written = 0

        if fmt == "csv":
            rows_written = _write_csv(
                repo, file_path, metric_name, start_dt, end_dt, tags_filter, columns, max_rows
            )
        else:
            rows_written = _write_jsonl(
                repo, file_path, metric_name, start_dt, end_dt, tags_filter, columns, max_rows
            )

        file_size = os.path.getsize(file_path)

        status_data: dict[str, Any] = {
            "export_id": export_id,
            "status": "completed",
            "format": fmt,
            "rows_exported": rows_written,
            "file_size_bytes": file_size,
            "download_url": f"/api/v1/export/{export_id}/download",
            "created_at": start,
            "completed_at": datetime.now(UTC).isoformat(),
        }
        cache.set(f"export:{export_id}:status", status_data, ttl_seconds=EXPORT_STATUS_TTL)

        logger.info(
            "export_completed",
            export_id=export_id,
            rows=rows_written,
            file_size=file_size,
            task_id=self.request.id,
        )
        return {"export_id": export_id, "rows_exported": rows_written}

    except Exception:
        db.session.rollback()
        # Mark as failed in Redis so the API can report the error
        failed_data: dict[str, Any] = {
            "export_id": export_id,
            "status": "failed",
            "format": fmt,
            "error": "Export generation failed",
            "created_at": start,
        }
        cache.set(f"export:{export_id}:status", failed_data, ttl_seconds=EXPORT_STATUS_TTL)

        # Clean up partial file
        if os.path.isfile(file_path):
            os.unlink(file_path)

        logger.exception("export_failed", export_id=export_id, task_id=self.request.id)
        raise


def _write_csv(
    repo: MetricsRepository,
    file_path: str,
    metric_name: str,
    start: datetime,
    end: datetime,
    tags_filter: dict[str, str] | None,
    columns: list[str] | None,
    max_rows: int,
) -> int:
    """Write metric events to a CSV file. Returns number of rows written."""
    rows_written = 0
    header_written = False

    with open(file_path, "w", newline="") as f:
        writer: csv.DictWriter[str] | None = None

        for batch in repo.stream_events(metric_name, start, end, tags_filter, columns):
            for row in batch:
                if rows_written >= max_rows:
                    return rows_written

                serialized = _serialize_row(row)

                if not header_written:
                    writer = csv.DictWriter(f, fieldnames=list(serialized.keys()))
                    writer.writeheader()
                    header_written = True

                assert writer is not None
                writer.writerow(serialized)
                rows_written += 1

    return rows_written


def _write_jsonl(
    repo: MetricsRepository,
    file_path: str,
    metric_name: str,
    start: datetime,
    end: datetime,
    tags_filter: dict[str, str] | None,
    columns: list[str] | None,
    max_rows: int,
) -> int:
    """Write metric events to a JSON Lines file. Returns number of rows written."""
    rows_written = 0

    with open(file_path, "w") as f:
        for batch in repo.stream_events(metric_name, start, end, tags_filter, columns):
            for row in batch:
                if rows_written >= max_rows:
                    return rows_written

                serialized = _serialize_row(row)
                f.write(json.dumps(serialized, default=str))
                f.write("\n")
                rows_written += 1

    return rows_written


def _serialize_row(row: dict[str, Any]) -> dict[str, Any]:
    """Convert a row dict to a JSON-serializable form."""
    out: dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, datetime):
            out[key] = value.isoformat()
        elif isinstance(value, dict):
            out[key] = json.dumps(value)
        else:
            out[key] = value
    return out
