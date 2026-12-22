"""Streaming parser of the load generator against a fake server (GUIDE T16)."""

import asyncio
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench"))
from loadgen import one_request, percentile  # noqa: E402

PROMPT = {"id": 7, "prompt": "Name one planet."}


def run(handler) -> object:
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await one_request(client, "http://fake", "m", PROMPT, 16, 1, {})
    return asyncio.run(go())


def sse(*events: str) -> httpx.Response:
    body = "".join(f"data: {e}\n\n" for e in events).encode()
    return httpx.Response(200, stream=httpx.ByteStream(body), headers={"content-type": "text/event-stream"})


def test_counts_content_and_usage():
    r = run(lambda req: sse('{"choices":[{"delta":{"content":"Ma"}}]}', '{"choices":[{"delta":{"content":"rs"}}]}',
                            '{"choices":[],"usage":{"prompt_tokens":12,"completion_tokens":2}}', "[DONE]"))
    assert r.ok and r.prompt_tokens == 12 and r.output_tokens == 2 and r.ttft_s <= r.latency_s


def test_reasoning_tokens_count_as_output():
    r = run(lambda req: sse('{"choices":[{"delta":{"reasoning_content":"hmm"}}]}', "[DONE]"))
    assert r.ok and r.output_tokens == 1


def test_errors_are_reported_not_raised():
    r = run(lambda req: httpx.Response(429, text="slow down"))
    assert not r.ok and r.error.startswith("HTTP 429")
    r = run(lambda req: sse('{"choices":[{"delta":{}}]}', "[DONE]"))
    assert not r.ok and r.error == "no content received"


def test_percentile_matches_linear_interpolation():
    assert percentile([1, 2, 3, 4], 50) == 2.5
    assert percentile([float("nan"), 5.0], 95) == 5.0
