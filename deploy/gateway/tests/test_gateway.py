"""Gateway tests against a fake llama-server (no GPU, no network)."""

import json
import sys
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import app as gw  # noqa: E402

SSE = (
    b'data: {"choices":[{"delta":{"content":"Hel"}}]}\n\n'
    b'data: {"choices":[{"delta":{"content":"lo"}}]}\n\n'
    b'data: {"choices":[{"delta":{"content":""},"finish_reason":"stop"}]}\n\n'
    b"data: [DONE]\n\n"
)


def fake_upstream(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/health":
        return httpx.Response(200, json={"status": "ok"})
    assert request.headers.get("x-request-id")
    body = json.loads(request.content or b"{}")
    if body.get("stream"):
        return httpx.Response(200, stream=httpx.ByteStream(SSE), headers={"content-type": "text/event-stream"})
    return httpx.Response(200, json={"choices": [{"message": {"content": "Hello"}}], "usage": {"completion_tokens": 2}})


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("GATEWAY_API_KEYS", "k1,k2")
    monkeypatch.setenv("GATEWAY_RATE_PER_MIN", "60")
    monkeypatch.setenv("GATEWAY_BURST", "3")
    return TestClient(gw.create_app(transport=httpx.MockTransport(fake_upstream)))


CHAT = {"model": "m", "messages": [{"role": "user", "content": "hi"}]}


def test_rejects_missing_and_wrong_key(client):
    assert client.post("/v1/chat/completions", json=CHAT).status_code == 401
    assert client.post("/v1/chat/completions", json=CHAT, headers={"Authorization": "Bearer nope"}).status_code == 401


def test_non_streaming_passthrough_keeps_request_id(client):
    r = client.post("/v1/chat/completions", json=CHAT, headers={"Authorization": "Bearer k1", "X-Request-ID": "abc"})
    assert r.status_code == 200
    assert r.json()["choices"][0]["message"]["content"] == "Hello"
    assert r.headers["x-request-id"] == "abc"


def test_streaming_passthrough_and_token_count(client):
    tokens0 = REGISTRY.get_sample_value("gateway_output_tokens_total") or 0
    ttft0 = REGISTRY.get_sample_value("gateway_ttft_seconds_count") or 0
    r = client.post("/v1/chat/completions", json={**CHAT, "stream": True}, headers={"Authorization": "Bearer k1"})
    assert r.status_code == 200
    assert r.content == SSE
    assert len(r.headers["x-request-id"]) == 32
    assert REGISTRY.get_sample_value("gateway_output_tokens_total") - tokens0 == 2
    assert REGISTRY.get_sample_value("gateway_ttft_seconds_count") - ttft0 == 1


def test_rate_limit_is_per_key(client):
    h1 = {"Authorization": "Bearer k1"}
    codes = [client.post("/v1/chat/completions", json=CHAT, headers=h1).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]
    assert client.post("/v1/chat/completions", json=CHAT, headers={"Authorization": "Bearer k2"}).status_code == 200


def test_health_and_metrics_need_no_key(client):
    assert client.get("/health").json() == {"gateway": "ok", "upstream": "ok"}
    assert client.get("/metrics").status_code == 200


def test_upstream_down_gives_502(monkeypatch):
    monkeypatch.setenv("GATEWAY_API_KEYS", "k1")
    def down(request):
        raise httpx.ConnectError("refused")

    c = TestClient(gw.create_app(transport=httpx.MockTransport(down)))
    assert c.post("/v1/chat/completions", json=CHAT, headers={"Authorization": "Bearer k1"}).status_code == 502
    assert c.get("/health").status_code == 503
