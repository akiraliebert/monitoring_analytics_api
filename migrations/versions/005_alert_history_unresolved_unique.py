"""Add partial unique index on alert_history for unresolved alerts.

Ensures at most one unresolved alert per rule_id, preventing race conditions
when concurrent check_alert_rules tasks evaluate the same rule.

Revision ID: 005
Revises: 004
Create Date: 2026-02-10
"""

from collections.abc import Sequence

from alembic import op

revision: str = "005"
down_revision: str | None = "004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "CREATE UNIQUE INDEX idx_alert_history_unresolved_rule "
        "ON alert_history (rule_id) WHERE resolved_at IS NULL"
    )


def downgrade() -> None:
    op.drop_index("idx_alert_history_unresolved_rule", table_name="alert_history")
