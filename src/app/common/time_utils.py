from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.common.exceptions import ValidationError

VALID_TIMERANGES = {"1h", "6h", "24h", "7d", "30d", "90d"}

_TIMERANGE_MAP: dict[str, timedelta] = {
    "1h": timedelta(hours=1),
    "6h": timedelta(hours=6),
    "24h": timedelta(hours=24),
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
    "90d": timedelta(days=90),
}

VALID_GRANULARITIES = {"1m", "5m", "1h", "1d"}

_GRANULARITY_MAP: dict[str, timedelta] = {
    "1m": timedelta(minutes=1),
    "5m": timedelta(minutes=5),
    "1h": timedelta(hours=1),
    "1d": timedelta(days=1),
}

_AUTO_GRANULARITY: dict[str, str] = {
    "1h": "1m",
    "6h": "5m",
    "24h": "5m",
    "7d": "1h",
    "30d": "1h",
    "90d": "1d",
}


def parse_timerange(value: str) -> timedelta:
    """Parse a timerange string into a timedelta.

    Args:
        value: One of "1h", "6h", "24h", "7d", "30d", "90d".

    Raises:
        ValidationError: If the value is not a valid timerange.
    """
    result = _TIMERANGE_MAP.get(value)
    if result is None:
        allowed = ", ".join(sorted(VALID_TIMERANGES))
        raise ValidationError(
            f"Invalid timerange: '{value}'",
            details=[{"field": "timerange", "message": f"Must be one of: {allowed}"}],
        )
    return result


def auto_granularity(timerange: str) -> str:
    """Choose the best granularity for a given timerange.

    Args:
        timerange: One of the valid timerange strings.

    Raises:
        ValidationError: If the timerange is not valid.
    """
    result = _AUTO_GRANULARITY.get(timerange)
    if result is None:
        allowed = ", ".join(sorted(VALID_TIMERANGES))
        raise ValidationError(
            f"Invalid timerange: '{timerange}'",
            details=[{"field": "timerange", "message": f"Must be one of: {allowed}"}],
        )
    return result


def granularity_to_timedelta(granularity: str) -> timedelta:
    """Convert a granularity string to a timedelta.

    Args:
        granularity: One of "1m", "5m", "1h", "1d".

    Raises:
        ValidationError: If the granularity is not valid.
    """
    result = _GRANULARITY_MAP.get(granularity)
    if result is None:
        allowed = ", ".join(sorted(VALID_GRANULARITIES))
        raise ValidationError(
            f"Invalid granularity: '{granularity}'",
            details=[{"field": "granularity", "message": f"Must be one of: {allowed}"}],
        )
    return result


def parse_iso8601(value: str) -> datetime:
    """Parse an ISO 8601 timestamp string into a timezone-aware UTC datetime.

    Accepts formats like "2025-01-15T10:30:00Z" or "2025-01-15T10:30:00+00:00".

    Raises:
        ValidationError: If the string cannot be parsed.
    """
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (ValueError, AttributeError) as exc:
        raise ValidationError(
            f"Invalid ISO 8601 timestamp: '{value}'",
            details=[{"field": "timestamp", "message": "Must be a valid ISO 8601 datetime"}],
        ) from exc

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)

    return dt


def validate_time_range(
    start: datetime,
    end: datetime,
    max_duration: timedelta | None = None,
) -> None:
    """Validate that start < end and optionally that the range is within a max duration.

    Raises:
        ValidationError: If the range is invalid.
    """
    if start >= end:
        raise ValidationError(
            "Invalid time range: start must be before end",
            details=[
                {"field": "time_range.start", "message": "Must be earlier than time_range.end"}
            ],
        )

    if max_duration is not None and (end - start) > max_duration:
        days = max_duration.days
        raise ValidationError(
            f"Time range exceeds maximum allowed duration of {days} days",
            details=[
                {"field": "time_range", "message": f"Duration must not exceed {days} days"},
            ],
        )
