from __future__ import annotations

from marshmallow import Schema, fields, validate


class ExportRequestSchema(Schema):
    """Request body for POST /export/csv and POST /export/json."""

    metric_name = fields.String(required=True, validate=validate.Length(min=1, max=128))
    start = fields.String(required=True, metadata={
        "description": "Start of time range (ISO 8601)",
    })
    end = fields.String(required=True, metadata={
        "description": "End of time range (ISO 8601)",
    })
    tags_filter = fields.Dict(
        keys=fields.String(),
        values=fields.String(),
        load_default=None,
    )
    columns = fields.List(
        fields.String(),
        load_default=None,
        metadata={"description": "Columns to export. Default: all"},
    )


class ExportCreateResponseSchema(Schema):
    """Response for POST /export/csv and POST /export/json (202 Accepted)."""

    export_id = fields.String(required=True)
    status = fields.String(required=True)
    status_url = fields.String(required=True)


class ExportStatusResponseSchema(Schema):
    """Response for GET /export/{export_id}/status."""

    export_id = fields.String(required=True)
    status = fields.String(required=True)
    format = fields.String()
    metric_name = fields.String()
    rows_exported = fields.Integer()
    file_size_bytes = fields.Integer()
    download_url = fields.String()
    expires_at = fields.String()
    created_at = fields.String()
    completed_at = fields.String()
    error = fields.String()
