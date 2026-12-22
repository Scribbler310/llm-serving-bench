"""OpenAI-compatible gateway in front of llama-server.

What it adds on top of llama-server:
- API keys: `Authorization: Bearer <key>`, keys from GATEWAY_API_KEYS (comma-separated; a
  Kubernetes Secret in the cluster). /health and /metrics stay open for probes and Prometheus.
- A per-key rate limit (token bucket, GATEWAY_RATE_PER_MIN requests a minute, burst
  GATEWAY_BURST). Over the limit: 429 with Retry-After.
- Request IDs: an incoming X-Request-ID is kept, otherwise one is made; it is sent upstream,
  returned to the client and written to the access log.
- Prometheus metrics at /metrics: requests by route and status, latency, time to first token,
  output tokens, requests in flight, rate-limited requests.

The access log records method, route, status, timing, token counts and request ID; never the
prompt or the answer.
"""

from __future__ import annotations

import json
import logging
import os
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest

log = logging.getLogger("gateway")
logging.basicConfig(level=logging.INFO, format="%(message)s")
# httpx logs every upstream call (health probes included) at INFO; the access log covers requests.
logging.getLogger("httpx").setLevel(logging.WARNING)

REQUESTS = Counter("gateway_requests_total", "Requests by route and status", ["route", "status"])
LATENCY = Histogram(
    "gateway_request_seconds", "End-to-end request time", ["route"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 3, 5, 8, 13, 21, 34, 60),
)
TTFT = Histogram(
    "gateway_ttft_seconds", "Time to first streamed token",
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8),
)
TOKENS = Counter("gateway_output_tokens_total", "Output tokens returned to clients")
INFLIGHT = Gauge("gateway_inflight_requests", "Requests being served")
LIMITED = Counter("gateway_rate_limited_total", "Requests refused by the rate limit")


class TokenBucket:
    """Classic token bucket: `rate` tokens a second, at most `burst` saved up."""

    def __init__(self, rate_per_s: float, burst: float) -> None:
        self.rate, self.burst = rate_per_s, burst
        self.tokens, self.t = burst, time.monotonic()

    def take(self) -> float:
        """Take one token. Returns 0 if allowed, else seconds until one is available."""
        now = time.monotonic()
        self.tokens = min(self.burst, self.tokens + (now - self.t) * self.rate)
        self.t = now
        if self.tokens >= 1:
            self.tokens -= 1
            return 0.0
        return (1 - self.tokens) / self.rate


def create_app(transport: httpx.AsyncBaseTransport | None = None) -> FastAPI:
    """Build the app; settings are read from the environment at this point."""
    upstream = os.environ.get("GATEWAY_UPSTREAM", "http://127.0.0.1:8080")
    api_keys = {k.strip() for k in os.environ.get("GATEWAY_API_KEYS", "").split(",") if k.strip()}
    rate_per_min = float(os.environ.get("GATEWAY_RATE_PER_MIN", "600"))
    burst = float(os.environ.get("GATEWAY_BURST", "60"))
    timeout = float(os.environ.get("GATEWAY_TIMEOUT_S", "300"))
    buckets: dict[str, TokenBucket] = {}
    client = httpx.AsyncClient(base_url=upstream, timeout=timeout, transport=transport)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await client.aclose()

    app = FastAPI(title="llm-serving-bench gateway", docs_url=None, redoc_url=None, lifespan=lifespan)

    def refuse(status: int, msg: str, rid: str, headers: dict[str, str] | None = None) -> JSONResponse:
        return JSONResponse({"error": {"message": msg}}, status_code=status, headers={"X-Request-ID": rid, **(headers or {})})

    @app.get("/health")
    async def health() -> JSONResponse:
        try:
            r = await client.get("/health", timeout=3)
            ok = r.status_code == 200
        except httpx.HTTPError:
            ok = False
        return JSONResponse({"gateway": "ok", "upstream": "ok" if ok else "down"}, status_code=200 if ok else 503)

    @app.get("/metrics")
    async def metrics() -> Response:
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    @app.api_route("/v1/{path:path}", methods=["GET", "POST"])
    async def proxy(path: str, request: Request) -> Response:
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        route = f"/v1/{path}" if path in ("chat/completions", "completions", "models") else "/v1/other"
        key = request.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not api_keys or key not in api_keys:
            REQUESTS.labels(route, "401").inc()
            return refuse(401, "missing or invalid API key", rid)
        bucket = buckets.setdefault(key, TokenBucket(rate_per_min / 60, burst))
        wait = bucket.take()
        if wait:
            LIMITED.inc()
            REQUESTS.labels(route, "429").inc()
            return refuse(429, "rate limit exceeded", rid, {"Retry-After": str(max(1, round(wait)))})

        body = await request.body()
        stream = False
        if body:
            try:
                stream = bool(json.loads(body).get("stream"))
            except (ValueError, AttributeError):
                pass
        headers = {"content-type": request.headers.get("content-type", "application/json"), "x-request-id": rid}
        t0 = time.perf_counter()
        INFLIGHT.inc()
        try:
            upstream_req = client.build_request(request.method, f"/v1/{path}", content=body, headers=headers)
            resp = await client.send(upstream_req, stream=True)
        except httpx.HTTPError as e:
            INFLIGHT.dec()
            REQUESTS.labels(route, "502").inc()
            log.info(json.dumps({"rid": rid, "route": route, "status": 502, "error": type(e).__name__}))
            return refuse(502, "upstream unavailable", rid)

        if not stream:
            try:
                data = await resp.aread()
            finally:
                await resp.aclose()
                INFLIGHT.dec()
            dt = time.perf_counter() - t0
            n = 0
            try:
                n = int(json.loads(data).get("usage", {}).get("completion_tokens", 0))
            except (ValueError, AttributeError):
                pass
            TOKENS.inc(n)
            LATENCY.labels(route).observe(dt)
            REQUESTS.labels(route, str(resp.status_code)).inc()
            log.info(json.dumps({"rid": rid, "route": route, "status": resp.status_code, "s": round(dt, 4), "tokens": n}))
            return Response(data, status_code=resp.status_code, media_type=resp.headers.get("content-type"), headers={"X-Request-ID": rid})

        async def relay() -> AsyncIterator[bytes]:
            first, n = None, 0
            try:
                async for chunk in resp.aiter_raw():
                    if first is None:
                        first = time.perf_counter() - t0
                        TTFT.observe(first)
                    # Each SSE event with content is one generated token (llama-server streams per token).
                    n += chunk.count(b'"content":"') - chunk.count(b'"content":""')
                    yield chunk
            finally:
                await resp.aclose()
                INFLIGHT.dec()
                dt = time.perf_counter() - t0
                TOKENS.inc(max(n, 0))
                LATENCY.labels(route).observe(dt)
                REQUESTS.labels(route, str(resp.status_code)).inc()
                log.info(json.dumps({"rid": rid, "route": route, "status": resp.status_code, "s": round(dt, 4),
                                     "ttft": round(first or 0, 4), "tokens": max(n, 0)}))

        return StreamingResponse(relay(), status_code=resp.status_code, media_type=resp.headers.get("content-type"),
                                 headers={"X-Request-ID": rid})

    return app


app = create_app()
