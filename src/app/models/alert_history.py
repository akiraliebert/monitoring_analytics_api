from __future__ import annotations

from datetime import datetime  # noqa: TC003 — required at runtime by SQLAlchemy Mapped[]
from functools import partial
from typing import TYPE_CHECKING

from sqlalchemy import Double, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.common.constants import PREFIXED_ID_LEN
from app.common.id_utils import generate_prefixed_id
from app.extensions import db

if TYPE_CHECKING:
    from app.models.alert_rule import AlertRule


class AlertHistory(db.Model):  # type: ignore[name-defined, misc]
    """Record of an alert rule firing."""

    __tablename__ = "alert_history"
    __table_args__ = (
        Index("idx_alert_history_rule_id", "rule_id"),
        Index("idx_alert_history_triggered_at", "triggered_at"),
    )

    id: Mapped[str] = mapped_column(
        String(PREFIXED_ID_LEN),
        primary_key=True,
        default=partial(generate_prefixed_id, "ah_"),
    )
    rule_id: Mapped[str] = mapped_column(
        String(PREFIXED_ID_LEN), ForeignKey("alert_rules.id"), nullable=False
    )
    severity: Mapped[str] = mapped_column(String(10))
    triggered_value: Mapped[float] = mapped_column(Double)
    threshold: Mapped[float] = mapped_column(Double)
    triggered_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )
    resolved_at: Mapped[datetime | None] = mapped_column(TIMESTAMP(timezone=True), nullable=True)

    rule: Mapped[AlertRule] = relationship("AlertRule", back_populates="history")
