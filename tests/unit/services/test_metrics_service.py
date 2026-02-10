from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

from app.services.metrics_service import MetricsService


class TestProcessEvents:
    def setup_method(self) -> None:
        self.repo = MagicMock()
        self.service = MetricsService(self.repo)

    # -- Happy paths ----------------------------------------------------------

    def test_single_valid_event(self) -> None:
        events = [{"name": "http_requests", "value": 1.0}]
        result = self.service.process_events(events)

        assert result["accepted"] == 1
        assert result["rejected"] == 0
        assert result["errors"] == []
        self.repo.bulk_insert_events.assert_called_once()

    def test_valid_event_with_timestamp(self) -> None:
        ts = datetime.now(UTC).isoformat()
        events = [{"name": "http_requests", "value": 1.0, "timestamp": ts}]
        result = self.service.process_events(events)

        assert result["accepted"] == 1
        assert result["rejected"] == 0

    def test_valid_event_with_z_timestamp(self) -> None:
        ts = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        events = [{"name": "http_requests", "value": 1.0, "timestamp": ts}]
        result = self.service.process_events(events)

        assert result["accepted"] == 1

    def test_valid_event_with_tags(self) -> None:
        events = [
            {
                "name": "http_requests",
                "value": 1.0,
                "tags": {"service": "payment-api", "endpoint": "/checkout"},
            }
        ]
        result = self.service.process_events(events)

        assert result["accepted"] == 1
        row = self.repo.bulk_insert_events.call_args[0][0][0]
        assert row["tags"] == {"service": "payment-api", "endpoint": "/checkout"}

    def test_valid_event_without_tags_omits_key(self) -> None:
        events = [{"name": "http_requests", "value": 1.0}]
        self.service.process_events(events)

        row = self.repo.bulk_insert_events.call_args[0][0][0]
        assert "tags" not in row

    def test_valid_name_with_dots_and_underscores(self) -> None:
        events = [{"name": "http.request_duration_ms", "value": 100.0}]
        result = self.service.process_events(events)

        assert result["accepted"] == 1

    def test_multiple_valid_events(self) -> None:
        events = [
            {"name": "metric_a", "value": 1.0},
            {"name": "metric_b", "value": 2.0},
            {"name": "metric_c", "value": 3.0},
        ]
        result = self.service.process_events(events)

        assert result["accepted"] == 3
        assert result["rejected"] == 0

    def test_default_timestamp_is_now(self) -> None:
        events = [{"name": "test_metric", "value": 1.0}]
        self.service.process_events(events)

        row = self.repo.bulk_insert_events.call_args[0][0][0]
        assert isinstance(row["time"], datetime)
        assert row["time"].tzinfo is not None
        assert (datetime.now(UTC) - row["time"]).total_seconds() < 2

    # -- Name validation ------------------------------------------------------

    def test_invalid_name_uppercase(self) -> None:
        events = [{"name": "INVALID", "value": 1.0}]
        result = self.service.process_events(events)

        assert result["rejected"] == 1
        assert result["errors"][0]["field"] == "name"
        self.repo.bulk_insert_events.assert_not_called()

    def test_invalid_name_starts_with_digit(self) -> None:
        events = [{"name": "1invalid", "value": 1.0}]
        result = self.service.process_events(events)

        assert result["rejected"] == 1

    def test_invalid_name_special_chars(self) -> None:
        events = [{"name": "metric-name!", "value": 1.0}]
        result = self.service.process_events(events)

        assert result["rejected"] == 1

    def test_invalid_name_too_long(self) -> None:
        events = [{"name": "a" * 129, "value": 1.0}]
        result = self.service.process_events(events)

        assert result["rejected"] == 1

    def test_invalid_name_empty(self) -> None:
        events = [{"name": "", "value": 1.0}]
        result = self.service.process_events(events)

        assert result["rejected"] == 1

    def test_name_max_length_accepted(self) -> None:
        events = [{"name": "a" * 128, "value": 1.0}]
        result = self.service.process_events(events)

        assert result["accepted"] == 1

    # -- Timestamp validation -------------------------------------------------

    def test_timestamp_too_old(self) -> None:
        old_ts = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
        events = [{"name": "test_metric", "value": 1.0, "timestamp": old_ts}]
        result = self.service.process_events(events)

        assert result["rejected"] == 1
        assert result["errors"][0]["field"] == "timestamp"

    def test_timestamp_exactly_24h_old_rejected(self) -> None:
        boundary_ts = (datetime.now(UTC) - timedelta(hours=24, seconds=1)).isoformat()
        events = [{"name": "test_metric", "value": 1.0, "timestamp": boundary_ts}]
        result = self.service.process_events(events)

        assert result["rejected"] == 1

    def test_timestamp_invalid_format(self) -> None:
        events = [{"name": "test_metric", "value": 1.0, "timestamp": "not-a-date"}]
        result = self.service.process_events(events)

        assert result["rejected"] == 1
        assert result["errors"][0]["field"] == "timestamp"

    def test_timestamp_23h_old_accepted(self) -> None:
        ts = (datetime.now(UTC) - timedelta(hours=23)).isoformat()
        events = [{"name": "test_metric", "value": 1.0, "timestamp": ts}]
        result = self.service.process_events(events)

        assert result["accepted"] == 1

    # -- Tags validation ------------------------------------------------------

    def test_tags_too_many(self) -> None:
        tags = {f"key{i}": f"value{i}" for i in range(21)}
        events = [{"name": "test_metric", "value": 1.0, "tags": tags}]
        result = self.service.process_events(events)

        assert result["rejected"] == 1
        assert result["errors"][0]["field"] == "tags"

    def test_tags_exactly_20_accepted(self) -> None:
        tags = {f"key{i}": f"value{i}" for i in range(20)}
        events = [{"name": "test_metric", "value": 1.0, "tags": tags}]
        result = self.service.process_events(events)

        assert result["accepted"] == 1

    def test_tag_key_too_long(self) -> None:
        tags = {"k" * 65: "value"}
        events = [{"name": "test_metric", "value": 1.0, "tags": tags}]
        result = self.service.process_events(events)

        assert result["rejected"] == 1

    def test_tag_key_empty(self) -> None:
        tags = {"": "value"}
        events = [{"name": "test_metric", "value": 1.0, "tags": tags}]
        result = self.service.process_events(events)

        assert result["rejected"] == 1

    def test_tag_value_too_long(self) -> None:
        tags = {"key": "v" * 257}
        events = [{"name": "test_metric", "value": 1.0, "tags": tags}]
        result = self.service.process_events(events)

        assert result["rejected"] == 1

    def test_tag_value_empty(self) -> None:
        tags = {"key": ""}
        events = [{"name": "test_metric", "value": 1.0, "tags": tags}]
        result = self.service.process_events(events)

        assert result["rejected"] == 1

    def test_tag_value_non_string(self) -> None:
        tags = {"key": 123}  # type: ignore[dict-item]
        events = [{"name": "test_metric", "value": 1.0, "tags": tags}]
        result = self.service.process_events(events)

        assert result["rejected"] == 1

    # -- Partial acceptance ---------------------------------------------------

    def test_partial_acceptance(self) -> None:
        events = [
            {"name": "valid_metric", "value": 1.0},
            {"name": "INVALID!", "value": 1.0},
            {"name": "another.valid", "value": 2.0},
        ]
        result = self.service.process_events(events)

        assert result["accepted"] == 2
        assert result["rejected"] == 1
        assert result["errors"][0]["index"] == 1
        self.repo.bulk_insert_events.assert_called_once()
        rows = self.repo.bulk_insert_events.call_args[0][0]
        assert len(rows) == 2

    def test_all_rejected_no_db_call(self) -> None:
        events = [
            {"name": "INVALID", "value": 1.0},
            {"name": "ALSO_INVALID", "value": 1.0},
        ]
        result = self.service.process_events(events)

        assert result["accepted"] == 0
        assert result["rejected"] == 2
        self.repo.bulk_insert_events.assert_not_called()

    def test_multiple_errors_per_item(self) -> None:
        old_ts = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
        events = [{"name": "INVALID", "value": 1.0, "timestamp": old_ts}]
        result = self.service.process_events(events)

        assert result["rejected"] == 1
        assert len(result["errors"]) >= 2


