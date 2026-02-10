from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from flask.testing import FlaskClient


def _unique_name(prefix: str = "Dashboard") -> str:
    return f"{prefix} {uuid.uuid4().hex[:8]}"


def _valid_dashboard_payload(**overrides: Any) -> dict[str, Any]:
    """Build a valid dashboard creation payload with unique name."""
    data: dict[str, Any] = {
        "name": _unique_name(),
        "description": "Key metrics for the payment processing pipeline",
        "widgets": [
            {
                "title": "Request Latency (p95)",
                "type": "timeseries",
                "metric_name": "http_request_duration_ms",
                "aggregation": "p95",
                "tags_filter": {"service": "payment-api"},
                "position": {"x": 0, "y": 0, "w": 6, "h": 4},
            },
            {
                "title": "Total Orders",
                "type": "counter",
                "metric_name": "orders_total",
                "aggregation": "sum",
                "tags_filter": {"service": "order-service"},
                "position": {"x": 6, "y": 0, "w": 3, "h": 2},
            },
        ],
    }
    data.update(overrides)
    return data


class TestPostDashboard:
    """Tests for POST /api/v1/dashboards."""

    url = "/api/v1/dashboards"

    def test_create_dashboard(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload()
        resp = client.post(self.url, json=payload)

        assert resp.status_code == 201
        data = resp.get_json()
        assert data["name"] == payload["name"]
        assert data["description"] == payload["description"]
        assert len(data["widgets"]) == 2
        assert "id" in data
        assert data["id"].startswith("db_")
        assert "created_at" in data
        assert "updated_at" in data

    def test_create_widget_details(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload()
        resp = client.post(self.url, json=payload)

        assert resp.status_code == 201
        widget = resp.get_json()["widgets"][0]
        assert widget["title"] == "Request Latency (p95)"
        assert widget["type"] == "timeseries"
        assert widget["metric_name"] == "http_request_duration_ms"
        assert widget["aggregation"] == "p95"
        assert widget["tags_filter"] == {"service": "payment-api"}
        assert widget["position"] == {"x": 0, "y": 0, "w": 6, "h": 4}
        assert widget["id"].startswith("wg_")

    def test_create_without_description(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload()
        payload.pop("description")
        resp = client.post(self.url, json=payload)

        assert resp.status_code == 201
        assert resp.get_json()["description"] is None

    def test_duplicate_name_returns_409(self, client: FlaskClient) -> None:
        name = _unique_name()
        client.post(self.url, json=_valid_dashboard_payload(name=name))

        resp = client.post(self.url, json=_valid_dashboard_payload(name=name))
        assert resp.status_code == 409

    def test_missing_name_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload()
        del payload["name"]
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_missing_widgets_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload()
        del payload["widgets"]
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_empty_widgets_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload(widgets=[])
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_too_many_widgets_returns_422(self, client: FlaskClient) -> None:
        widgets = [
            {
                "title": f"Widget {i}",
                "type": "counter",
                "metric_name": "test_metric",
                "aggregation": "sum",
                "position": {"x": 0, "y": i, "w": 6, "h": 1},
            }
            for i in range(21)
        ]
        payload = _valid_dashboard_payload(widgets=widgets)
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_invalid_widget_type_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload()
        payload["widgets"][0]["type"] = "sparkline"
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_invalid_aggregation_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload()
        payload["widgets"][0]["aggregation"] = "median"
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_name_too_long_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload(name="x" * 257)
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_description_too_long_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload(description="x" * 1025)
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_invalid_position_w_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload()
        payload["widgets"][0]["position"]["w"] = 13
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_invalid_position_h_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload()
        payload["widgets"][0]["position"]["h"] = 9
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_negative_position_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload()
        payload["widgets"][0]["position"]["x"] = -1
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_invalid_widget_metric_name_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload()
        payload["widgets"][0]["metric_name"] = "INVALID"
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422

    def test_widget_too_many_tags_returns_422(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload()
        payload["widgets"][0]["tags_filter"] = {f"key{i}": f"val{i}" for i in range(21)}
        resp = client.post(self.url, json=payload)
        assert resp.status_code == 422


class TestGetDashboards:
    """Tests for GET /api/v1/dashboards."""

    url = "/api/v1/dashboards"

    def test_list_empty(self, client: FlaskClient) -> None:
        resp = client.get(self.url)
        assert resp.status_code == 200
        data = resp.get_json()
        assert "items" in data
        assert "pagination" in data

    def test_list_returns_created_dashboard(self, client: FlaskClient) -> None:
        name = _unique_name()
        client.post(self.url, json=_valid_dashboard_payload(name=name))

        resp = client.get(self.url)
        assert resp.status_code == 200
        data = resp.get_json()
        names = [item["name"] for item in data["items"]]
        assert name in names

    def test_list_item_has_widgets_count(self, client: FlaskClient) -> None:
        name = _unique_name()
        client.post(self.url, json=_valid_dashboard_payload(name=name))

        resp = client.get(self.url)
        assert resp.status_code == 200
        items = resp.get_json()["items"]
        matching = [i for i in items if i["name"] == name]
        assert len(matching) == 1
        assert matching[0]["widgets_count"] == 2

    def test_list_item_has_no_widgets_detail(self, client: FlaskClient) -> None:
        name = _unique_name()
        client.post(self.url, json=_valid_dashboard_payload(name=name))

        resp = client.get(self.url)
        items = resp.get_json()["items"]
        matching = [i for i in items if i["name"] == name]
        assert "widgets" not in matching[0]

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


class TestGetDashboard:
    """Tests for GET /api/v1/dashboards/<dashboard_id>."""

    def test_get_dashboard(self, client: FlaskClient) -> None:
        create_resp = client.post(
            "/api/v1/dashboards",
            json=_valid_dashboard_payload(),
        )
        dashboard_id = create_resp.get_json()["id"]

        resp = client.get(f"/api/v1/dashboards/{dashboard_id}")
        assert resp.status_code == 200
        data = resp.get_json()
        assert data["id"] == dashboard_id
        assert len(data["widgets"]) == 2

    def test_get_nonexistent_returns_404(self, client: FlaskClient) -> None:
        resp = client.get("/api/v1/dashboards/db_nonexistent000000000000")
        assert resp.status_code == 404


class TestPutDashboard:
    """Tests for PUT /api/v1/dashboards/<dashboard_id>."""

    def test_update_dashboard(self, client: FlaskClient) -> None:
        create_resp = client.post(
            "/api/v1/dashboards",
            json=_valid_dashboard_payload(),
        )
        dashboard_id = create_resp.get_json()["id"]

        updated = _valid_dashboard_payload(
            name=_unique_name("Updated"),
            description="Updated description",
        )
        resp = client.put(f"/api/v1/dashboards/{dashboard_id}", json=updated)

        assert resp.status_code == 200
        data = resp.get_json()
        assert data["name"] == updated["name"]
        assert data["description"] == "Updated description"

    def test_update_replaces_widgets(self, client: FlaskClient) -> None:
        create_resp = client.post(
            "/api/v1/dashboards",
            json=_valid_dashboard_payload(),
        )
        dashboard_id = create_resp.get_json()["id"]
        assert len(create_resp.get_json()["widgets"]) == 2

        updated = _valid_dashboard_payload(
            name=_unique_name("Single Widget"),
            widgets=[
                {
                    "title": "Only Widget",
                    "type": "gauge",
                    "metric_name": "cpu_usage",
                    "aggregation": "avg",
                    "position": {"x": 0, "y": 0, "w": 12, "h": 4},
                }
            ],
        )
        resp = client.put(f"/api/v1/dashboards/{dashboard_id}", json=updated)

        assert resp.status_code == 200
        assert len(resp.get_json()["widgets"]) == 1
        assert resp.get_json()["widgets"][0]["title"] == "Only Widget"

    def test_update_nonexistent_returns_404(self, client: FlaskClient) -> None:
        payload = _valid_dashboard_payload()
        resp = client.put(
            "/api/v1/dashboards/db_nonexistent000000000000",
            json=payload,
        )
        assert resp.status_code == 404

    def test_update_duplicate_name_returns_409(self, client: FlaskClient) -> None:
        name_a = _unique_name("A")
        name_b = _unique_name("B")
        client.post("/api/v1/dashboards", json=_valid_dashboard_payload(name=name_a))
        resp_b = client.post(
            "/api/v1/dashboards",
            json=_valid_dashboard_payload(name=name_b),
        )
        dashboard_b_id = resp_b.get_json()["id"]

        resp = client.put(
            f"/api/v1/dashboards/{dashboard_b_id}",
            json=_valid_dashboard_payload(name=name_a),
        )
        assert resp.status_code == 409

    def test_update_same_name_no_conflict(self, client: FlaskClient) -> None:
        name = _unique_name("Same")
        create_resp = client.post(
            "/api/v1/dashboards",
            json=_valid_dashboard_payload(name=name),
        )
        dashboard_id = create_resp.get_json()["id"]

        resp = client.put(
            f"/api/v1/dashboards/{dashboard_id}",
            json=_valid_dashboard_payload(name=name),
        )
        assert resp.status_code == 200


class TestDeleteDashboard:
    """Tests for DELETE /api/v1/dashboards/<dashboard_id>."""

    def test_delete_dashboard(self, client: FlaskClient) -> None:
        resp = client.post(
            "/api/v1/dashboards",
            json=_valid_dashboard_payload(),
        )
        dashboard_id = resp.get_json()["id"]

        resp = client.delete(f"/api/v1/dashboards/{dashboard_id}")
        assert resp.status_code == 204

    def test_delete_nonexistent_returns_404(self, client: FlaskClient) -> None:
        resp = client.delete("/api/v1/dashboards/db_nonexistent000000000000")
        assert resp.status_code == 404

    def test_delete_is_permanent(self, client: FlaskClient) -> None:
        resp = client.post(
            "/api/v1/dashboards",
            json=_valid_dashboard_payload(),
        )
        dashboard_id = resp.get_json()["id"]

        client.delete(f"/api/v1/dashboards/{dashboard_id}")

        resp = client.get(f"/api/v1/dashboards/{dashboard_id}")
        assert resp.status_code == 404

    def test_delete_cascades_widgets(self, client: FlaskClient) -> None:
        """After deleting a dashboard, the name should be available again."""
        name = _unique_name("Cascade")
        resp = client.post(
            "/api/v1/dashboards",
            json=_valid_dashboard_payload(name=name),
        )
        dashboard_id = resp.get_json()["id"]

        client.delete(f"/api/v1/dashboards/{dashboard_id}")

        # Name is free again — can create with same name
        resp = client.post(
            "/api/v1/dashboards",
            json=_valid_dashboard_payload(name=name),
        )
        assert resp.status_code == 201
