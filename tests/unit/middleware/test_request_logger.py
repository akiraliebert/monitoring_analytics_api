from __future__ import annotations

from flask import Flask


class TestRequestLogger:
    def test_response_contains_x_request_id_header(self, client):  # noqa: ANN001
        app: Flask = client.application

        @app.route("/_test/ping")
        def _ping():  # type: ignore[no-untyped-def]
            return "pong"

        resp = client.get("/_test/ping")

        assert "X-Request-ID" in resp.headers
        assert len(resp.headers["X-Request-ID"]) == 32  # hex UUID without dashes

    def test_request_id_is_unique_per_request(self, client):  # noqa: ANN001
        app: Flask = client.application

        @app.route("/_test/ping2")
        def _ping2():  # type: ignore[no-untyped-def]
            return "pong"

        resp1 = client.get("/_test/ping2")
        resp2 = client.get("/_test/ping2")

        assert resp1.headers["X-Request-ID"] != resp2.headers["X-Request-ID"]

    def test_request_id_available_in_g(self, client):  # noqa: ANN001
        app: Flask = client.application
        captured_id: list[str] = []

        @app.route("/_test/capture_id")
        def _capture():  # type: ignore[no-untyped-def]
            from flask import g

            captured_id.append(g.request_id)
            return "ok"

        resp = client.get("/_test/capture_id")

        assert len(captured_id) == 1
        assert captured_id[0] == resp.headers["X-Request-ID"]

    def test_error_response_still_has_request_id(self, client):  # noqa: ANN001
        app: Flask = client.application

        @app.route("/_test/error_with_id")
        def _error():  # type: ignore[no-untyped-def]
            raise ValueError("boom")

        resp = client.get("/_test/error_with_id")

        assert resp.status_code == 500
        assert "X-Request-ID" in resp.headers
