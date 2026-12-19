"""Concurrency load generator for any OpenAI-compatible chat endpoint (llama-server, vLLM, gateway).

Closed-loop model: at concurrency C, C simulated users each send a request, wait for the full
streamed answer, then send the next one, until the run has completed the requested number of
requests. Every request streams, so time to first token (TTFT) can be measured.

Per request it records: TTFT, end-to-end latency, output tokens, and decode speed.
Per concurrency level it reports p50/p95/p99 of TTFT and latency, mean per-request tokens/s,
and total throughput (all output tokens / wall-clock time).

Usage:
  python bench/loadgen.py --url http://127.0.0.1:8080 --label vulkan-bf16 \
      --concurrency 1 4 8 16 --server-flags "<flags used to start the server>"
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import json
import platform
import statistics
import subprocess
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent


@dataclass
class Result:
    concurrency: int
    prompt_id: int
    ok: bool
    ttft_s: float = float("nan")
    latency_s: float = float("nan")
    prompt_tokens: int = 0
    output_tokens: int = 0
    decode_tps: float = float("nan")
    error: str = ""


def percentile(values: list[float], p: float) -> float:
    """Linear-interpolation percentile (same method as numpy's default). p in [0, 100]."""
    v = sorted(x for x in values if x == x)  # drop NaN
    if not v:
        return float("nan")
    if len(v) == 1:
        return v[0]
    k = (len(v) - 1) * p / 100.0
    lo = int(k)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def summarize(results: list[Result], wall_s: float) -> dict:
    ok = [r for r in results if r.ok]
    ttft = [r.ttft_s for r in ok]
    lat = [r.latency_s for r in ok]
    out_tokens = sum(r.output_tokens for r in ok)
    return {
        "requests": len(results),
        "errors": len(results) - len(ok),
        "ttft_p50_ms": percentile(ttft, 50) * 1000,
        "ttft_p95_ms": percentile(ttft, 95) * 1000,
        "ttft_p99_ms": percentile(ttft, 99) * 1000,
        "latency_p50_s": percentile(lat, 50),
        "latency_p95_s": percentile(lat, 95),
        "latency_p99_s": percentile(lat, 99),
        "per_req_tps_mean": statistics.fmean([r.decode_tps for r in ok]) if ok else float("nan"),
        "total_tps": out_tokens / wall_s if wall_s > 0 else float("nan"),
        "output_tokens": out_tokens,
        "wall_s": wall_s,
    }


async def one_request(client: httpx.AsyncClient, url: str, model: str, prompt: dict,
                      max_tokens: int, concurrency: int, headers: dict) -> Result:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt["prompt"]}],
        "max_tokens": max_tokens,
        "temperature": 0,
        "stream": True,
        "stream_options": {"include_usage": True},
        # llama-server extension: keep generating to max_tokens so every request has the
        # same output length. Servers that do not know this field ignore it.
        "ignore_eos": True,
    }
    res = Result(concurrency=concurrency, prompt_id=prompt["id"], ok=False)
    t0 = time.perf_counter()
    first = None
    chunks = 0
    try:
        async with client.stream("POST", f"{url}/v1/chat/completions", json=body, headers=headers) as r:
            if r.status_code != 200:
                res.error = f"HTTP {r.status_code}: {(await r.aread())[:200]!r}"
                return res
            async for line in r.aiter_lines():
                if not line.startswith("data: "):
                    continue
                data = line[6:].strip()
                if data == "[DONE]":
                    break
                msg = json.loads(data)
                for ch in msg.get("choices") or []:
                    d = ch.get("delta") or {}
                    # thinking models (e.g. Qwen3.5) stream reasoning tokens separately; they count as output
                    if d.get("content") or d.get("reasoning_content"):
                        chunks += 1
                        if first is None:
                            first = time.perf_counter()
                usage = msg.get("usage")
                if usage:
                    res.prompt_tokens = usage.get("prompt_tokens", 0)
                    res.output_tokens = usage.get("completion_tokens", 0)
    except (httpx.HTTPError, json.JSONDecodeError) as e:
        res.error = f"{type(e).__name__}: {e}"[:200]
        return res
    end = time.perf_counter()
    if first is None:
        res.error = "no content received"
        return res
    res.ok = True
    res.ttft_s = first - t0
    res.latency_s = end - t0
    res.output_tokens = res.output_tokens or chunks
    decode_time = end - first
    if res.output_tokens > 1 and decode_time > 0:
        res.decode_tps = (res.output_tokens - 1) / decode_time
    return res


