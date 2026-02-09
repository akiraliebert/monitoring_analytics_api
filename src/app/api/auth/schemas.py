from __future__ import annotations

from marshmallow import Schema, fields


class TokenRequestSchema(Schema):
    api_key = fields.String(
        required=True,
        metadata={"description": "Raw API key string"},
    )


class TokenResponseSchema(Schema):
    access_token = fields.String(required=True)
    token_type = fields.String(required=True)
    expires_in = fields.Integer(required=True)
