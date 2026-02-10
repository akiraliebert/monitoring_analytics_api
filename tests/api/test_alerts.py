from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from flask.testing import FlaskClient


def _unique_name(prefix: str = "Alert Rule") -> str:
    return f"{prefix} {uuid.uuid4().hex[:8]}"


def _valid_rule_payload(**overrides: Any) -> dict[str, Any]:
    """Build a valid alert rule creation payload with unique name."""
    data: dict[str, Any] = {
        "name": _unique_name(),
        "metric_name": "http_request_duration_ms",
        "condition": {
            "aggregation": "p95",
            "operator": "gt",
            "threshold": 500.0,
            "window": "5m",
        },
        "severity": "critical",
        "cooldown_minutes": 15,
    }
    data.update(overrides)
    return data


class TestPostAlertRule:
    """Tests for POST /api/v1/alerts/rules."""

    url = "/api/v1/alerts/rules"

    def test_create_rule(self, client: FlaskClient) -> None:
        payload = _valid_rule_payload()
        resp = client.post(self.url, json=payload)

        assert resp.status_code == 201
        data = resp.get_json()
        assert data["name"] == payload["name"]
        assert data["metric_name"] == "http_request_duration_ms"
        assert data["condition"]["aggregation"] == "p95"
        assert data["condition"]["operator"] == "gt"
        assert data["condition"]["threshold"] == 500.0
        assert data["condition"]["window"] == "5m"
        assert data["severity"] == "critical"
        assert data["cooldown_minutes"] == 15
        assert data["enabled"] is True
        assert "id" in data
        assert data["id"].startswith("ar_")
        assert "created_at" in data

    def test_create_with_tags_filter(self, client: FlaskClient) -> None:
        payload = _valid_rule_payload(
            tags_filter={"service": "payment-api", "endpoint": "/checkout"},
        )
        resp = client.post(self.url, json=payload)

        assert resp.status_code == 201
        data = resp.get_json()
        assert data["tags_filter"] == {"service": "payment-api", "endpoint": "/checkout"}

    def test_create_default_cooldown(self, client: FlaskClient) -> None:
        payload = _valid_rule_payload()
        payload.pop("cooldown_minutes")
        resp = client.post(self.url, json=payload)

        assert resp.status_code == 201
        assert resp.get_json()["cooldown_minutes"] == 10

    def test_duplicate_name_returns_409(self, client: FlaskClient) -> None:
        name = _unique_name()
        client.post(self.url, json=_valid_rule_payload(name=name))

        resp = client.post(self.url, json=_valid_rule_payload(name=name))
        assert resp.status_code == 409

    def test_missing_name_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_rule_payload()
        del payload["name"]
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_missing_condition_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_rule_payload()
        del payload["condition"]
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_invalid_severity_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_rule_payload(severity="panic")
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_invalid_operator_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_rule_payload()
        payload["condition"]["operator"] = "neq"
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_invalid_aggregation_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_rule_payload()
        payload["condition"]["aggregation"] = "median"
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_invalid_window_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_rule_payload()
        payload["condition"]["window"] = "30m"
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_cooldown_out_of_range_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_rule_payload(cooldown_minutes=0)
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_name_too_long_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_rule_payload(name="x" * 257)
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_invalid_metric_name_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_rule_payload(metric_name="INVALID_NAME")
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_too_many_tags_returns_422(self, client: FlaskClient) -> None:
        tags = {f"key{i}": f"val{i}" for i in range(21)}
        payload = _valid_rule_payload(tags_filter=tags)
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422


