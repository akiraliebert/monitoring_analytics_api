from __future__ import annotations

from datetime import datetime  # noqa: TC003 — required at runtime by SQLAlchemy Mapped[]
from functools import partial
from typing import TYPE_CHECKING

from sqlalchemy import String, func
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.common.constants import PREFIXED_ID_LEN
from app.common.id_utils import generate_prefixed_id
from app.extensions import db

if TYPE_CHECKING:
    from app.models.widget import Widget


class Dashboard(db.Model):  # type: ignore[name-defined, misc]
    """User-configured monitoring dashboard."""

    __tablename__ = "dashboards"

    id: Mapped[str] = mapped_column(
        String(PREFIXED_ID_LEN),
        primary_key=True,
        default=partial(generate_prefixed_id, "db_"),
    )
    name: Mapped[str] = mapped_column(String(256), unique=True)
    description: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    widgets: Mapped[list[Widget]] = relationship(
        "Widget", back_populates="dashboard", cascade="all, delete-orphan", passive_deletes=True
    )
