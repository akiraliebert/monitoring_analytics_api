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
from app.extensions import redis_client
from app.middleware.rate_limiter import rate_limit
from app.repositories.cache_repo import CacheRepository
from app.services.export_service import ExportService

blp = Blueprint(
    "export",
    __name__,
    url_prefix="/api/v1/export",
    description="Data export endpoints",
)


def _build_service() -> ExportService:
    from flask import current_app

    cache = CacheRepository(redis_client.client)
    return ExportService(
        cache=cache,
        export_dir=current_app.config["EXPORT_DIR"],
        export_ttl_hours=current_app.config["EXPORT_TTL_HOURS"],
    )


@blp.route("/csv")
class ExportCsvResource(MethodView):
    @jwt_required()
    @rate_limit()
    @blp.arguments(ExportRequestSchema)
    @blp.response(202, ExportCreateResponseSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        """Create an asynchronous CSV export."""
        service = _build_service()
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
        service = _build_service()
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
        service = _build_service()
        return service.get_export_status(export_id)


@blp.route("/<export_id>/download")
class ExportDownloadResource(MethodView):
    @jwt_required()
    @rate_limit()
    def get(self, export_id: str) -> Any:
        """Download the completed export file."""
        service = _build_service()
        file_path = service.get_export_file_path(export_id)

        mimetype = "text/csv" if file_path.endswith(".csv") else "application/x-ndjson"
        return send_file(
            file_path,
            mimetype=mimetype,
            as_attachment=True,
        )
