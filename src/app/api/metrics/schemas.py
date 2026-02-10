from __future__ import annotations

from marshmallow import Schema, fields, validate, validates_schema
from marshmallow import ValidationError as MarshmallowValidationError

from app.common.validators import METRIC_NAME_VALIDATORS, ISO8601Field, validate_tags


class EventSchema(Schema):
    """Single metric event within a batch."""

    name = fields.String(required=True, validate=list(METRIC_NAME_VALIDATORS))
    value = fields.Float(required=True)
    timestamp = ISO8601Field(load_default=None)
    tags = fields.Dict(
        keys=fields.String(),
        values=fields.String(),
        load_default=None,
        validate=validate_tags,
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

    name = fields.String(required=True, validate=list(METRIC_NAME_VALIDATORS))
    type = fields.String(
        required=True,
        validate=validate.OneOf(["counter", "gauge", "histogram"]),
    )
    value = fields.Float(required=True)
    tags = fields.Dict(
        keys=fields.String(),
        values=fields.String(),
        load_default=None,
        validate=validate_tags,
    )

    @validates_schema
    def _validate_counter_value(self, data: dict, **kwargs: object) -> None:  # type: ignore[type-arg]
        if data.get("type") == "counter" and data.get("value") is not None and data["value"] < 0:
            raise MarshmallowValidationError(
                {"value": ["Counter value must be >= 0"]},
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
