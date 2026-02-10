from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flask.testing import FlaskClient


class TestPostMetricEvents:
    """Tests for POST /api/v1/metrics/events."""

    url = "/api/v1/metrics/events"

    # -- Happy paths ----------------------------------------------------------

    def test_valid_single_event(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "events": [{"name": "http_requests", "value": 1.0}],
            },
        )

        assert resp.status_code == 202
        data = resp.get_json()
        assert data["accepted"] == 1
        assert data["rejected"] == 0
        assert data["errors"] == []

    def test_valid_batch(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "events": [
                    {"name": "http_requests", "value": 1.0},
                    {
                        "name": "response.time_ms",
                        "value": 150.0,
                        "timestamp": datetime.now(UTC).isoformat(),
                        "tags": {"service": "api", "endpoint": "/health"},
                    },
                ],
            },
        )

        assert resp.status_code == 202
        data = resp.get_json()
        assert data["accepted"] == 2
        assert data["rejected"] == 0

    def test_invalid_name_rejected_at_schema(self, client: FlaskClient) -> None:
        """An invalid metric name in any event causes a 422 at schema level."""
        resp = client.post(
            self.url,
            json={
                "events": [
                    {"name": "valid_metric", "value": 1.0},
                    {"name": "INVALID_NAME", "value": 1.0},
                ],
            },
        )
        assert resp.status_code == 422

    def test_old_timestamp_rejected_in_service(self, client: FlaskClient) -> None:
        """A valid-format but too-old timestamp passes schema and is rejected per-item."""
        old_ts = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
        resp = client.post(
            self.url,
            json={
                "events": [
                    {"name": "test_metric", "value": 1.0, "timestamp": old_ts},
                ],
            },
        )

        assert resp.status_code == 202
        data = resp.get_json()
        assert data["accepted"] == 0
        assert data["rejected"] == 1

    # -- Marshmallow structural validation (422) ------------------------------

    def test_empty_events_list(self, client: FlaskClient) -> None:
        resp = client.post(self.url, json={"events": []})
        assert resp.status_code == 422

    def test_missing_events_key(self, client: FlaskClient) -> None:
        resp = client.post(self.url, json={})
        assert resp.status_code == 422

    def test_missing_required_value(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "events": [{"name": "test"}],
            },
        )
        assert resp.status_code == 422

    def test_missing_required_name(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "events": [{"value": 1.0}],
            },
        )
        assert resp.status_code == 422

    def test_name_too_long_returns_422(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "events": [{"name": "a" * 129, "value": 1.0}],
            },
        )
        assert resp.status_code == 422

    def test_name_starts_with_digit_returns_422(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "events": [{"name": "1invalid", "value": 1.0}],
            },
        )
        assert resp.status_code == 422

    def test_invalid_timestamp_format_returns_422(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "events": [{"name": "test_metric", "value": 1.0, "timestamp": "not-a-date"}],
            },
        )
        assert resp.status_code == 422

    def test_too_many_tags_returns_422(self, client: FlaskClient) -> None:
        tags = {f"key{i}": f"val{i}" for i in range(21)}
        resp = client.post(
            self.url,
            json={
                "events": [{"name": "test_metric", "value": 1.0, "tags": tags}],
            },
        )
        assert resp.status_code == 422

    def test_not_json(self, client: FlaskClient) -> None:
        resp = client.post(self.url, data="not json", content_type="text/plain")
        assert resp.status_code in {400, 415, 422}


class TestPostCustomMetrics:
    """Tests for POST /api/v1/metrics/custom."""

    url = "/api/v1/metrics/custom"

    # -- Happy paths ----------------------------------------------------------

    def test_valid_counter(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "metrics": [
                    {"name": "orders_total", "type": "counter", "value": 1.0},
                ],
            },
        )

        assert resp.status_code == 202
        data = resp.get_json()
        assert data["accepted"] == 1
        assert data["rejected"] == 0

    def test_valid_gauge(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "metrics": [
                    {"name": "memory_usage_bytes", "type": "gauge", "value": 734003200.0},
                ],
            },
        )

        assert resp.status_code == 202
        data = resp.get_json()
        assert data["accepted"] == 1

    def test_valid_batch_with_tags(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "metrics": [
                    {
                        "name": "orders_total",
                        "type": "counter",
                        "value": 1.0,
                        "tags": {"service": "order-service", "region": "eu-west-1"},
                    },
                    {
                        "name": "cpu_usage",
                        "type": "gauge",
                        "value": 72.5,
                        "tags": {"instance": "pod-1"},
                    },
                ],
            },
        )

        assert resp.status_code == 202
        data = resp.get_json()
        assert data["accepted"] == 2

    # -- Business validation (rejected in 202) --------------------------------

    def test_invalid_type_rejected_at_schema(self, client: FlaskClient) -> None:
        """An invalid metric type is now caught at schema level → 422."""
        resp = client.post(
            self.url,
            json={
                "metrics": [
                    {"name": "test_metric", "type": "unknown", "value": 1.0},
                ],
            },
        )
        assert resp.status_code == 422

    def test_counter_negative_rejected_at_schema(self, client: FlaskClient) -> None:
        """A negative counter value is now caught at schema level → 422."""
        resp = client.post(
            self.url,
            json={
                "metrics": [
                    {"name": "orders_total", "type": "counter", "value": -1.0},
                ],
            },
        )
        assert resp.status_code == 422

    # -- Marshmallow structural validation (422) ------------------------------

    def test_empty_metrics_list(self, client: FlaskClient) -> None:
        resp = client.post(self.url, json={"metrics": []})
        assert resp.status_code == 422

    def test_missing_metrics_key(self, client: FlaskClient) -> None:
        resp = client.post(self.url, json={})
        assert resp.status_code == 422

    def test_counter_zero_value_accepted(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "metrics": [
                    {"name": "orders_total", "type": "counter", "value": 0.0},
                ],
            },
        )

        assert resp.status_code == 202
        assert resp.get_json()["accepted"] == 1

    def test_gauge_negative_accepted(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "metrics": [
                    {"name": "temperature", "type": "gauge", "value": -20.0},
                ],
            },
        )

        assert resp.status_code == 202
        assert resp.get_json()["accepted"] == 1

    def test_invalid_metric_name_returns_422(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "metrics": [{"name": "INVALID", "type": "gauge", "value": 1.0}],
            },
        )
        assert resp.status_code == 422

    def test_too_many_tags_returns_422(self, client: FlaskClient) -> None:
        tags = {f"key{i}": f"val{i}" for i in range(21)}
        resp = client.post(
            self.url,
            json={
                "metrics": [{"name": "test_metric", "type": "gauge", "value": 1.0, "tags": tags}],
            },
        )
        assert resp.status_code == 422

    def test_missing_required_type(self, client: FlaskClient) -> None:
        resp = client.post(
            self.url,
            json={
                "metrics": [{"name": "test", "value": 1.0}],
            },
        )
        assert resp.status_code == 422
