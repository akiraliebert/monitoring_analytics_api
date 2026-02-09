"""Create all tables, hypertables, and indexes.

Revision ID: 001
Revises:
Create Date: 2026-02-09
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_ID_LEN = 29


def upgrade() -> None:
    # ── metric_events (hypertable) ───────────────────────
    op.create_table(
        "metric_events",
        sa.Column("time", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("value", sa.Double(), nullable=False),
        sa.Column("tags", postgresql.JSONB(), server_default=sa.text("'{}'"), nullable=False),
        sa.PrimaryKeyConstraint("time", "name"),
    )
    op.execute("SELECT create_hypertable('metric_events', by_range('time'))")
    op.create_index("idx_metric_events_name_time", "metric_events", ["name", "time"])
    op.create_index(
        "idx_metric_events_tags", "metric_events", ["tags"], postgresql_using="gin"
    )

    # ── custom_metrics (hypertable) ──────────────────────
    op.create_table(
        "custom_metrics",
        sa.Column("time", postgresql.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("type", sa.Text(), nullable=False),
        sa.Column("value", sa.Double(), nullable=False),
        sa.Column("tags", postgresql.JSONB(), server_default=sa.text("'{}'"), nullable=False),
        sa.PrimaryKeyConstraint("time", "name"),
    )
    op.execute("SELECT create_hypertable('custom_metrics', by_range('time'))")
    op.create_index("idx_custom_metrics_name_time", "custom_metrics", ["name", "time"])
    op.create_index(
        "idx_custom_metrics_tags", "custom_metrics", ["tags"], postgresql_using="gin"
    )

    # ── alert_rules ──────────────────────────────────────
    op.create_table(
        "alert_rules",
        sa.Column("id", sa.String(_ID_LEN), nullable=False),
        sa.Column("name", sa.String(256), nullable=False),
        sa.Column("metric_name", sa.String(128), nullable=False),
        sa.Column("aggregation", sa.String(10), nullable=False),
        sa.Column("operator", sa.String(3), nullable=False),
        sa.Column("threshold", sa.Double(), nullable=False),
        sa.Column("window", sa.String(10), nullable=False),
        sa.Column("tags_filter", postgresql.JSONB(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("severity", sa.String(10), nullable=False),
        sa.Column("cooldown_minutes", sa.Integer(), server_default=sa.text("10"), nullable=False),
        sa.Column("enabled", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_triggered_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )
    op.create_index(
        "idx_alert_rules_severity",
        "alert_rules",
        ["severity"],
        postgresql_where=sa.text("enabled = true"),
    )

    # ── alert_history ────────────────────────────────────
    op.create_table(
        "alert_history",
        sa.Column("id", sa.String(_ID_LEN), nullable=False),
        sa.Column("rule_id", sa.String(_ID_LEN), nullable=False),
        sa.Column("severity", sa.String(10), nullable=False),
        sa.Column("triggered_value", sa.Double(), nullable=False),
        sa.Column("threshold", sa.Double(), nullable=False),
        sa.Column(
            "triggered_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("resolved_at", postgresql.TIMESTAMP(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["rule_id"], ["alert_rules.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_alert_history_rule_id", "alert_history", ["rule_id"])
    op.create_index("idx_alert_history_triggered_at", "alert_history", ["triggered_at"])

    # ── dashboards ───────────────────────────────────────
    op.create_table(
        "dashboards",
        sa.Column("id", sa.String(_ID_LEN), nullable=False),
        sa.Column("name", sa.String(256), nullable=False),
        sa.Column("description", sa.String(1024), nullable=True),
        sa.Column(
            "created_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            postgresql.TIMESTAMP(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name"),
    )

    # ── widgets ──────────────────────────────────────────
    op.create_table(
        "widgets",
        sa.Column("id", sa.String(_ID_LEN), nullable=False),
        sa.Column("dashboard_id", sa.String(_ID_LEN), nullable=False),
        sa.Column("title", sa.String(128), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("metric_name", sa.String(128), nullable=False),
        sa.Column("aggregation", sa.String(10), nullable=False),
        sa.Column("tags_filter", postgresql.JSONB(), server_default=sa.text("'{}'"), nullable=False),
        sa.Column("position_x", sa.Integer(), nullable=False),
        sa.Column("position_y", sa.Integer(), nullable=False),
        sa.Column("position_w", sa.Integer(), nullable=False),
        sa.Column("position_h", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["dashboard_id"], ["dashboards.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("idx_widgets_dashboard_id", "widgets", ["dashboard_id"])


def downgrade() -> None:
    op.drop_table("widgets")
    op.drop_table("dashboards")
    op.drop_table("alert_history")
    op.drop_table("alert_rules")
    op.drop_table("custom_metrics")
    op.drop_table("metric_events")
