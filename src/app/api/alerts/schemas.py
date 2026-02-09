from __future__ import annotations

from marshmallow import Schema, fields, validate

from app.api.analytics.schemas import PaginationSchema

VALID_AGGREGATIONS = ("avg", "min", "max", "p95", "p99", "count", "sum")
VALID_OPERATORS = ("gt", "gte", "lt", "lte", "eq")
VALID_WINDOWS = ("1m", "5m", "15m", "1h")
VALID_SEVERITIES = ("info", "warning", "critical")


# ── Request schemas ──────────────────────────────────────────────────────


class ConditionSchema(Schema):
    """Alert rule condition: aggregation + operator + threshold over a window."""

    aggregation = fields.String(
        required=True, validate=validate.OneOf(VALID_AGGREGATIONS),
    )
    operator = fields.String(
        required=True, validate=validate.OneOf(VALID_OPERATORS),
    )
    threshold = fields.Float(required=True)
    window = fields.String(
        required=True, validate=validate.OneOf(VALID_WINDOWS),
    )


class AlertRuleCreateSchema(Schema):
    """Request body for POST /alerts/rules."""

    name = fields.String(required=True, validate=validate.Length(min=1, max=256))
    metric_name = fields.String(required=True, validate=validate.Length(min=1, max=128))
    condition = fields.Nested(ConditionSchema, required=True)
    tags_filter = fields.Dict(
        keys=fields.String(), values=fields.String(), load_default=None,
    )
    severity = fields.String(required=True, validate=validate.OneOf(VALID_SEVERITIES))
    cooldown_minutes = fields.Integer(
        load_default=10, validate=validate.Range(min=1, max=1440),
    )


class AlertRuleUpdateSchema(Schema):
    """Request body for PUT /alerts/rules/<rule_id>."""

    name = fields.String(required=True, validate=validate.Length(min=1, max=256))
    metric_name = fields.String(required=True, validate=validate.Length(min=1, max=128))
    condition = fields.Nested(ConditionSchema, required=True)
    tags_filter = fields.Dict(
        keys=fields.String(), values=fields.String(), load_default=None,
    )
    severity = fields.String(required=True, validate=validate.OneOf(VALID_SEVERITIES))
    cooldown_minutes = fields.Integer(
        load_default=10, validate=validate.Range(min=1, max=1440),
    )


class AlertRulesQuerySchema(Schema):
    """Query parameters for GET /alerts/rules."""

    severity = fields.String(
        load_default=None, validate=validate.OneOf(VALID_SEVERITIES),
    )
    enabled = fields.Boolean(load_default=None)
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(load_default=50, validate=validate.Range(min=1, max=200))


class AlertHistoryQuerySchema(Schema):
    """Query parameters for GET /alerts/history."""

    rule_id = fields.String(load_default=None)
    severity = fields.String(
        load_default=None, validate=validate.OneOf(VALID_SEVERITIES),
    )
    start = fields.String(load_default=None, metadata={
        "description": "Start of time range (ISO 8601). Default: 24h ago",
    })
    end = fields.String(load_default=None, metadata={
        "description": "End of time range (ISO 8601). Default: now",
    })
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(load_default=50, validate=validate.Range(min=1, max=200))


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
