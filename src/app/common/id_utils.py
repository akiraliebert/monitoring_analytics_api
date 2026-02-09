from __future__ import annotations

from ulid import ULID


def generate_prefixed_id(prefix: str) -> str:
    """Generate a time-sortable unique ID with a prefix (e.g. ``ar_01ARZ3NDEKTSV4RRFFQ69G5FAV``)."""
    return f"{prefix}{ULID()}"
