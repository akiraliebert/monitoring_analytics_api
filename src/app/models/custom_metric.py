from __future__ import annotations

from datetime import datetime  # noqa: TC003 — required at runtime by SQLAlchemy Mapped[]

from sqlalchemy import Double, Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db


class CustomMetric(db.Model):  # type: ignore[name-defined, misc]
    """Custom named metric (counter/gauge/histogram) in a TimescaleDB hypertable.

    The composite (time, name) key is declared for SQLAlchemy's ORM mapper.
    The actual hypertable is created in the Alembic migration.
    """

    __tablename__ = "custom_metrics"
    __table_args__ = (
        Index("idx_custom_metrics_name_time", "name", "time"),
        Index("idx_custom_metrics_tags", "tags", postgresql_using="gin"),
        {"implicit_returning": False},
    )

    time: Mapped[datetime] = mapped_column(TIMESTAMP(timezone=True), primary_key=True)
    name: Mapped[str] = mapped_column(Text, primary_key=True)
    type: Mapped[str] = mapped_column(Text)
    value: Mapped[float] = mapped_column(Double)
    tags: Mapped[dict[str, str]] = mapped_column(JSONB, server_default=text("'{}'"))
