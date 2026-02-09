"""Celery application instance with Flask integration.

The celery app is created once at module level. Flask app context is pushed
inside each task invocation so that tasks have access to SQLAlchemy sessions,
Redis, and other extensions initialised via ``init_app()``.

IMPORTANT: ``celery.Task`` is set to ``FlaskTask`` at module level — **before**
any task modules are imported — so that every ``@celery.task()`` decorator
inherits the context-pushing ``__call__``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from celery import Celery, Task

if TYPE_CHECKING:
    from flask import Flask


celery = Celery("monitoring")

# Sane defaults — overridden by init_celery() from Flask config
celery.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
)


class FlaskTask(Task):  # type: ignore[type-arg]
    """Task subclass that pushes a Flask app context for each invocation.

    The Flask app reference is stored as a class attribute and set by
    :func:`init_celery` during application startup.
    """

    abstract = True
    _flask_app: Flask | None = None

    def __call__(self, *args: Any, **kwargs: Any) -> Any:
        if self._flask_app is not None:
            with self._flask_app.app_context():
                return super().__call__(*args, **kwargs)
        return super().__call__(*args, **kwargs)


# Set BEFORE any @celery.task() decorators are evaluated
celery.Task = FlaskTask  # type: ignore[assignment]


def init_celery(app: Flask) -> Celery:
    """Configure the shared Celery instance from Flask app config.

    Must be called once during application startup (inside ``create_app``).
    """

    celery.conf.update(
        broker_url=app.config["CELERY_BROKER_URL"],
        result_backend=app.config["CELERY_RESULT_BACKEND"],
        worker_concurrency=app.config.get("CELERY_WORKER_CONCURRENCY", 4),
        task_always_eager=app.config.get("CELERY_TASK_ALWAYS_EAGER", False),
    )

    # Beat schedule — periodic tasks
    celery.conf.beat_schedule = {
        "cleanup-expired-data": {
            "task": "app.tasks.cleanup.cleanup_expired_data",
            "schedule": 3600.0,  # every hour
        },
        "refresh-continuous-aggregates": {
            "task": "app.tasks.aggregation.refresh_continuous_aggregates",
            "schedule": 60.0,  # every minute
        },
        "update-realtime-cache": {
            "task": "app.tasks.aggregation.update_realtime_cache",
            "schedule": 15.0,  # every 15 seconds
        },
        "check-alert-rules": {
            "task": "app.tasks.alerts.check_alert_rules",
            "schedule": 60.0,  # every minute
        },
        "resolve-alerts": {
            "task": "app.tasks.alerts.resolve_alerts",
            "schedule": 300.0,  # every 5 minutes
        },
    }

    # Store app reference so FlaskTask can push context on every invocation
    FlaskTask._flask_app = app

    return celery
