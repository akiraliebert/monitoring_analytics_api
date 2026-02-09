from __future__ import annotations

from marshmallow import Schema, fields


class HealthCheckSchema(Schema):
    """Schema for an individual service health check."""

    status = fields.String(required=True, metadata={"description": "healthy or unhealthy"})
    latency_ms = fields.Float(allow_none=True, load_default=None)
    active_workers = fields.Integer(load_default=None)


class HealthResponseSchema(Schema):
    """Response for GET /admin/health."""

    status = fields.String(required=True, metadata={"description": "healthy or degraded"})
    version = fields.String(required=True)
    uptime_seconds = fields.Float(required=True)
    checks = fields.Dict(
        keys=fields.String(),
        values=fields.Nested(HealthCheckSchema),
        required=True,
    )


class RequestMetricsSchema(Schema):
    total = fields.Integer(required=True)
    by_status = fields.Dict(keys=fields.String(), values=fields.Integer(), required=True)
    avg_latency_ms = fields.Float(required=True)


class IngestionMetricsSchema(Schema):
    events_received_total = fields.Integer(required=True)
    events_processed_total = fields.Integer(required=True)
    queue_depth = fields.Integer(required=True)
    avg_processing_time_ms = fields.Float(required=True)


class StorageMetricsSchema(Schema):
    timescaledb_size_bytes = fields.Integer(required=True)
    oldest_datapoint = fields.String(allow_none=True)
    retention_policy = fields.String(required=True)


class CacheMetricsSchema(Schema):
    redis_memory_bytes = fields.Integer(required=True)
    hit_rate = fields.Float(required=True)
    keys_count = fields.Integer(required=True)


class InternalMetricsResponseSchema(Schema):
    """Response for GET /admin/metrics."""

    requests = fields.Nested(RequestMetricsSchema, required=True)
    ingestion = fields.Nested(IngestionMetricsSchema, required=True)
    storage = fields.Nested(StorageMetricsSchema, required=True)
    cache = fields.Nested(CacheMetricsSchema, required=True)
