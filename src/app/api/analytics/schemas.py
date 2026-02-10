from __future__ import annotations

from marshmallow import Schema, fields, validate

from app.common.time_utils import VALID_GRANULARITIES
from app.common.validators import (
    CommaSeparatedList,
    ISO8601Field,
    PaginationQueryMixin,
    TagsFilterField,
)

# ── Query parameter schemas ──────────────────────────────────────────────


class DashboardQuerySchema(Schema):
    """Query parameters for GET /analytics/dashboard/<timerange>."""

    metrics = CommaSeparatedList(
        load_default=None,
        metadata={
            "description": "Comma-separated metric names to filter by",
        },
    )
    tags = TagsFilterField(
        load_default=None,
        metadata={
            "description": "Tag filters in format key:value,key:value",
        },
    )
    granularity = fields.String(
        load_default=None,
        validate=validate.OneOf(sorted(VALID_GRANULARITIES)),
        metadata={"description": "Data granularity: 1m, 5m, 1h, 1d. Auto if omitted"},
    )


class ReportQuerySchema(PaginationQueryMixin, Schema):
    """Query parameters for GET /analytics/reports/<metric_type>."""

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
    group_by = fields.String(
        load_default=None,
        metadata={
            "description": "Tag key to group results by",
        },
    )


class RealtimeQuerySchema(Schema):
    """Query parameters for GET /analytics/realtime."""

    metrics = CommaSeparatedList(
        load_default=None,
        metadata={
            "description": "Comma-separated metric names to filter by",
        },
    )
    tags = TagsFilterField(
        load_default=None,
        metadata={
            "description": "Tag filters in format key:value,key:value",
        },
    )


# ── Response schemas ─────────────────────────────────────────────────────


class DatapointSchema(Schema):
    timestamp = fields.String()
    avg = fields.Float(allow_none=True)
    min = fields.Float(allow_none=True)
    max = fields.Float(allow_none=True)
    p95 = fields.Float(allow_none=True)
    p99 = fields.Float(allow_none=True)
    count = fields.Integer()


class SeriesSchema(Schema):
    name = fields.String()
    tags = fields.Dict(keys=fields.String(), values=fields.String())
    datapoints = fields.List(fields.Nested(DatapointSchema))


class DashboardSummarySchema(Schema):
    total_datapoints = fields.Integer()
    metrics_count = fields.Integer()


class DashboardResponseSchema(Schema):
    timerange = fields.String()
    start = fields.String()
    end = fields.String()
    granularity = fields.String()
    series = fields.List(fields.Nested(SeriesSchema))
    summary = fields.Nested(DashboardSummarySchema)


class ReportStatsSchema(Schema):
    avg = fields.Float(allow_none=True)
    min = fields.Float(allow_none=True)
    max = fields.Float(allow_none=True)
    p95 = fields.Float(allow_none=True)
    p99 = fields.Float(allow_none=True)
    count = fields.Integer()


class ReportGroupSchema(Schema):
    key = fields.String(allow_none=True)
    stats = fields.Nested(ReportStatsSchema)


class PaginationSchema(Schema):
    page = fields.Integer()
    per_page = fields.Integer()
    total = fields.Integer()
    pages = fields.Integer()


class TimeRangeSchema(Schema):
    start = fields.String()
    end = fields.String()


class ReportResponseSchema(Schema):
    metric_type = fields.String()
    time_range = fields.Nested(TimeRangeSchema)
    group_by = fields.String(allow_none=True)
    groups = fields.List(fields.Nested(ReportGroupSchema))
    pagination = fields.Nested(PaginationSchema)


class RealtimeCurrentSchema(Schema):
    avg = fields.Float(allow_none=True)
    min = fields.Float(allow_none=True)
    max = fields.Float(allow_none=True)
    count = fields.Integer()
    rate_per_sec = fields.Float()


class RealtimeMetricSchema(Schema):
    name = fields.String()
    tags = fields.Dict(keys=fields.String(), values=fields.String())
    current = fields.Nested(RealtimeCurrentSchema)
    trend = fields.String()


class RealtimeResponseSchema(Schema):
    window = fields.String()
    updated_at = fields.String()
    metrics = fields.List(fields.Nested(RealtimeMetricSchema))
