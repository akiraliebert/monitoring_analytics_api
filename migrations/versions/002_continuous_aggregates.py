"""Add continuous aggregates and retention policies.

Revision ID: 002
Revises: 001
Create Date: 2026-02-09
"""

from collections.abc import Sequence

from alembic import op

revision: str = "002"
down_revision: str = "001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Enable toolkit extension for percentile functions (approx_percentile, percentile_agg)
    op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb_toolkit CASCADE")

    # ── metrics_1m: 1-minute continuous aggregate ──────────────
    op.execute("""
        CREATE MATERIALIZED VIEW metrics_1m
        WITH (timescaledb.continuous) AS
        SELECT
            time_bucket('1 minute', time) AS bucket,
            name,
            tags,
            avg(value)                                     AS avg_value,
            min(value)                                     AS min_value,
            max(value)                                     AS max_value,
            count(*)                                       AS sample_count,
            approx_percentile(0.95, percentile_agg(value)) AS p95,
            approx_percentile(0.99, percentile_agg(value)) AS p99
        FROM metric_events
        GROUP BY bucket, name, tags
        WITH NO DATA
    """)

    # ── metrics_1h: 1-hour cascade from metrics_1m ─────────────
    op.execute("""
        CREATE MATERIALIZED VIEW metrics_1h
        WITH (timescaledb.continuous) AS
        SELECT
            time_bucket('1 hour', bucket) AS bucket,
            name,
            tags,
            avg(avg_value)                AS avg_value,
            min(min_value)                AS min_value,
            max(max_value)                AS max_value,
            sum(sample_count)             AS sample_count
        FROM metrics_1m
        GROUP BY time_bucket('1 hour', bucket), name, tags
        WITH NO DATA
    """)

    # ── metrics_1d: 1-day cascade from metrics_1h ──────────────
    op.execute("""
        CREATE MATERIALIZED VIEW metrics_1d
        WITH (timescaledb.continuous) AS
        SELECT
            time_bucket('1 day', bucket) AS bucket,
            name,
            tags,
            avg(avg_value)               AS avg_value,
            min(min_value)               AS min_value,
            max(max_value)               AS max_value,
            sum(sample_count)            AS sample_count
        FROM metrics_1h
        GROUP BY time_bucket('1 day', bucket), name, tags
        WITH NO DATA
    """)

    # ── Refresh policies for continuous aggregates ─────────────
    op.execute("""
        SELECT add_continuous_aggregate_policy('metrics_1m',
            start_offset    => INTERVAL '30 minutes',
            end_offset      => INTERVAL '1 minute',
            schedule_interval => INTERVAL '1 minute')
    """)

    op.execute("""
        SELECT add_continuous_aggregate_policy('metrics_1h',
            start_offset    => INTERVAL '3 hours',
            end_offset      => INTERVAL '1 hour',
            schedule_interval => INTERVAL '1 hour')
    """)

    op.execute("""
        SELECT add_continuous_aggregate_policy('metrics_1d',
            start_offset    => INTERVAL '3 days',
            end_offset      => INTERVAL '1 day',
            schedule_interval => INTERVAL '1 day')
    """)

    # ── Retention policies ─────────────────────────────────────
    op.execute("SELECT add_retention_policy('metric_events', INTERVAL '7 days')")
    op.execute("SELECT add_retention_policy('custom_metrics', INTERVAL '7 days')")
    op.execute("SELECT add_retention_policy('metrics_1m', INTERVAL '30 days')")
    op.execute("SELECT add_retention_policy('metrics_1h', INTERVAL '365 days')")
    # metrics_1d: no retention — kept forever


def downgrade() -> None:
    # ── Remove retention policies ──────────────────────────────
    op.execute("SELECT remove_retention_policy('metrics_1h', if_exists => true)")
    op.execute("SELECT remove_retention_policy('metrics_1m', if_exists => true)")
    op.execute("SELECT remove_retention_policy('custom_metrics', if_exists => true)")
    op.execute("SELECT remove_retention_policy('metric_events', if_exists => true)")

    # ── Drop continuous aggregates (reverse order) ─────────────
    op.execute("DROP MATERIALIZED VIEW IF EXISTS metrics_1d CASCADE")
    op.execute("DROP MATERIALIZED VIEW IF EXISTS metrics_1h CASCADE")
    op.execute("DROP MATERIALIZED VIEW IF EXISTS metrics_1m CASCADE")
