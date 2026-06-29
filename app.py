"""Toy FastAPI service for the Module 11 Core Skills Drill.

Two endpoints (POST /echo, GET /sum) on an in-memory app.
This version instruments the app with Prometheus metrics, request IDs,
and structured JSON request logs.
"""

import contextvars
import json
import logging
import time
import uuid

from fastapi import FastAPI, Request
from pydantic import BaseModel
from prometheus_client import Counter, Gauge, Histogram, make_asgi_app
from starlette.middleware.base import BaseHTTPMiddleware


requests_total = Counter(
    "requests_total",
    "Total HTTP requests",
    ["path", "status"],
)

request_latency_seconds = Histogram(
    "request_latency_seconds",
    "Request latency in seconds",
    ["path"],
    buckets=[0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10],
)

inflight_requests = Gauge(
    "inflight_requests",
    "In-flight requests",
)

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar(
    "request_id",
    default="",
)


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Generate one request ID per request and expose it in the response."""

    async def dispatch(self, request: Request, call_next):
        request_id = uuid.uuid4().hex
        token = request_id_var.set(request_id)

        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)

        response.headers["X-Request-ID"] = request_id
        return response


class StructuredLoggingMiddleware(BaseHTTPMiddleware):
    """Emit one structured JSON log line per request."""

    async def dispatch(self, request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        latency_ms = (time.perf_counter() - started) * 1000

        log_line = {
            "ts": time.time(),
            "level": "INFO",
            "request_id": request_id_var.get(),
            "path": request.url.path,
            "status": response.status_code,
            "latency_ms": round(latency_ms, 2),
        }

        logging.getLogger("app").info(json.dumps(log_line))

        return response


class MetricsMiddleware(BaseHTTPMiddleware):
    """Record request count, request latency, and in-flight request gauge."""

    async def dispatch(self, request: Request, call_next):
        path = request.url.path

        if path in {"/metrics", "/metrics/"}:
            return await call_next(request)

        inflight_requests.inc()
        started = time.perf_counter()
        status_code = 500

        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            elapsed_seconds = time.perf_counter() - started

            inflight_requests.dec()
            requests_total.labels(
                path=path,
                status=str(status_code),
            ).inc()
            request_latency_seconds.labels(path=path).observe(elapsed_seconds)

class EchoRequest(BaseModel):
    message: str


app = FastAPI(title="M11 Drill — Toy FastAPI Service")

app.add_middleware(MetricsMiddleware)
app.add_middleware(StructuredLoggingMiddleware)
app.add_middleware(RequestIdMiddleware)

app.mount("/metrics", make_asgi_app())


@app.post("/echo")
def echo(req: EchoRequest):
    return {"echo": req.message}


@app.get("/sum")
def sum_endpoint(a: int = 0, b: int = 0):
    return {"sum": a + b}