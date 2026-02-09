from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.common.exceptions import ValidationError
from app.common.time_utils import (
    VALID_GRANULARITIES,
    VALID_TIMERANGES,
    auto_granularity,
    granularity_to_timedelta,
    parse_iso8601,
    parse_timerange,
    validate_time_range,
)


class TestParseTimerange:
    @pytest.mark.parametrize(
        ("value", "expected"),
        [
            ("1h", timedelta(hours=1)),
            ("6h", timedelta(hours=6)),
            ("24h", timedelta(hours=24)),
            ("7d", timedelta(days=7)),
            ("30d", timedelta(days=30)),
            ("90d", timedelta(days=90)),
        ],
    )
    def test_valid_timeranges(self, value: str, expected: timedelta) -> None:
        assert parse_timerange(value) == expected

    @pytest.mark.parametrize("value", ["1m", "2h", "48h", "1y", "", "invalid"])
    def test_invalid_timerange_raises(self, value: str) -> None:
        with pytest.raises(ValidationError) as exc_info:
            parse_timerange(value)
        assert exc_info.value.details[0]["field"] == "timerange"

    def test_all_valid_timeranges_covered(self) -> None:
        for tr in VALID_TIMERANGES:
            result = parse_timerange(tr)
            assert isinstance(result, timedelta)


class TestAutoGranularity:
    @pytest.mark.parametrize(
        ("timerange", "expected"),
        [
            ("1h", "1m"),
            ("6h", "5m"),
            ("24h", "5m"),
            ("7d", "1h"),
            ("30d", "1h"),
            ("90d", "1d"),
        ],
    )
    def test_auto_granularity_mapping(self, timerange: str, expected: str) -> None:
        assert auto_granularity(timerange) == expected

    def test_invalid_timerange_raises(self) -> None:
        with pytest.raises(ValidationError):
            auto_granularity("2h")

    def test_result_is_valid_granularity(self) -> None:
        for tr in VALID_TIMERANGES:
            result = auto_granularity(tr)
            assert result in VALID_GRANULARITIES


class TestGranularityToTimedelta:
    @pytest.mark.parametrize(
        ("granularity", "expected"),
        [
            ("1m", timedelta(minutes=1)),
            ("5m", timedelta(minutes=5)),
            ("1h", timedelta(hours=1)),
            ("1d", timedelta(days=1)),
        ],
    )
    def test_valid_granularities(self, granularity: str, expected: timedelta) -> None:
        assert granularity_to_timedelta(granularity) == expected

    @pytest.mark.parametrize("value", ["10m", "2h", "1w", "", "invalid"])
    def test_invalid_granularity_raises(self, value: str) -> None:
        with pytest.raises(ValidationError) as exc_info:
            granularity_to_timedelta(value)
        assert exc_info.value.details[0]["field"] == "granularity"


class TestParseIso8601:
    def test_utc_z_suffix(self) -> None:
        dt = parse_iso8601("2025-01-15T10:30:00Z")
        assert dt == datetime(2025, 1, 15, 10, 30, 0, tzinfo=UTC)

    def test_utc_offset(self) -> None:
        dt = parse_iso8601("2025-01-15T10:30:00+00:00")
        assert dt == datetime(2025, 1, 15, 10, 30, 0, tzinfo=UTC)

    def test_with_microseconds(self) -> None:
        dt = parse_iso8601("2025-01-15T10:30:00.123456Z")
        assert dt.microsecond == 123456

    def test_result_is_timezone_aware(self) -> None:
        dt = parse_iso8601("2025-01-15T10:30:00Z")
        assert dt.tzinfo is not None

    def test_invalid_string_raises(self) -> None:
        with pytest.raises(ValidationError) as exc_info:
            parse_iso8601("not-a-date")
        assert exc_info.value.details[0]["field"] == "timestamp"

    def test_empty_string_raises(self) -> None:
        with pytest.raises(ValidationError):
            parse_iso8601("")

    def test_date_only_gets_utc(self) -> None:
        dt = parse_iso8601("2025-01-15")
        assert dt.tzinfo is not None
        assert dt == datetime(2025, 1, 15, tzinfo=UTC)


class TestValidateTimeRange:
    def test_valid_range(self) -> None:
        start = datetime(2025, 1, 1, tzinfo=UTC)
        end = datetime(2025, 1, 2, tzinfo=UTC)
        validate_time_range(start, end)

    def test_start_equals_end_raises(self) -> None:
        dt = datetime(2025, 1, 1, tzinfo=UTC)
        with pytest.raises(ValidationError) as exc_info:
            validate_time_range(dt, dt)
        assert "start must be before end" in exc_info.value.message

    def test_start_after_end_raises(self) -> None:
        start = datetime(2025, 1, 2, tzinfo=UTC)
        end = datetime(2025, 1, 1, tzinfo=UTC)
        with pytest.raises(ValidationError):
            validate_time_range(start, end)

    def test_exceeds_max_duration_raises(self) -> None:
        start = datetime(2025, 1, 1, tzinfo=UTC)
        end = datetime(2025, 7, 1, tzinfo=UTC)
        with pytest.raises(ValidationError) as exc_info:
            validate_time_range(start, end, max_duration=timedelta(days=90))
        assert "90 days" in exc_info.value.message

    def test_within_max_duration(self) -> None:
        start = datetime(2025, 1, 1, tzinfo=UTC)
        end = datetime(2025, 1, 15, tzinfo=UTC)
        validate_time_range(start, end, max_duration=timedelta(days=90))

    def test_exact_max_duration(self) -> None:
        start = datetime(2025, 1, 1, tzinfo=UTC)
        end = datetime(2025, 4, 1, tzinfo=UTC)
        validate_time_range(start, end, max_duration=timedelta(days=90))

    def test_no_max_duration(self) -> None:
        start = datetime(2025, 1, 1, tzinfo=UTC)
        end = datetime(2030, 1, 1, tzinfo=UTC)
        validate_time_range(start, end)