class TestGetAlertRules:
    """Tests for GET /api/v1/alerts/rules."""

    url = "/api/v1/alerts/rules"

    def test_list_empty(self, client: FlaskClient) -> None:
        resp = client.get(self.url)
        assert resp.status_code == 200
        data = resp.get_json()
        assert "items" in data
        assert "pagination" in data

    def test_list_returns_created_rule(self, client: FlaskClient) -> None:
        name = _unique_name()
        client.post("/api/v1/alerts/rules", json=_valid_rule_payload(name=name))

        resp = client.get(self.url)
        assert resp.status_code == 200
        data = resp.get_json()
        names = [item["name"] for item in data["items"]]
        assert name in names

    def test_filter_by_severity(self, client: FlaskClient) -> None:
        name_crit = _unique_name("Crit")
        name_info = _unique_name("Info")
        client.post(
            "/api/v1/alerts/rules",
            json=_valid_rule_payload(
                name=name_crit,
                severity="critical",
            ),
        )
        client.post(
            "/api/v1/alerts/rules",
            json=_valid_rule_payload(
                name=name_info,
                severity="info",
            ),
        )

        resp = client.get(self.url, query_string={"severity": "critical"})
        assert resp.status_code == 200
        data = resp.get_json()
        severities = {item["severity"] for item in data["items"]}
        assert severities == {"critical"} or len(data["items"]) == 0

    def test_pagination(self, client: FlaskClient) -> None:
        resp = client.get(self.url, query_string={"page": 1, "per_page": 2})
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["pagination"]["page"] == 1
        assert data["pagination"]["per_page"] == 2

    def test_page_zero_returns_422(self, client: FlaskClient) -> None:
        resp = client.get(self.url, query_string={"page": 0})
        assert resp.status_code == 422

    def test_page_negative_returns_422(self, client: FlaskClient) -> None:
        resp = client.get(self.url, query_string={"page": -1})
        assert resp.status_code == 422

    def test_per_page_zero_returns_422(self, client: FlaskClient) -> None:
        resp = client.get(self.url, query_string={"per_page": 0})
        assert resp.status_code == 422

    def test_per_page_negative_returns_422(self, client: FlaskClient) -> None:
        resp = client.get(self.url, query_string={"per_page": -1})
        assert resp.status_code == 422

    def test_per_page_exceeds_max_returns_422(self, client: FlaskClient) -> None:
        resp = client.get(self.url, query_string={"per_page": 300})
        assert resp.status_code == 422


class TestPutAlertRule:
    """Tests for PUT /api/v1/alerts/rules/<rule_id>."""

    def test_update_rule(self, client: FlaskClient) -> None:
        create_resp = client.post(
            "/api/v1/alerts/rules",
            json=_valid_rule_payload(),
        )
        rule_id = create_resp.get_json()["id"]

        updated = _valid_rule_payload(
            name=_unique_name("Updated"),
            severity="warning",
        )
        resp = client.put(f"/api/v1/alerts/rules/{rule_id}", json=updated)

        assert resp.status_code == 200
        data = resp.get_json()
        assert data["name"] == updated["name"]
        assert data["severity"] == "warning"

    def test_update_nonexistent_returns_404(self, client: FlaskClient) -> None:
        payload = _valid_rule_payload()
        resp = client.put(
            "/api/v1/alerts/rules/ar_nonexistent000000000000",
            json=payload,
        )
        assert resp.status_code == 404

    def test_update_duplicate_name_returns_409(self, client: FlaskClient) -> None:
        name_a = _unique_name("A")
        name_b = _unique_name("B")
        client.post("/api/v1/alerts/rules", json=_valid_rule_payload(name=name_a))
        resp_b = client.post("/api/v1/alerts/rules", json=_valid_rule_payload(name=name_b))
        rule_b_id = resp_b.get_json()["id"]

        resp = client.put(
            f"/api/v1/alerts/rules/{rule_b_id}",
            json=_valid_rule_payload(name=name_a),
        )
        assert resp.status_code == 409


class TestDeleteAlertRule:
    """Tests for DELETE /api/v1/alerts/rules/<rule_id>."""

    def test_delete_rule(self, client: FlaskClient) -> None:
        resp = client.post(
            "/api/v1/alerts/rules",
            json=_valid_rule_payload(),
        )
        rule_id = resp.get_json()["id"]

        resp = client.delete(f"/api/v1/alerts/rules/{rule_id}")
        assert resp.status_code == 204

    def test_delete_nonexistent_returns_404(self, client: FlaskClient) -> None:
        resp = client.delete("/api/v1/alerts/rules/ar_nonexistent000000000000")
        assert resp.status_code == 404

    def test_delete_is_permanent(self, client: FlaskClient) -> None:
        resp = client.post(
            "/api/v1/alerts/rules",
            json=_valid_rule_payload(),
        )
        rule_id = resp.get_json()["id"]

        client.delete(f"/api/v1/alerts/rules/{rule_id}")

        resp = client.put(
            f"/api/v1/alerts/rules/{rule_id}",
            json=_valid_rule_payload(),
        )
        assert resp.status_code == 404


class TestGetAlertHistory:
    """Tests for GET /api/v1/alerts/history."""

    url = "/api/v1/alerts/history"

    def test_list_history_empty(self, client: FlaskClient) -> None:
        resp = client.get(self.url)
        assert resp.status_code == 200
        data = resp.get_json()
        assert "items" in data
        assert "pagination" in data

    def test_list_history_with_filters(self, client: FlaskClient) -> None:
        resp = client.get(
            self.url,
            query_string={
                "severity": "critical",
                "page": 1,
                "per_page": 10,
            },
        )
        assert resp.status_code == 200

    def test_list_history_invalid_severity_returns_422(self, client: FlaskClient) -> None:
        resp = client.get(self.url, query_string={"severity": "panic"})
        assert resp.status_code == 422
