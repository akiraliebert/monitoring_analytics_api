from __future__ import annotations

import hashlib
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from flask import current_app
from flask_jwt_extended import create_access_token

from app.common.exceptions import UnauthorizedError
from app.models.api_key import ApiKey

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


class AuthService:
    """Authenticates API keys and issues JWT access tokens."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def authenticate(self, raw_api_key: str) -> dict[str, Any]:
        """Validate an API key and return a JWT access token.

        Raises UnauthorizedError if the key is invalid or inactive.
        """
        key_hash = hashlib.sha256(raw_api_key.encode()).hexdigest()
        api_key = (
            self._session.query(ApiKey)
            .filter_by(key_hash=key_hash, is_active=True)
            .first()
        )
        if api_key is None:
            raise UnauthorizedError("Invalid API key")

        access_token: str = create_access_token(
            identity=api_key.id,
            additional_claims={"rate_limit_tier": api_key.rate_limit_tier},
        )

        expires_config = current_app.config["JWT_ACCESS_TOKEN_EXPIRES"]
        if isinstance(expires_config, timedelta):
            expires_in = int(expires_config.total_seconds())
        else:
            expires_in = int(expires_config)

        return {
            "access_token": access_token,
            "token_type": "bearer",
            "expires_in": expires_in,
        }

    @staticmethod
    def hash_key(raw_key: str) -> str:
        """Hash a raw API key with SHA-256. Utility for seed scripts."""
        return hashlib.sha256(raw_key.encode()).hexdigest()
