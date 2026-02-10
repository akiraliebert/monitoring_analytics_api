from __future__ import annotations

from typing import TYPE_CHECKING, Any

import structlog
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models.alert_history import AlertHistory
from app.models.alert_rule import AlertRule

if TYPE_CHECKING:
    from datetime import datetime

    from sqlalchemy.orm import Session

log = structlog.get_logger(__name__)


class AlertRepository:
    """Data access layer for alert rules and alert history (regular PostgreSQL tables)."""

    def __init__(self, session: Session) -> None:
        self._session = session

    # ── Alert Rules CRUD ──────────────────────────────────────────────────

    def create_rule(self, data: dict[str, Any]) -> AlertRule:
        rule = AlertRule(**data)
        self._session.add(rule)
        self._session.flush()
        return rule

    def get_rule_by_id(self, rule_id: str) -> AlertRule | None:
        return self._session.get(AlertRule, rule_id)

    def get_rule_by_name(self, name: str) -> AlertRule | None:
        stmt = select(AlertRule).where(AlertRule.name == name)
        return self._session.execute(stmt).scalar_one_or_none()

    def list_rules(
        self,
        severity: str | None = None,
        enabled: bool | None = None,
        page: int = 1,
        per_page: int = 50,
    ) -> dict[str, Any]:
        stmt = select(AlertRule)
        count_stmt = select(func.count()).select_from(AlertRule)

        if severity is not None:
            stmt = stmt.where(AlertRule.severity == severity)
            count_stmt = count_stmt.where(AlertRule.severity == severity)
        if enabled is not None:
            stmt = stmt.where(AlertRule.enabled == enabled)
            count_stmt = count_stmt.where(AlertRule.enabled == enabled)

        total: int = self._session.execute(count_stmt).scalar() or 0
        offset = (page - 1) * per_page

        stmt = stmt.order_by(AlertRule.created_at.desc()).offset(offset).limit(per_page)
        items = list(self._session.execute(stmt).scalars().all())

        return {"items": items, "total": total}

    def update_rule(self, rule: AlertRule, data: dict[str, Any]) -> AlertRule:
        for key, value in data.items():
            setattr(rule, key, value)
        self._session.flush()
        return rule

    def delete_rule(self, rule: AlertRule) -> None:
        self._session.delete(rule)
        self._session.flush()

    def get_active_rules(self) -> list[AlertRule]:
        stmt = select(AlertRule).where(AlertRule.enabled.is_(True))
        return list(self._session.execute(stmt).scalars().all())

    # ── Alert History ─────────────────────────────────────────────────────

    def create_history_entry(self, data: dict[str, Any]) -> AlertHistory | None:
        """Create an alert history entry.

        Returns None when a duplicate unresolved alert already exists for the
        same rule_id (caught via the partial unique index).
        """
        entry = AlertHistory(**data)
        self._session.add(entry)
        try:
            self._session.flush()
        except IntegrityError:
            self._session.rollback()
            log.info(
                "duplicate_unresolved_alert_skipped",
                rule_id=data.get("rule_id"),
            )
            return None
        return entry

    def list_history(
        self,
        rule_id: str | None = None,
        severity: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        page: int = 1,
        per_page: int = 50,
    ) -> dict[str, Any]:
        stmt = select(AlertHistory)
        count_stmt = select(func.count()).select_from(AlertHistory)

        if rule_id is not None:
            stmt = stmt.where(AlertHistory.rule_id == rule_id)
            count_stmt = count_stmt.where(AlertHistory.rule_id == rule_id)
        if severity is not None:
            stmt = stmt.where(AlertHistory.severity == severity)
            count_stmt = count_stmt.where(AlertHistory.severity == severity)
        if start is not None:
            stmt = stmt.where(AlertHistory.triggered_at >= start)
            count_stmt = count_stmt.where(AlertHistory.triggered_at >= start)
        if end is not None:
            stmt = stmt.where(AlertHistory.triggered_at < end)
            count_stmt = count_stmt.where(AlertHistory.triggered_at < end)

        total: int = self._session.execute(count_stmt).scalar() or 0
        offset = (page - 1) * per_page

        stmt = stmt.order_by(AlertHistory.triggered_at.desc()).offset(offset).limit(per_page)
        items = list(self._session.execute(stmt).scalars().all())

        return {"items": items, "total": total}

    def get_unresolved_alerts(self) -> list[AlertHistory]:
        stmt = (
            select(AlertHistory)
            .where(AlertHistory.resolved_at.is_(None))
            .order_by(AlertHistory.triggered_at.desc())
        )
        return list(self._session.execute(stmt).scalars().all())

    def resolve_alert(self, alert: AlertHistory, resolved_at: datetime) -> None:
        alert.resolved_at = resolved_at
        self._session.flush()

    def update_last_triggered(self, rule: AlertRule, triggered_at: datetime) -> None:
        rule.last_triggered_at = triggered_at
        self._session.flush()
