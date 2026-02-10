from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import structlog

from app.common.exceptions import ConflictError, NotFoundError
from app.common.pagination import DEFAULT_PER_PAGE, PaginationMeta, validate_pagination

if TYPE_CHECKING:
    from app.models.alert_history import AlertHistory
    from app.models.alert_rule import AlertRule
    from app.repositories.alert_repo import AlertRepository
    from app.repositories.analytics_repo import AnalyticsRepository
    from app.repositories.cache_repo import CacheRepository

log = structlog.get_logger(__name__)

_OP_SYMBOLS: dict[str, str] = {
    "gt": ">",
    "gte": ">=",
    "lt": "<",
    "lte": "<=",
    "eq": "==",
}

_OPERATORS: dict[str, object] = {
    "gt": lambda v, t: v > t,
    "gte": lambda v, t: v >= t,
    "lt": lambda v, t: v < t,
    "lte": lambda v, t: v <= t,
    "eq": lambda v, t: v == t,
}


class AlertService:
    """Business logic for alert rules and alert history management."""

    def __init__(
        self,
        alert_repo: AlertRepository,
        analytics_repo: AnalyticsRepository,
        cache_repo: CacheRepository | None = None,
    ) -> None:
        self._alerts = alert_repo
        self._analytics = analytics_repo
        self._cache = cache_repo

    @classmethod
    def create(cls) -> AlertService:
        from app.extensions import db, redis_client
        from app.repositories.alert_repo import AlertRepository as AlertRepo
        from app.repositories.analytics_repo import AnalyticsRepository as AnalyticsRepo
        from app.repositories.cache_repo import CacheRepository as CacheRepo

        session = db.session
        return cls(
            AlertRepo(session),  # type: ignore[arg-type]
            AnalyticsRepo(session),  # type: ignore[arg-type]
            CacheRepo(redis_client.client),
        )

    # ── CRUD ──────────────────────────────────────────────────────────────

    def create_rule(self, data: dict[str, Any]) -> dict[str, Any]:
        existing = self._alerts.get_rule_by_name(data["name"])
        if existing:
            raise ConflictError(f"Alert rule with name '{data['name']}' already exists")

        rule = self._alerts.create_rule(data)
        self._alerts._session.commit()
        return _rule_to_detail(rule)

    def update_rule(self, rule_id: str, data: dict[str, Any]) -> dict[str, Any]:
        rule = self._alerts.get_rule_by_id(rule_id)
        if not rule:
            raise NotFoundError("Alert rule", rule_id)

        if "name" in data and data["name"] != rule.name:
            existing = self._alerts.get_rule_by_name(data["name"])
            if existing:
                raise ConflictError(f"Alert rule with name '{data['name']}' already exists")

        rule = self._alerts.update_rule(rule, data)
        self._alerts._session.commit()
        return _rule_to_detail(rule)

    def delete_rule(self, rule_id: str) -> None:
        rule = self._alerts.get_rule_by_id(rule_id)
        if not rule:
            raise NotFoundError("Alert rule", rule_id)
        self._alerts.delete_rule(rule)
        self._alerts._session.commit()

    def list_rules(
        self,
        severity: str | None = None,
        enabled: bool | None = None,
        page: int = 1,
        per_page: int = DEFAULT_PER_PAGE,
    ) -> dict[str, Any]:
        validate_pagination(page, per_page)

        result = self._alerts.list_rules(
            severity=severity,
            enabled=enabled,
            page=page,
            per_page=per_page,
        )
        items: list[AlertRule] = result["items"]
        total: int = result["total"]
        pages = max(1, math.ceil(total / per_page))

        return {
            "items": [_rule_to_list_item(r) for r in items],
            "pagination": PaginationMeta(
                page=page,
                per_page=per_page,
                total=total,
                pages=pages,
            ).to_dict(),
        }

    def get_alert_history(
        self,
        rule_id: str | None = None,
        severity: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        page: int = 1,
        per_page: int = DEFAULT_PER_PAGE,
    ) -> dict[str, Any]:
        validate_pagination(page, per_page)

        result = self._alerts.list_history(
            rule_id=rule_id,
            severity=severity,
            start=start,
            end=end,
            page=page,
            per_page=per_page,
        )
        items: list[AlertHistory] = result["items"]
        total: int = result["total"]
        pages = max(1, math.ceil(total / per_page))

        return {
            "items": [_history_to_dict(h) for h in items],
            "pagination": PaginationMeta(
                page=page,
                per_page=per_page,
                total=total,
                pages=pages,
            ).to_dict(),
        }

    # ── Periodic checks ───────────────────────────────────────────────────

    def check_rules(self) -> dict[str, Any]:
        """Check all active alert rules against current metric values.

        Skips rules that:
        - Already checked in this minute window (Redis idempotency key)
        - Already have an unresolved alert (DB-level check)
        - Are within cooldown period since last trigger
        - Have no data for the queried window
        """
        rules = self._alerts.get_active_rules()
        unresolved_rule_ids = {a.rule_id for a in self._alerts.get_unresolved_alerts()}

        triggered = 0
        checked = 0
        now = datetime.now(UTC)
        minute_bucket = now.strftime("%Y%m%d%H%M")

        for rule in rules:
            checked += 1

            if self._cache is not None:
                idempotency_key = f"alert_check:{rule.id}:{minute_bucket}"
                try:
                    if self._cache._redis.exists(idempotency_key):
                        continue
                except Exception:
                    log.warning("alert_idempotency_check_failed", rule_id=rule.id)

            if rule.id in unresolved_rule_ids:
                self._set_idempotency_key(rule.id, minute_bucket, rule.cooldown_minutes)
                continue

            if rule.last_triggered_at:
                cooldown = timedelta(minutes=rule.cooldown_minutes)
                if now - rule.last_triggered_at < cooldown:
                    self._set_idempotency_key(rule.id, minute_bucket, rule.cooldown_minutes)
                    continue

            value = self._analytics.get_metric_aggregate(
                metric_name=rule.metric_name,
                aggregation=rule.aggregation,
                window=rule.window,
                tags_filter=rule.tags_filter or None,
            )

            if value is None:
                self._set_idempotency_key(rule.id, minute_bucket, rule.cooldown_minutes)
                continue

            if _check_threshold(value, rule.operator, rule.threshold):
                entry = self._alerts.create_history_entry(
                    {
                        "rule_id": rule.id,
                        "severity": rule.severity,
                        "triggered_value": value,
                        "threshold": rule.threshold,
                        "triggered_at": now,
                    }
                )
                if entry is not None:
                    self._alerts.update_last_triggered(rule, now)
                    triggered += 1

            self._set_idempotency_key(rule.id, minute_bucket, rule.cooldown_minutes)

        return {"checked": checked, "triggered": triggered}

    def _set_idempotency_key(
        self,
        rule_id: str,
        minute_bucket: str,
        cooldown_minutes: int,
    ) -> None:
        if self._cache is None:
            return
        key = f"alert_check:{rule_id}:{minute_bucket}"
        ttl = cooldown_minutes * 60
        try:
            self._cache._redis.set(key, "1", ex=ttl)
        except Exception:
            log.warning("alert_idempotency_set_failed", rule_id=rule_id)

    def resolve_alerts(self) -> dict[str, Any]:
        """Check unresolved alerts and resolve those whose condition is no longer met."""
        unresolved = self._alerts.get_unresolved_alerts()
        resolved = 0
        now = datetime.now(UTC)

        for alert in unresolved:
            rule = alert.rule
            if not rule or not rule.enabled:
                self._alerts.resolve_alert(alert, now)
                resolved += 1
                continue

            value = self._analytics.get_metric_aggregate(
                metric_name=rule.metric_name,
                aggregation=rule.aggregation,
                window=rule.window,
                tags_filter=rule.tags_filter or None,
            )

            if value is None or not _check_threshold(value, rule.operator, rule.threshold):
                self._alerts.resolve_alert(alert, now)
                resolved += 1

        return {"checked": len(unresolved), "resolved": resolved}


