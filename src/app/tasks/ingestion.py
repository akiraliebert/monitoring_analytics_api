"""Celery tasks for metric event and custom metric ingestion.

These tasks receive pre-validated rows from the API layer and write them
to TimescaleDB via :class:`MetricsRepository`.  The retry strategy follows
the project convention: exponential backoff with jitter, ``acks_late`` so
messages are re-delivered on worker crash, and a bounded number of retries.
"""

from __future__ import annotations

import structlog
from psycopg import OperationalError
from redis import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.repositories.metrics_repo import MetricsRepository
from app.services.metrics_service import rows_from_json
from app.tasks import celery

logger = structlog.get_logger(__name__)

_AUTORETRY_FOR = (OperationalError, ConnectionError, RedisError, SQLAlchemyError)


@celery.task(
    bind=True,
    autoretry_for=_AUTORETRY_FOR,
    retry_backoff=True,
    retry_backoff_max=300,
    retry_jitter=True,
    max_retries=5,
    acks_late=True,
    reject_on_worker_lost=True,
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
    hydrated = rows_from_json(events)  # type: ignore[arg-type]
    repo = MetricsRepository(db.session)
    count = repo.bulk_insert_events(hydrated)
    db.session.commit()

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
    hydrated = rows_from_json(metrics)  # type: ignore[arg-type]
    repo = MetricsRepository(db.session)
    count = repo.bulk_insert_custom_metrics(hydrated)
    db.session.commit()

    logger.info("custom_metrics_ingested", count=count, task_id=self.request.id)
    return {"inserted": count}
