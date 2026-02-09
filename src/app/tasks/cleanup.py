"""Periodic cleanup tasks.

Stub — full implementation will handle:
- Deleting expired export files
- Purging old alert_history records beyond retention
"""

from __future__ import annotations

import structlog

from app.tasks import celery

logger = structlog.get_logger(__name__)


@celery.task(
    bind=True,
    acks_late=True,
    reject_on_worker_lost=True,
)
def cleanup_expired_data(
    self: celery.Task,  # type: ignore[name-defined]
) -> dict[str, object]:
    """Remove stale data (export files, old alert history, etc.).

    Currently a no-op placeholder registered in Celery Beat schedule.
    """
    logger.info("cleanup_expired_data_noop", task_id=self.request.id)
    return {"status": "noop"}
