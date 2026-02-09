from __future__ import annotations

from marshmallow import Schema, fields, validate


class EventSchema(Schema):
    """Single metric event within a batch."""

    name = fields.String(required=True)
    value = fields.Float(required=True)
    timestamp = fields.String(load_default=None)
    tags = fields.Dict(
        keys=fields.String(),
        values=fields.String(),
        load_default=None,
    )


class EventsBatchSchema(Schema):
    """Request body for POST /metrics/events."""

    events = fields.List(
        fields.Nested(EventSchema),
        required=True,
        validate=validate.Length(min=1, max=1000),
    )


class CustomMetricSchema(Schema):
    """Single custom metric within a batch."""

    name = fields.String(required=True)
    type = fields.String(required=True)
    value = fields.Float(required=True)
    tags = fields.Dict(
        keys=fields.String(),
        values=fields.String(),
        load_default=None,
    )


class CustomMetricsBatchSchema(Schema):
    """Request body for POST /metrics/custom."""

    metrics = fields.List(
        fields.Nested(CustomMetricSchema),
        required=True,
        validate=validate.Length(min=1, max=500),
    )


class IngestionErrorSchema(Schema):
    """Single error detail for a rejected item in a batch."""

    index = fields.Integer(required=True)
    field = fields.String(required=True)
    message = fields.String(required=True)


class IngestionResponseSchema(Schema):
    """Response body for ingestion endpoints (202 Accepted)."""

    accepted = fields.Integer(required=True)
    rejected = fields.Integer(required=True)
    errors = fields.List(fields.Nested(IngestionErrorSchema), required=True)
