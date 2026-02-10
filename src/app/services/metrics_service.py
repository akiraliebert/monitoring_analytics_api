from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.repositories.metrics_repo import MetricsRepository

METRIC_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_.]*$")
MAX_NAME_LENGTH = 128
MAX_TAGS = 20
MAX_TAG_KEY_LENGTH = 64
MAX_TAG_VALUE_LENGTH = 256
MAX_TIMESTAMP_AGE = timedelta(hours=24)
VALID_METRIC_TYPES = frozenset({"counter", "gauge", "histogram"})


class MetricsService:
    """Business logic for metric event and custom metric ingestion.

    Validates each item individually, writes valid items to the repository,
    and returns a summary with accepted/rejected counts and per-item errors.
    """

    def __init__(self, repository: MetricsRepository | None = None) -> None:
        self._repo = repository

    # -- Synchronous write (used in eager mode / tests) -------------------------

    def process_events(self, events: list[dict[str, Any]]) -> dict[str, Any]:
        """Validate and persist a batch of metric events synchronously."""
        assert self._repo is not None, "Repository required for synchronous processing"
        valid_rows, errors, total = self._validate_events(events)

        if valid_rows:
            self._repo.bulk_insert_events(valid_rows)

        return {
            "accepted": len(valid_rows),
            "rejected": total - len(valid_rows),
            "errors": errors,
        }

    def process_custom_metrics(self, metrics: list[dict[str, Any]]) -> dict[str, Any]:
        """Validate and persist a batch of custom metrics synchronously."""
        assert self._repo is not None, "Repository required for synchronous processing"
        valid_rows, errors, total = self._validate_custom_metrics(metrics)

        if valid_rows:
            self._repo.bulk_insert_custom_metrics(valid_rows)

        return {
            "accepted": len(valid_rows),
            "rejected": total - len(valid_rows),
            "errors": errors,
        }

    # -- Async dispatch (fire-and-forget via Celery) ----------------------------

    def dispatch_events_async(self, events: list[dict[str, Any]]) -> dict[str, Any]:
        """Validate events and dispatch valid ones to Celery for async write.

        Returns the ingestion summary immediately — the actual DB write
        happens in the background worker.
        """
        from app.tasks.ingestion import process_events_batch

        valid_rows, errors, total = self._validate_events(events)

        if valid_rows:
            serializable = _rows_to_json(valid_rows)
            process_events_batch.delay(serializable)

        return {
            "accepted": len(valid_rows),
            "rejected": total - len(valid_rows),
            "errors": errors,
        }

    def dispatch_custom_metrics_async(self, metrics: list[dict[str, Any]]) -> dict[str, Any]:
        """Validate custom metrics and dispatch valid ones to Celery."""
        from app.tasks.ingestion import process_custom_metrics

        valid_rows, errors, total = self._validate_custom_metrics(metrics)

        if valid_rows:
            serializable = _rows_to_json(valid_rows)
            process_custom_metrics.delay(serializable)

        return {
            "accepted": len(valid_rows),
            "rejected": total - len(valid_rows),
            "errors": errors,
        }

    # -- Validation helpers (shared between sync and async) ---------------------

    def _validate_events(
        self,
        events: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
        valid_rows: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        now = datetime.now(UTC)

        for index, event in enumerate(events):
            row, item_errors = self._validate_and_prepare_event(event, now)
            if item_errors:
                errors.extend({"index": index, **err} for err in item_errors)
            else:
                assert row is not None
                valid_rows.append(row)

        return valid_rows, errors, len(events)

    def _validate_custom_metrics(
        self,
        metrics: list[dict[str, Any]],
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
        valid_rows: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        now = datetime.now(UTC)

        for index, metric in enumerate(metrics):
            row, item_errors = self._validate_and_prepare_custom_metric(metric, now)
            if item_errors:
                errors.extend({"index": index, **err} for err in item_errors)
            else:
                assert row is not None
                valid_rows.append(row)

        return valid_rows, errors, len(metrics)

    # -- Per-item validation & preparation ------------------------------------

    def _validate_and_prepare_event(
        self,
        event: dict[str, Any],
        now: datetime,
    ) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
        errors: list[dict[str, str]] = []

        errors.extend(self._validate_name(event["name"]))

        time, ts_errors = self._parse_timestamp(event.get("timestamp"), now)
        errors.extend(ts_errors)

        tags = event.get("tags")
        if tags:
            errors.extend(self._validate_tags(tags))

        if errors:
            return None, errors

        row: dict[str, Any] = {
            "time": time,
            "name": event["name"],
            "value": event["value"],
        }
        if tags:
            row["tags"] = tags
        return row, []

    def _validate_and_prepare_custom_metric(
        self,
        metric: dict[str, Any],
        now: datetime,
    ) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
        errors: list[dict[str, str]] = []

        errors.extend(self._validate_name(metric["name"]))

        metric_type: str = metric["type"]
        if metric_type not in VALID_METRIC_TYPES:
            errors.append(
                {
                    "field": "type",
                    "message": f"Must be one of: {', '.join(sorted(VALID_METRIC_TYPES))}",
                }
            )

        if metric_type == "counter" and metric["value"] < 0:
            errors.append(
                {
                    "field": "value",
                    "message": "Counter value must be >= 0",
                }
            )

        tags = metric.get("tags")
        if tags:
            errors.extend(self._validate_tags(tags))

        if errors:
            return None, errors

        row: dict[str, Any] = {
            "time": now,
            "name": metric["name"],
            "type": metric_type,
            "value": metric["value"],
        }
        if tags:
            row["tags"] = tags
        return row, []

    # -- Shared validators ----------------------------------------------------

    @staticmethod
    def _validate_name(name: str) -> list[dict[str, str]]:
        if not name or len(name) > MAX_NAME_LENGTH:
            return [{"field": "name", "message": f"Must be 1-{MAX_NAME_LENGTH} characters"}]
        if not METRIC_NAME_PATTERN.match(name):
            return [{"field": "name", "message": "Must match pattern ^[a-z][a-z0-9_.]*$"}]
        return []

    @staticmethod
    def _parse_timestamp(
        ts: str | datetime | None,
        now: datetime,
    ) -> tuple[datetime, list[dict[str, str]]]:
        if ts is None:
            return now, []

        if isinstance(ts, datetime):
            dt = ts
        else:
            try:
                dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
            except (ValueError, AttributeError):
                return now, [
                    {"field": "timestamp", "message": "Must be a valid ISO 8601 datetime"},
                ]

        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)

        if now - dt > MAX_TIMESTAMP_AGE:
            return now, [{"field": "timestamp", "message": "Must not be older than 24 hours"}]

        return dt, []

    @staticmethod
    def _validate_tags(tags: dict[str, Any]) -> list[dict[str, str]]:
        errors: list[dict[str, str]] = []

        if len(tags) > MAX_TAGS:
            errors.append({"field": "tags", "message": f"Must have at most {MAX_TAGS} tags"})
            return errors

        for key, value in tags.items():
            if not key or len(key) > MAX_TAG_KEY_LENGTH:
                errors.append(
                    {
                        "field": f"tags.{key}",
                        "message": f"Tag key must be 1-{MAX_TAG_KEY_LENGTH} characters",
                    }
                )
            if not isinstance(value, str):
                errors.append(
                    {
                        "field": f"tags.{key}",
                        "message": "Tag value must be a string",
                    }
                )
            elif not value or len(value) > MAX_TAG_VALUE_LENGTH:
                errors.append(
                    {
                        "field": f"tags.{key}",
                        "message": f"Tag value must be 1-{MAX_TAG_VALUE_LENGTH} characters",
                    }
                )

        return errors


# -- Module-level helpers for Celery serialization ----------------------------


def _rows_to_json(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert validated row dicts to JSON-serialisable form (datetime → ISO str)."""
    return [
        {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in row.items()}
        for row in rows
    ]


def rows_from_json(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Convert deserialized row dicts from Celery back (ISO str → datetime).

    Called by ingestion tasks before writing to the repository.
    """
    out: list[dict[str, Any]] = []
    for row in rows:
        converted = dict(row)
        if "time" in converted and isinstance(converted["time"], str):
            converted["time"] = datetime.fromisoformat(converted["time"])
        out.append(converted)
    return out
