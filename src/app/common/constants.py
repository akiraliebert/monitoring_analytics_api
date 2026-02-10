from __future__ import annotations

# Length of prefixed ULID identifiers: 3-char prefix + 26-char ULID
PREFIXED_ID_LEN = 29

# ── Domain value sets ────────────────────────────────────────────────────

VALID_AGGREGATIONS = ("avg", "min", "max", "p95", "p99", "count", "sum")
VALID_OPERATORS = ("gt", "gte", "lt", "lte", "eq")
VALID_WINDOWS = ("1m", "5m", "15m", "1h")
VALID_SEVERITIES = ("info", "warning", "critical")
VALID_WIDGET_TYPES = ("timeseries", "counter", "gauge", "table")

# ── TTLs ─────────────────────────────────────────────────────────────────

EXPORT_STATUS_TTL = 86400  # 24 hours
