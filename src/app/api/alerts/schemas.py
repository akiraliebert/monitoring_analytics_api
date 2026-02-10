from __future__ import annotations

from marshmallow import Schema, fields, validate

from app.api.analytics.schemas import PaginationSchema
from app.common.constants import (
    VALID_AGGREGATIONS,
    VALID_OPERATORS,
    VALID_SEVERITIES,
    VALID_WINDOWS,
)
from app.common.validators import (
    METRIC_NAME_VALIDATORS,
    ISO8601Field,
    PaginationQueryMixin,
    StripStringsMixin,
    validate_tags,
)

# ── Request schemas ──────────────────────────────────────────────────────


class ConditionSchema(Schema):
    """Alert rule condition: aggregation + operator + threshold over a window."""

    aggregation = fields.String(
        required=True,
        validate=validate.OneOf(VALID_AGGREGATIONS),
    )
    operator = fields.String(
        required=True,
        validate=validate.OneOf(VALID_OPERATORS),
    )
    threshold = fields.Float(required=True)
    window = fields.String(
        required=True,
        validate=validate.OneOf(VALID_WINDOWS),
    )


class AlertRuleCreateSchema(StripStringsMixin, Schema):
    """Request body for POST /alerts/rules."""

    _STRIP_FIELDS = ("name", "metric_name")

    name = fields.String(required=True, validate=validate.Length(min=1, max=256))
    metric_name = fields.String(
        required=True,
        validate=list(METRIC_NAME_VALIDATORS),
    )
    condition = fields.Nested(ConditionSchema, required=True)
    tags_filter = fields.Dict(
        keys=fields.String(),
        values=fields.String(),
        load_default=None,
        validate=validate_tags,
    )
    severity = fields.String(required=True, validate=validate.OneOf(VALID_SEVERITIES))
    cooldown_minutes = fields.Integer(
        load_default=10,
        validate=validate.Range(min=1, max=1440),
    )


class AlertRuleUpdateSchema(StripStringsMixin, Schema):
    """Request body for PUT /alerts/rules/<rule_id>."""

    _STRIP_FIELDS = ("name", "metric_name")

    name = fields.String(required=True, validate=validate.Length(min=1, max=256))
    metric_name = fields.String(
        required=True,
        validate=list(METRIC_NAME_VALIDATORS),
    )
    condition = fields.Nested(ConditionSchema, required=True)
    tags_filter = fields.Dict(
        keys=fields.String(),
        values=fields.String(),
        load_default=None,
        validate=validate_tags,
    )
    severity = fields.String(required=True, validate=validate.OneOf(VALID_SEVERITIES))
    cooldown_minutes = fields.Integer(
        load_default=10,
        validate=validate.Range(min=1, max=1440),
    )


class AlertRulesQuerySchema(PaginationQueryMixin, Schema):
    """Query parameters for GET /alerts/rules."""

    severity = fields.String(
        load_default=None,
        validate=validate.OneOf(VALID_SEVERITIES),
    )
    enabled = fields.Boolean(load_default=None)


class AlertHistoryQuerySchema(PaginationQueryMixin, Schema):
    """Query parameters for GET /alerts/history."""

    rule_id = fields.String(load_default=None)
    severity = fields.String(
        load_default=None,
        validate=validate.OneOf(VALID_SEVERITIES),
    )
    start = ISO8601Field(
        load_default=None,
        metadata={
            "description": "Start of time range (ISO 8601). Default: 24h ago",
        },
    )
    end = ISO8601Field(
        load_default=None,
        metadata={
            "description": "End of time range (ISO 8601). Default: now",
        },
    )


# ── Response schemas ─────────────────────────────────────────────────────


class ConditionResponseSchema(Schema):
    aggregation = fields.String()
    operator = fields.String()
    threshold = fields.Float()
    window = fields.String()


class AlertRuleResponseSchema(Schema):
    """Full alert rule detail (create/update response)."""

    id = fields.String()
    name = fields.String()
    metric_name = fields.String()
    condition = fields.Nested(ConditionResponseSchema)
    tags_filter = fields.Dict(keys=fields.String(), values=fields.String())
    severity = fields.String()
    cooldown_minutes = fields.Integer()
    enabled = fields.Boolean()
    created_at = fields.String()
    updated_at = fields.String(allow_none=True)


class AlertRuleListItemSchema(Schema):
    """Compact alert rule for list responses."""

    id = fields.String()
    name = fields.String()
    metric_name = fields.String()
    severity = fields.String()
    enabled = fields.Boolean()
    last_triggered_at = fields.String(allow_none=True)
    created_at = fields.String()


class AlertRulesListResponseSchema(Schema):
    items = fields.List(fields.Nested(AlertRuleListItemSchema))
    pagination = fields.Nested(PaginationSchema)


class AlertHistoryItemSchema(Schema):
    id = fields.String()
    rule_id = fields.String()
    rule_name = fields.String(allow_none=True)
    severity = fields.String()
    triggered_at = fields.String()
    resolved_at = fields.String(allow_none=True)
    value = fields.Float()
    threshold = fields.Float()
    condition = fields.String()


class AlertHistoryListResponseSchema(Schema):
    items = fields.List(fields.Nested(AlertHistoryItemSchema))
    pagination = fields.Nested(PaginationSchema)
