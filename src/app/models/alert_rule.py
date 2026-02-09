from __future__ import annotations

from datetime import datetime  # noqa: TC003 — required at runtime by SQLAlchemy Mapped[]
from functools import partial
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, Double, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.common.constants import PREFIXED_ID_LEN
from app.common.id_utils import generate_prefixed_id
from app.extensions import db

if TYPE_CHECKING:
    from app.models.alert_history import AlertHistory


class AlertRule(db.Model):  # type: ignore[name-defined, misc]
    """Alert rule that defines a threshold condition on a metric."""

    __tablename__ = "alert_rules"
    __table_args__ = (
        Index(
            "idx_alert_rules_severity",
            "severity",
            postgresql_where=text("enabled = true"),
        ),
    )

    id: Mapped[str] = mapped_column(
        String(PREFIXED_ID_LEN),
        primary_key=True,
        default=partial(generate_prefixed_id, "ar_"),
    )
    name: Mapped[str] = mapped_column(String(256), unique=True)
    metric_name: Mapped[str] = mapped_column(String(128))
    aggregation: Mapped[str] = mapped_column(String(10))
    operator: Mapped[str] = mapped_column(String(3))
    threshold: Mapped[float] = mapped_column(Double)
    window: Mapped[str] = mapped_column(String(10))
    tags_filter: Mapped[dict[str, str]] = mapped_column(JSONB, server_default=text("'{}'"))
    severity: Mapped[str] = mapped_column(String(10))
    cooldown_minutes: Mapped[int] = mapped_column(Integer, default=10, server_default=text("10"))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
    last_triggered_at: Mapped[datetime | None] = mapped_column(
        TIMESTAMP(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    history: Mapped[list[AlertHistory]] = relationship(
        "AlertHistory", back_populates="rule", passive_deletes=True
    )
