from __future__ import annotations

from typing import Any

from flask import send_file
from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint

from app.api.export.schemas import (
    ExportCreateResponseSchema,
    ExportRequestSchema,
    ExportStatusResponseSchema,
)
from app.common.exceptions import GoneError
from app.middleware.rate_limiter import rate_limit
from app.services.export_service import ExportService

blp = Blueprint(
    "export",
    __name__,
    url_prefix="/api/v1/export",
    description="Data export endpoints",
)


@blp.route("/csv")
class ExportCsvResource(MethodView):
    @jwt_required()
    @rate_limit()
    @blp.arguments(ExportRequestSchema)
    @blp.response(202, ExportCreateResponseSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        """Create an asynchronous CSV export."""
        service = ExportService.create()
        return service.create_export(
            metric_name=data["metric_name"],
            start=data["start"],
            end=data["end"],
            fmt="csv",
            tags_filter=data.get("tags_filter"),
            columns=data.get("columns"),
        )


@blp.route("/json")
class ExportJsonResource(MethodView):
    @jwt_required()
    @rate_limit()
    @blp.arguments(ExportRequestSchema)
    @blp.response(202, ExportCreateResponseSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        """Create an asynchronous JSON Lines export."""
        service = ExportService.create()
        return service.create_export(
            metric_name=data["metric_name"],
            start=data["start"],
            end=data["end"],
            fmt="json",
            tags_filter=data.get("tags_filter"),
            columns=data.get("columns"),
        )


@blp.route("/<export_id>/status")
class ExportStatusResource(MethodView):
    @jwt_required()
    @rate_limit()
    @blp.response(200, ExportStatusResponseSchema)
    def get(self, export_id: str) -> dict[str, Any]:
        """Check the status of an export job."""
        service = ExportService.create()
        return service.get_export_status(export_id)


@blp.route("/<export_id>/download")
class ExportDownloadResource(MethodView):
    @jwt_required()
    @rate_limit()
    def get(self, export_id: str) -> Any:
        """Download the completed export file."""
        service = ExportService.create()
        file_path = service.get_export_file_path(export_id)

        mimetype = "text/csv" if file_path.endswith(".csv") else "application/x-ndjson"
        try:
            return send_file(
                file_path,
                mimetype=mimetype,
                as_attachment=True,
            )
        except FileNotFoundError:
            raise GoneError(
                f"Export file for '{export_id}' has expired or been deleted"
            ) from None