async def run_level(url: str, model: str, prompts: list[dict], concurrency: int, n_requests: int,
                    max_tokens: int, headers: dict, timeout_s: float) -> tuple[list[Result], float]:
    queue: asyncio.Queue[dict] = asyncio.Queue()
    for i in range(n_requests):
        queue.put_nowait(prompts[i % len(prompts)])
    results: list[Result] = []
    limits = httpx.Limits(max_connections=concurrency + 2, max_keepalive_connections=concurrency + 2)
    async with httpx.AsyncClient(timeout=timeout_s, limits=limits) as client:
        async def user() -> None:
            while True:
                try:
                    p = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                results.append(await one_request(client, url, model, p, max_tokens, concurrency, headers))

        t0 = time.perf_counter()
        await asyncio.gather(*(user() for _ in range(concurrency)))
        wall = time.perf_counter() - t0
    return results, wall


def git_sha() -> str:
    try:
        return subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def server_props(url: str, headers: dict) -> dict:
    """llama-server exposes /props (slots, context, model path). Other servers may not."""
    try:
        r = httpx.get(f"{url}/props", headers=headers, timeout=10)
        if r.status_code == 200:
            p = r.json()
            return {k: p.get(k) for k in ("total_slots", "model_path", "build_info", "n_ctx") if k in p} | {
                "n_ctx": (p.get("default_generation_settings") or {}).get("n_ctx", p.get("n_ctx"))}
    except (httpx.HTTPError, ValueError):
        pass
    return {}


def write_csv(path: Path, rows: list[dict], append: bool) -> None:
    new = not (append and path.exists())
    with path.open("w" if new else "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        if new:
            w.writeheader()
        w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default="http://127.0.0.1:8080")
    ap.add_argument("--model", default="default", help="model name sent in the request body")
    ap.add_argument("--label", required=True, help="run name, e.g. vulkan-bf16")
    ap.add_argument("--prompts", default=str(ROOT / "bench" / "prompts" / "v1.jsonl"))
    ap.add_argument("--concurrency", type=int, nargs="+", default=[1, 4, 8, 16])
    ap.add_argument("--requests-per-user", type=int, default=4,
                    help="requests per level = max(16, concurrency * this)")
    ap.add_argument("--max-tokens", type=int, default=128)
    ap.add_argument("--warmup", type=int, default=2,
                    help="warmup rounds; each round runs max(concurrency) parallel requests, so every "
                         "batch size the run will use is exercised (Vulkan compiles shaders on first use)")
    ap.add_argument("--timeout", type=float, default=300)
    ap.add_argument("--api-key", default=None)
    ap.add_argument("--server-flags", default="", help="exact command used to start the server")
    ap.add_argument("--out", default=str(ROOT / "results" / "baseline"))
    ap.add_argument("--append", action="store_true",
                    help="append to existing summary.csv/requests.csv (used when each level runs on a fresh server)")
    a = ap.parse_args()

    headers = {"Authorization": f"Bearer {a.api_key}"} if a.api_key else {}
    prompts = [json.loads(line) for line in Path(a.prompts).read_text(encoding="utf-8").splitlines() if line]
    out = Path(a.out) / a.label
    out.mkdir(parents=True, exist_ok=True)

    peak = max(a.concurrency)
    print(f"warmup: {a.warmup} round(s) of {peak} parallel requests, then 1 single request")
    asyncio.run(run_level(a.url, a.model, prompts, peak, a.warmup * peak, a.max_tokens, headers, a.timeout))
    asyncio.run(run_level(a.url, a.model, prompts, 1, 1, a.max_tokens, headers, a.timeout))

    all_results: list[Result] = []
    summary_rows = []
    for c in a.concurrency:
        n = max(16, c * a.requests_per_user)
        res, wall = asyncio.run(run_level(a.url, a.model, prompts, c, n, a.max_tokens, headers, a.timeout))
        s = {"label": a.label, "concurrency": c} | summarize(res, wall)
        summary_rows.append(s)
        all_results += res
        print(f"c={c:>3}  n={n:>3}  err={s['errors']}  TTFT p50/p95 {s['ttft_p50_ms']:7.0f}/{s['ttft_p95_ms']:7.0f} ms"
              f"  latency p50/p95 {s['latency_p50_s']:6.2f}/{s['latency_p95_s']:6.2f} s"
              f"  per-req {s['per_req_tps_mean']:6.1f} tok/s  total {s['total_tps']:7.1f} tok/s")

    write_csv(out / "requests.csv", [asdict(r) for r in all_results], a.append)
    write_csv(out / "summary.csv", summary_rows, a.append)
    meta = {
        "label": a.label,
        "time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_sha": git_sha(),
        "url": a.url,
        "prompt_set": Path(a.prompts).name,
        "max_tokens": a.max_tokens,
        "ignore_eos": True,
        "temperature": 0,
        "warmup": a.warmup,
        "requests_per_user": a.requests_per_user,
        "server_flags": a.server_flags,
        "server_props": server_props(a.url, headers),
        "client": {"python": platform.python_version(), "httpx": httpx.__version__},
    }
    name = f"run-c{'-'.join(map(str, a.concurrency))}.json" if a.append else "run.json"
    (out / name).write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"saved to {out}")


if __name__ == "__main__":
    main()
