from __future__ import annotations

from functools import partial
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.common.constants import PREFIXED_ID_LEN
from app.common.id_utils import generate_prefixed_id
from app.extensions import db

if TYPE_CHECKING:
    from app.models.dashboard import Dashboard


class Widget(db.Model):  # type: ignore[name-defined, misc]
    """Single widget on a dashboard."""

    __tablename__ = "widgets"
    __table_args__ = (Index("idx_widgets_dashboard_id", "dashboard_id"),)

    id: Mapped[str] = mapped_column(
        String(PREFIXED_ID_LEN),
        primary_key=True,
        default=partial(generate_prefixed_id, "wg_"),
    )
    dashboard_id: Mapped[str] = mapped_column(
        String(PREFIXED_ID_LEN), ForeignKey("dashboards.id", ondelete="CASCADE")
    )
    title: Mapped[str] = mapped_column(String(128))
    type: Mapped[str] = mapped_column(String(20))
    metric_name: Mapped[str] = mapped_column(String(128))
    aggregation: Mapped[str] = mapped_column(String(10))
    tags_filter: Mapped[dict[str, str]] = mapped_column(JSONB, server_default=text("'{}'"))
    position_x: Mapped[int] = mapped_column(Integer)
    position_y: Mapped[int] = mapped_column(Integer)
    position_w: Mapped[int] = mapped_column(Integer)
    position_h: Mapped[int] = mapped_column(Integer)

    dashboard: Mapped[Dashboard] = relationship("Dashboard", back_populates="widgets")
