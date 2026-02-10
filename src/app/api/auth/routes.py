from __future__ import annotations

from typing import Any

from flask.views import MethodView
from flask_smorest import Blueprint

from app.api.auth.schemas import TokenRequestSchema, TokenResponseSchema
from app.extensions import db
from app.middleware.rate_limiter import rate_limit
from app.services.auth_service import AuthService

blp = Blueprint(
    "auth",
    __name__,
    url_prefix="/api/v1/auth",
    description="Authentication endpoints",
)


@blp.route("/token")
class TokenResource(MethodView):
    @rate_limit(config_key="RATE_LIMIT_ADMIN")
    @blp.arguments(TokenRequestSchema)
    @blp.response(200, TokenResponseSchema)
    def post(self, data: dict[str, Any]) -> dict[str, Any]:
        """Exchange an API key for a JWT access token."""
        service = AuthService(db.session)  # type: ignore[arg-type]
        return service.authenticate(data["api_key"])
