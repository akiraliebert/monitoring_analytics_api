from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

import marshmallow
from marshmallow import Schema, fields, pre_load, validate

from app.common.time_utils import parse_iso8601

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime

MAX_TAGS = 20
MAX_TAG_KEY_LEN = 64
MAX_TAG_VALUE_LEN = 256


def validate_tags(tags: dict[str, Any]) -> None:
    """Validate a tags dictionary according to API spec constraints.

    Raises:
        marshmallow.ValidationError: If any constraint is violated.
    """
    if len(tags) > MAX_TAGS:
        raise marshmallow.ValidationError(f"Too many tags: max {MAX_TAGS}, got {len(tags)}")

    for key, value in tags.items():
        if not isinstance(key, str) or not (1 <= len(key) <= MAX_TAG_KEY_LEN):
            raise marshmallow.ValidationError(
                f"Tag key must be a string of 1-{MAX_TAG_KEY_LEN} characters, got: {key!r}"
            )
        if not isinstance(value, str) or not (1 <= len(value) <= MAX_TAG_VALUE_LEN):
            raise marshmallow.ValidationError(
                f"Tag value must be a string of 1-{MAX_TAG_VALUE_LEN} characters "
                f"for key {key!r}"
            )


class ISO8601Field(fields.String):
    """Marshmallow field that deserializes an ISO 8601 timestamp string.

    On deserialization returns a timezone-aware UTC ``datetime`` object.
    Delegates parsing to :func:`app.common.time_utils.parse_iso8601`.
    """

    default_error_messages = {  # noqa: RUF012
        "invalid_iso8601": "Not a valid ISO 8601 timestamp.",
    }

    def _deserialize(
        self,
        value: Any,
        attr: str | None,
        data: Mapping[str, Any] | None,
        **kwargs: Any,
    ) -> datetime:
        raw = super()._deserialize(value, attr, data, **kwargs)
        try:
            return parse_iso8601(raw)
        except Exception:
            raise marshmallow.ValidationError(
                self.error_messages["invalid_iso8601"]
            ) from None


class PaginationQueryMixin(Schema):
    """Mixin adding ``page`` and ``per_page`` query parameters with defaults."""

    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(load_default=50, validate=validate.Range(min=1, max=200))


class StripStringsMixin(Schema):
    """Mixin that strips leading/trailing whitespace from specified string fields.

    Subclasses should define a class attribute ``_STRIP_FIELDS`` listing the
    field names to trim::

        class MySchema(StripStringsMixin, Schema):
            _STRIP_FIELDS = ("name", "description")
            name = fields.String(required=True)
            description = fields.String()
    """

    _STRIP_FIELDS: ClassVar[tuple[str, ...]] = ()

    @pre_load
    def _strip_strings(self, data: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
        for field_name in self._STRIP_FIELDS:
            value = data.get(field_name)
            if isinstance(value, str):
                data[field_name] = value.strip()
        return data
