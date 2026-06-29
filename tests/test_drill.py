"""Self-tests for the toy-service instrumentation."""

import re

from fastapi.testclient import TestClient

from app import app


def make_client() -> TestClient:
    return TestClient(app)


def generate_traffic(client: TestClient) -> None:
    for index in range(3):
        response = client.post("/echo", json={"message": f"hello-{index}"})
        assert response.status_code == 200

    for index in range(2):
        response = client.get("/sum", params={"a": index, "b": index + 1})
        assert response.status_code == 200


def test_metrics_endpoint_returns_200_after_traffic():
    """GET /metrics returns 200 after 3 calls to /echo and 2 calls to /sum."""
    client = make_client()

    generate_traffic(client)

    response = client.get("/metrics", follow_redirects=True)

    assert response.status_code == 200


def test_metrics_body_contains_three_metric_families():
    """The /metrics body contains the required metric names."""
    client = make_client()

    generate_traffic(client)

    response = client.get("/metrics", follow_redirects=True)
    body = response.text

    assert "requests_total" in body
    assert "request_latency_seconds" in body
    assert "inflight_requests" in body


def test_echo_counter_has_expected_value():
    """After 3 calls to /echo, requests_total for /echo status 200 is >= 3."""
    client = make_client()

    for index in range(3):
        response = client.post("/echo", json={"message": f"echo-{index}"})
        assert response.status_code == 200

    response = client.get("/metrics", follow_redirects=True)
    body = response.text

    match = re.search(
        r'requests_total\{path="/echo",status="200"\}\s+([0-9.]+)',
        body,
    )

    assert match is not None

    value = float(match.group(1))

    assert value >= 3


def test_x_request_id_header_set_on_every_non_metrics_response():
    """Every non-/metrics response carries a non-empty X-Request-ID header."""
    client = make_client()

    responses = [
        client.post("/echo", json={"message": "request-id-check"}),
        client.get("/sum", params={"a": 2, "b": 3}),
    ]

    for response in responses:
        assert response.status_code == 200
        assert "X-Request-ID" in response.headers
        assert response.headers["X-Request-ID"]