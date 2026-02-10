"""Periodic cleanup tasks.

Handles deletion of expired export files and their Redis status keys.
"""

from __future__ import annotations

import os
import time
from typing import TYPE_CHECKING

import structlog
from flask import current_app

from app.extensions import redis_client
from app.tasks import celery

if TYPE_CHECKING:
    from celery import Task

logger = structlog.get_logger(__name__)


@celery.task(
    bind=True,
    acks_late=True,
    reject_on_worker_lost=True,
)
def cleanup_expired_data(
    self: Task,
) -> dict[str, object]:
    """Remove expired export files and their Redis status keys."""
    export_dir: str = current_app.config["EXPORT_DIR"]
    ttl_hours: int = current_app.config["EXPORT_TTL_HOURS"]

    if not os.path.isdir(export_dir):
        logger.info("cleanup_skipped_no_dir", export_dir=export_dir, task_id=self.request.id)
        return {"files_deleted": 0, "keys_deleted": 0}

    cutoff = time.time() - (ttl_hours * 3600)
    files_deleted = 0
    keys_deleted = 0
    redis = redis_client.client

    for filename in os.listdir(export_dir):
        filepath = os.path.join(export_dir, filename)

        if not os.path.isfile(filepath):
            continue

        if os.path.getmtime(filepath) >= cutoff:
            continue

        # Derive export_id from filename (e.g., "exp_01ABC...XYZ.csv" -> "exp_01ABC...XYZ")
        export_id = os.path.splitext(filename)[0]

        try:
            os.unlink(filepath)
            files_deleted += 1
        except OSError:
            logger.warning("cleanup_file_delete_failed", filepath=filepath)
            continue

        status_key = f"export:{export_id}:status"
        removed = redis.delete(status_key)
        if removed:
            keys_deleted += 1

    logger.info(
        "cleanup_completed",
        files_deleted=files_deleted,
        keys_deleted=keys_deleted,
        task_id=self.request.id,
    )
    return {"files_deleted": files_deleted, "keys_deleted": keys_deleted}
