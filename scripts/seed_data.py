#!/usr/bin/env python3
"""Seed the development database with realistic test data.

Usage:
    FLASK_ENV=development python scripts/seed_data.py

Creates:
    - API keys (printed to stdout for use in testing)
    - Metric events for the last 24 hours
    - Custom metrics (counters, gauges)
    - Alert rules
    - A dashboard with widgets
"""

from __future__ import annotations

import hashlib
import random
import secrets
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

# Ensure src/ is on the path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sqlalchemy import insert, text

from app import create_app
from app.extensions import db
from app.models.alert_rule import AlertRule
from app.models.api_key import ApiKey
from app.models.custom_metric import CustomMetric
from app.models.dashboard import Dashboard
from app.models.metric_event import MetricEvent
from app.models.widget import Widget

# ── Configuration ────────────────────────────────────────────────────

SERVICES = ["payment-api", "order-service", "user-service", "gateway"]
ENDPOINTS = ["/checkout", "/products", "/users", "/health", "/orders", "/login"]
METHODS = ["GET", "POST", "PUT", "DELETE"]
STATUS_CODES = ["200", "201", "204", "400", "404", "500"]

HOURS_BACK = 24
EVENTS_PER_MINUTE = 5


def _hash_key(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def seed_api_keys() -> list[dict[str, str]]:
    """Create API keys and return their raw values."""
    keys_info: list[dict[str, str]] = []

    specs = [
        ("Development Key", "default"),
        ("Load Test Key", "premium"),
        ("Read-Only Key", "default"),
    ]

    for name, tier in specs:
        raw_key = f"mak_{secrets.token_hex(24)}"
        api_key = ApiKey(
            key_hash=_hash_key(raw_key),
            name=name,
            rate_limit_tier=tier,
        )
        db.session.add(api_key)
        keys_info.append({"name": name, "key": raw_key, "tier": tier, "id": api_key.id})

    db.session.commit()
    return keys_info


def seed_metric_events() -> int:
    """Generate realistic HTTP request duration events for the last 24 hours."""
    now = datetime.now(UTC)
    start = now - timedelta(hours=HOURS_BACK)
    rows: list[dict[str, object]] = []
    total = 0

    current = start
    while current < now:
        for _ in range(EVENTS_PER_MINUTE):
            service = random.choice(SERVICES)
            endpoint = random.choice(ENDPOINTS)
            method = random.choice(METHODS)
            status = random.choice(STATUS_CODES)

            # Simulate realistic latency distribution (log-normal-ish)
            base_latency = random.gauss(80, 30)
            if endpoint == "/checkout":
                base_latency += random.gauss(60, 20)
            if status == "500":
                base_latency += random.gauss(200, 50)
            value = max(5.0, base_latency)

            rows.append({
                "time": current + timedelta(seconds=random.uniform(0, 60)),
                "name": "http_request_duration_ms",
                "value": round(value, 2),
                "tags": {
                    "service": service,
                    "endpoint": endpoint,
                    "method": method,
                    "status_code": status,
                },
            })

        current += timedelta(minutes=1)

        # Flush in batches of 5000 to avoid memory issues
        if len(rows) >= 5000:
            db.session.execute(insert(MetricEvent).values(rows))
            db.session.commit()
            total += len(rows)
            print(f"  ... inserted {total} events (ongoing)")
            rows = []

    if rows:
        db.session.execute(insert(MetricEvent).values(rows))
        db.session.commit()
        total += len(rows)

    return total


def seed_custom_metrics() -> int:
    """Generate counter and gauge custom metrics."""
    now = datetime.now(UTC)
    start = now - timedelta(hours=HOURS_BACK)
    rows: list[dict[str, object]] = []
    total = 0

    current = start
    while current < now:
        for service in SERVICES:
            # Orders counter
            rows.append({
                "time": current,
                "name": "orders_total",
                "type": "counter",
                "value": float(random.randint(0, 5)),
                "tags": {"service": service, "region": random.choice(["eu-west-1", "us-east-1"])},
            })

            # Memory gauge
            rows.append({
                "time": current,
                "name": "memory_usage_bytes",
                "type": "gauge",
                "value": float(random.randint(500_000_000, 900_000_000)),
                "tags": {"service": service, "instance": f"pod-{random.randint(1, 4)}"},
            })

            # CPU gauge
            rows.append({
                "time": current,
                "name": "cpu_utilization",
                "type": "gauge",
                "value": round(random.uniform(10.0, 85.0), 1),
                "tags": {"service": service, "instance": f"pod-{random.randint(1, 4)}"},
            })

        current += timedelta(minutes=5)

        if len(rows) >= 5000:
            db.session.execute(insert(CustomMetric).values(rows))
            db.session.commit()
            total += len(rows)
            rows = []

    if rows:
        db.session.execute(insert(CustomMetric).values(rows))
        db.session.commit()
        total += len(rows)

    return total


def seed_alert_rules() -> int:
    """Create a set of alert rules."""
    rules = [
        {
            "name": "High checkout latency (p95)",
            "metric_name": "http_request_duration_ms",
            "aggregation": "p95",
            "operator": "gt",
            "threshold": 500.0,
            "window": "5m",
            "tags_filter": {"service": "payment-api", "endpoint": "/checkout"},
            "severity": "critical",
            "cooldown_minutes": 15,
        },
        {
            "name": "High error rate",
            "metric_name": "http_request_duration_ms",
            "aggregation": "count",
            "operator": "gt",
            "threshold": 100.0,
            "window": "5m",
            "tags_filter": {"status_code": "500"},
            "severity": "critical",
            "cooldown_minutes": 10,
        },
        {
            "name": "Elevated gateway latency",
            "metric_name": "http_request_duration_ms",
            "aggregation": "avg",
            "operator": "gt",
            "threshold": 200.0,
            "window": "15m",
            "tags_filter": {"service": "gateway"},
            "severity": "warning",
            "cooldown_minutes": 30,
        },
        {
            "name": "High memory usage",
            "metric_name": "memory_usage_bytes",
            "aggregation": "max",
            "operator": "gt",
            "threshold": 850_000_000.0,
            "window": "5m",
            "tags_filter": {},
            "severity": "warning",
            "cooldown_minutes": 20,
        },
        {
            "name": "Low order rate",
            "metric_name": "orders_total",
            "aggregation": "sum",
            "operator": "lt",
            "threshold": 5.0,
            "window": "1h",
            "tags_filter": {},
            "severity": "info",
            "cooldown_minutes": 60,
        },
    ]

    created = 0
    for rule_data in rules:
        existing = db.session.query(AlertRule).filter_by(name=rule_data["name"]).first()
        if existing:
            continue
        rule = AlertRule(**rule_data)
        db.session.add(rule)
        created += 1

    db.session.commit()
    return created


def seed_dashboards() -> int:
    """Create a dashboard with widgets."""
    name = "Payment Service Overview"
    existing = db.session.query(Dashboard).filter_by(name=name).first()
    if existing:
        print(f"  Dashboard '{name}' already exists, skipping")
        return 0

    dashboard = Dashboard(
        name=name,
        description="Key metrics for the payment processing pipeline",
    )
    db.session.add(dashboard)
    db.session.flush()

    widgets_data = [
        {
            "title": "Request Latency (p95)",
            "type": "timeseries",
            "metric_name": "http_request_duration_ms",
            "aggregation": "p95",
            "tags_filter": {"service": "payment-api"},
            "position_x": 0,
            "position_y": 0,
            "position_w": 6,
            "position_h": 4,
        },
        {
            "title": "Total Orders",
            "type": "counter",
            "metric_name": "orders_total",
            "aggregation": "sum",
            "tags_filter": {"service": "order-service"},
            "position_x": 6,
            "position_y": 0,
            "position_w": 3,
            "position_h": 2,
        },
        {
            "title": "Error Rate",
            "type": "timeseries",
            "metric_name": "http_request_duration_ms",
            "aggregation": "count",
            "tags_filter": {"status_code": "500"},
            "position_x": 6,
            "position_y": 2,
            "position_w": 3,
            "position_h": 2,
        },
        {
            "title": "Memory Usage",
            "type": "gauge",
            "metric_name": "memory_usage_bytes",
            "aggregation": "avg",
            "tags_filter": {"service": "payment-api"},
            "position_x": 9,
            "position_y": 0,
            "position_w": 3,
            "position_h": 2,
        },
        {
            "title": "CPU Utilization",
            "type": "gauge",
            "metric_name": "cpu_utilization",
            "aggregation": "avg",
            "tags_filter": {},
            "position_x": 9,
            "position_y": 2,
            "position_w": 3,
            "position_h": 2,
        },
    ]

    for wd in widgets_data:
        widget = Widget(dashboard_id=dashboard.id, **wd)
        db.session.add(widget)

    db.session.commit()
    return 1


def main() -> None:
    app = create_app()

    with app.app_context():
        db.session.execute(text("SELECT 1"))

        print("Seeding API keys...")
        keys = seed_api_keys()
        print(f"  Created {len(keys)} API keys:")
        for k in keys:
            print(f"    {k['name']} ({k['tier']}): {k['key']}")

        print("\nSeeding metric events...")
        count = seed_metric_events()
        print(f"  Inserted {count} metric events")

        print("\nSeeding custom metrics...")
        count = seed_custom_metrics()
        print(f"  Inserted {count} custom metrics")

        print("\nSeeding alert rules...")
        count = seed_alert_rules()
        print(f"  Created {count} alert rules")

        print("\nSeeding dashboards...")
        count = seed_dashboards()
        print(f"  Created {count} dashboard(s)")

        print("\nDone!")


if __name__ == "__main__":
    main()
