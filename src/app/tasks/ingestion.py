"""Celery tasks for metric event and custom metric ingestion.

These tasks receive pre-validated rows from the API layer and write them
to TimescaleDB via :class:`MetricsRepository`.  The retry strategy follows
the project convention: exponential backoff with jitter, ``acks_late`` so
messages are re-delivered on worker crash, and a bounded number of retries.

When all retries are exhausted, the ``_on_ingestion_failure`` callback
persists the original payload to the ``failed_events`` table (dead letter
queue) so that lost data can be investigated and replayed manually.
"""

from __future__ import annotations

import traceback
from typing import Any

import structlog
from psycopg import OperationalError
from redis import RedisError
from sqlalchemy import insert
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models.failed_event import FailedEvent
from app.repositories.metrics_repo import MetricsRepository
from app.services.metrics_service import rows_from_json
from app.tasks import celery

logger = structlog.get_logger(__name__)

_AUTORETRY_FOR = (OperationalError, ConnectionError, RedisError, SQLAlchemyError)


def _on_ingestion_failure(
    self: celery.Task,  # type: ignore[misc]
    exc: BaseException,
    task_id: str | None,
    args: tuple[Any, ...],
    kwargs: dict[str, Any],
    einfo: Any,
) -> None:
    """Persist failed ingestion payload to the dead letter queue.

    Uses a raw connection (not the scoped session) to avoid interference
    with a potentially dirty session state.
    """
    payload = args[0] if args else kwargs.get("events") or kwargs.get("metrics")
    tb = traceback.format_exception(type(exc), exc, exc.__traceback__)

    try:
        with db.engine.connect() as conn:
            conn.execute(
                insert(FailedEvent).values(
                    task_name=self.name,
                    task_id=task_id,
                    payload=payload,
                    error_message=str(exc)[:2000],
                    error_traceback="".join(tb)[:10000],
                )
            )
            conn.commit()
        logger.warning(
            "ingestion_payload_saved_to_dlq",
            task_name=self.name,
            task_id=task_id,
        )
    except Exception:
        logger.exception(
            "dlq_write_failed",
            task_name=self.name,
            task_id=task_id,
        )


@celery.task(
    bind=True,
    autoretry_for=_AUTORETRY_FOR,
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=5,
    acks_late=True,
    reject_on_worker_lost=True,
    on_failure=_on_ingestion_failure,
)
def process_events_batch(
    self: celery.Task,  # type: ignore[name-defined]
    events: list[dict[str, object]],
) -> dict[str, object]:
    """Write a batch of pre-validated metric events to TimescaleDB.

    Args:
        events: List of row dicts with keys ``time``, ``name``, ``value``
                and optionally ``tags``.

    Returns:
        Summary dict with ``inserted`` count.
    """
    try:
        hydrated = rows_from_json(events)  # type: ignore[arg-type]
        repo = MetricsRepository(db.session)
        count = repo.bulk_insert_events(hydrated)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    logger.info("events_batch_ingested", count=count, task_id=self.request.id)
    return {"inserted": count}


@celery.task(
    bind=True,
    autoretry_for=_AUTORETRY_FOR,
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=5,
    acks_late=True,
    reject_on_worker_lost=True,
    on_failure=_on_ingestion_failure,
)
def process_custom_metrics(
    self: celery.Task,  # type: ignore[name-defined]
    metrics: list[dict[str, object]],
) -> dict[str, object]:
    """Write a batch of pre-validated custom metrics to TimescaleDB.

    Args:
        metrics: List of row dicts with keys ``time``, ``name``, ``type``,
                 ``value`` and optionally ``tags``.

    Returns:
        Summary dict with ``inserted`` count.
    """
    try:
        hydrated = rows_from_json(metrics)  # type: ignore[arg-type]
        repo = MetricsRepository(db.session)
        count = repo.bulk_insert_custom_metrics(hydrated)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    logger.info("custom_metrics_ingested", count=count, task_id=self.request.id)
    return {"inserted": count}
