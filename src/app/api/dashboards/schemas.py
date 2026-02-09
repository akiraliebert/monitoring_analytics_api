from __future__ import annotations

from marshmallow import Schema, fields, validate

from app.api.analytics.schemas import PaginationSchema

VALID_WIDGET_TYPES = ("timeseries", "counter", "gauge", "table")
VALID_AGGREGATIONS = ("avg", "min", "max", "sum", "count", "p95", "p99")


# ── Request schemas ──────────────────────────────────────────────────────


class PositionSchema(Schema):
    """Widget position on a dashboard grid."""

    x = fields.Integer(required=True, validate=validate.Range(min=0))
    y = fields.Integer(required=True, validate=validate.Range(min=0))
    w = fields.Integer(required=True, validate=validate.Range(min=1, max=12))
    h = fields.Integer(required=True, validate=validate.Range(min=1, max=8))


class WidgetCreateSchema(Schema):
    """A single widget definition inside a dashboard create/update payload."""

    title = fields.String(required=True, validate=validate.Length(min=1, max=128))
    type = fields.String(required=True, validate=validate.OneOf(VALID_WIDGET_TYPES))
    metric_name = fields.String(required=True, validate=validate.Length(min=1, max=128))
    aggregation = fields.String(required=True, validate=validate.OneOf(VALID_AGGREGATIONS))
    tags_filter = fields.Dict(
        keys=fields.String(), values=fields.String(), load_default=None,
    )
    position = fields.Nested(PositionSchema, required=True)


class DashboardCreateSchema(Schema):
    """Request body for POST /dashboards."""

    name = fields.String(required=True, validate=validate.Length(min=1, max=256))
    description = fields.String(
        load_default=None, validate=validate.Length(max=1024),
    )
    widgets = fields.List(
        fields.Nested(WidgetCreateSchema),
        required=True,
        validate=validate.Length(min=1, max=20),
    )


class DashboardUpdateSchema(Schema):
    """Request body for PUT /dashboards/<dashboard_id>."""

    name = fields.String(required=True, validate=validate.Length(min=1, max=256))
    description = fields.String(
        load_default=None, validate=validate.Length(max=1024),
    )
    widgets = fields.List(
        fields.Nested(WidgetCreateSchema),
        required=True,
        validate=validate.Length(min=1, max=20),
    )


class DashboardsQuerySchema(Schema):
    """Query parameters for GET /dashboards."""

    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(load_default=50, validate=validate.Range(min=1, max=200))


# ── Response schemas ─────────────────────────────────────────────────────


class PositionResponseSchema(Schema):
    x = fields.Integer()
    y = fields.Integer()
    w = fields.Integer()
    h = fields.Integer()


class WidgetResponseSchema(Schema):
    id = fields.String()
    title = fields.String()
    type = fields.String()
    metric_name = fields.String()
    aggregation = fields.String()
    tags_filter = fields.Dict(keys=fields.String(), values=fields.String())
    position = fields.Nested(PositionResponseSchema)


class DashboardDetailSchema(Schema):
    """Full dashboard detail (create/update/get response)."""

    id = fields.String()
    name = fields.String()
    description = fields.String(allow_none=True)
    widgets = fields.List(fields.Nested(WidgetResponseSchema))
    created_at = fields.String()
    updated_at = fields.String()


class DashboardListItemSchema(Schema):
    """Compact dashboard for list responses (no widgets, with count)."""

    id = fields.String()
    name = fields.String()
    description = fields.String(allow_none=True)
    widgets_count = fields.Integer()
    created_at = fields.String()
    updated_at = fields.String()


class DashboardsListResponseSchema(Schema):
    items = fields.List(fields.Nested(DashboardListItemSchema))
    pagination = fields.Nested(PaginationSchema)
