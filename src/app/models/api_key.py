from __future__ import annotations

from datetime import datetime  # noqa: TC003 — required at runtime by SQLAlchemy Mapped[]
from functools import partial

from sqlalchemy import Boolean, String, func, text
from sqlalchemy.dialects.postgresql import TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column

from app.common.constants import PREFIXED_ID_LEN
from app.common.id_utils import generate_prefixed_id
from app.extensions import db


class ApiKey(db.Model):  # type: ignore[name-defined, misc]
    """API key for authentication. Raw key is hashed with SHA-256 before storage."""

    __tablename__ = "api_keys"

    id: Mapped[str] = mapped_column(
        String(PREFIXED_ID_LEN),
        primary_key=True,
        default=partial(generate_prefixed_id, "ak_"),
    )
    key_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(256))
    rate_limit_tier: Mapped[str] = mapped_column(
        String(20), default="default", server_default=text("'default'")
    )
    created_at: Mapped[datetime] = mapped_column(
        TIMESTAMP(timezone=True), server_default=func.now()
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default=text("true"))