class TestProcessCustomMetrics:
    def setup_method(self) -> None:
        self.repo = MagicMock()
        self.service = MetricsService(self.repo)

    # -- Happy paths ----------------------------------------------------------

    def test_valid_counter(self) -> None:
        metrics = [{"name": "orders_total", "type": "counter", "value": 1.0}]
        result = self.service.process_custom_metrics(metrics)

        assert result["accepted"] == 1
        assert result["rejected"] == 0
        self.repo.bulk_insert_custom_metrics.assert_called_once()

    def test_valid_gauge(self) -> None:
        metrics = [{"name": "cpu_usage", "type": "gauge", "value": -5.0}]
        result = self.service.process_custom_metrics(metrics)

        assert result["accepted"] == 1

    def test_valid_histogram(self) -> None:
        metrics = [{"name": "request_size", "type": "histogram", "value": 1024.0}]
        result = self.service.process_custom_metrics(metrics)

        assert result["accepted"] == 1

    def test_counter_zero_value_accepted(self) -> None:
        metrics = [{"name": "orders_total", "type": "counter", "value": 0.0}]
        result = self.service.process_custom_metrics(metrics)

        assert result["accepted"] == 1

    def test_gauge_negative_value_accepted(self) -> None:
        metrics = [{"name": "temperature", "type": "gauge", "value": -20.0}]
        result = self.service.process_custom_metrics(metrics)

        assert result["accepted"] == 1

    def test_custom_metric_row_uses_current_time(self) -> None:
        metrics = [{"name": "orders_total", "type": "counter", "value": 1.0}]
        self.service.process_custom_metrics(metrics)

        row = self.repo.bulk_insert_custom_metrics.call_args[0][0][0]
        assert isinstance(row["time"], datetime)
        assert (datetime.now(UTC) - row["time"]).total_seconds() < 2

    def test_custom_metric_row_includes_type(self) -> None:
        metrics = [{"name": "orders_total", "type": "counter", "value": 5.0}]
        self.service.process_custom_metrics(metrics)

        row = self.repo.bulk_insert_custom_metrics.call_args[0][0][0]
        assert row["type"] == "counter"
        assert row["value"] == 5.0

    # -- Validation failures --------------------------------------------------

    def test_invalid_type(self) -> None:
        metrics = [{"name": "test_metric", "type": "unknown", "value": 1.0}]
        result = self.service.process_custom_metrics(metrics)

        assert result["rejected"] == 1
        assert result["errors"][0]["field"] == "type"

    def test_counter_negative_value_rejected(self) -> None:
        metrics = [{"name": "orders_total", "type": "counter", "value": -1.0}]
        result = self.service.process_custom_metrics(metrics)

        assert result["rejected"] == 1
        assert result["errors"][0]["field"] == "value"

    def test_invalid_name(self) -> None:
        metrics = [{"name": "INVALID", "type": "gauge", "value": 1.0}]
        result = self.service.process_custom_metrics(metrics)

        assert result["rejected"] == 1

    def test_tags_validation_applied(self) -> None:
        tags = {f"key{i}": f"value{i}" for i in range(21)}
        metrics = [{"name": "test_metric", "type": "gauge", "value": 1.0, "tags": tags}]
        result = self.service.process_custom_metrics(metrics)

        assert result["rejected"] == 1

    def test_partial_acceptance(self) -> None:
        metrics = [
            {"name": "valid_counter", "type": "counter", "value": 1.0},
            {"name": "valid_gauge", "type": "gauge", "value": 10.0},
            {"name": "INVALID", "type": "counter", "value": 1.0},
        ]
        result = self.service.process_custom_metrics(metrics)

        assert result["accepted"] == 2
        assert result["rejected"] == 1

    def test_all_rejected_no_db_call(self) -> None:
        metrics = [
            {"name": "INVALID", "type": "counter", "value": 1.0},
        ]
        result = self.service.process_custom_metrics(metrics)

        assert result["accepted"] == 0
        assert result["rejected"] == 1
        self.repo.bulk_insert_custom_metrics.assert_not_called()