# ── Module-level helpers ─────────────────────────────────────────────────


def _check_threshold(value: float, operator: str, threshold: float) -> bool:
    fn = _OPERATORS.get(operator)
    if fn is None:
        return False
    return fn(value, threshold)  # type: ignore[operator,no-any-return]


def _rule_to_detail(rule: AlertRule) -> dict[str, Any]:
    """Full alert rule representation for create/update responses."""
    return {
        "id": rule.id,
        "name": rule.name,
        "metric_name": rule.metric_name,
        "condition": {
            "aggregation": rule.aggregation,
            "operator": rule.operator,
            "threshold": rule.threshold,
            "window": rule.window,
        },
        "tags_filter": rule.tags_filter or {},
        "severity": rule.severity,
        "cooldown_minutes": rule.cooldown_minutes,
        "enabled": rule.enabled,
        "created_at": rule.created_at.isoformat() if rule.created_at else None,
        "updated_at": rule.updated_at.isoformat() if rule.updated_at else None,
    }


def _rule_to_list_item(rule: AlertRule) -> dict[str, Any]:
    """Compact alert rule representation for list responses."""
    return {
        "id": rule.id,
        "name": rule.name,
        "metric_name": rule.metric_name,
        "severity": rule.severity,
        "enabled": rule.enabled,
        "last_triggered_at": (
            rule.last_triggered_at.isoformat() if rule.last_triggered_at else None
        ),
        "created_at": rule.created_at.isoformat() if rule.created_at else None,
    }


def _history_to_dict(entry: AlertHistory) -> dict[str, Any]:
    """Alert history item representation."""
    rule = entry.rule
    condition_str = ""
    if rule:
        op_sym = _OP_SYMBOLS.get(rule.operator, rule.operator)
        condition_str = f"{rule.aggregation} {op_sym} {rule.threshold} over {rule.window}"

    return {
        "id": entry.id,
        "rule_id": entry.rule_id,
        "rule_name": rule.name if rule else None,
        "severity": entry.severity,
        "triggered_at": entry.triggered_at.isoformat() if entry.triggered_at else None,
        "resolved_at": entry.resolved_at.isoformat() if entry.resolved_at else None,
        "value": entry.triggered_value,
        "threshold": entry.threshold,
        "condition": condition_str,
    }
