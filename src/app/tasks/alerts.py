"""Celery tasks for alert rule checking and resolution.

``check_alert_rules`` periodically evaluates all active alert rules against
current metric aggregates and creates alert history entries when thresholds
are exceeded.

``resolve_alerts`` checks unresolved alerts and marks them as resolved when
the condition is no longer met.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog
from psycopg import OperationalError
from redis import RedisError
from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db, redis_client
from app.repositories.alert_repo import AlertRepository
from app.repositories.analytics_repo import AnalyticsRepository
from app.repositories.cache_repo import CacheRepository
from app.services.alert_service import AlertService
from app.tasks import celery

if TYPE_CHECKING:
    from celery import Task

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
def check_alert_rules(
    self: Task,
) -> dict[str, object]:
    """Check all active alert rules against current metric values.

    Idempotency: rules that already have an unresolved alert are skipped,
    preventing duplicate alerts when the task is retried.
    """
    try:
        alert_repo = AlertRepository(db.session)  # type: ignore[arg-type]
        analytics_repo = AnalyticsRepository(db.session)  # type: ignore[arg-type]
        cache_repo = CacheRepository(redis_client.client)
        service = AlertService(alert_repo, analytics_repo, cache_repo)

        result = service.check_rules()
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    logger.info(
        "alert_rules_checked",
        checked=result["checked"],
        triggered=result["triggered"],
        task_id=self.request.id,
    )
    return result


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
def resolve_alerts(
    self: Task,
) -> dict[str, object]:
    """Check unresolved alerts and resolve those whose condition is no longer met."""
    try:
        alert_repo = AlertRepository(db.session)  # type: ignore[arg-type]
        analytics_repo = AnalyticsRepository(db.session)  # type: ignore[arg-type]
        service = AlertService(alert_repo, analytics_repo)

        result = service.resolve_alerts()
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise

    logger.info(
        "alerts_resolved",
        checked=result["checked"],
        resolved=result["resolved"],
        task_id=self.request.id,
    )
    return result
