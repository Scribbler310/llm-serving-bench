"""Open-loop capacity test against an OpenAI-compatible endpoint (DECISIONS D4.1).

Requests arrive as a Poisson process at a fixed rate, whatever the server does; a closed-loop
test (bench/loadgen.py) slows its users down when the server slows and so hides overload.
For each rate: a short warmup at that rate (discarded), then a measured window. Requests that
start inside the window are waited for, then TTFT, latency and errors are checked against the
SLOs. Rates step up until the SLOs fail at two rates in a row.

Usage:
  python bench/openloop.py --url http://gateway:8000 --api-key KEY --label k8s-pod \
      --rates 1 2 3 4 5 6 7 8 --window 90 --out results/slo
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import random
import sys
import time
from dataclasses import asdict
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))
from loadgen import Result, one_request, percentile  # noqa: E402

SLO = {"ttft_p95_s": 1.0, "latency_p95_s": 4.0, "error_ratio": 0.01}


async def run_rate(url: str, model: str, prompts: list[dict], rate: float, warmup_s: float, window_s: float,
                   max_tokens: int, headers: dict, timeout_s: float, seed: int) -> tuple[list[Result], float]:
    rng = random.Random(seed)
    limits = httpx.Limits(max_connections=512, max_keepalive_connections=64)
    measured: list[asyncio.Task] = []
    others: list[asyncio.Task] = []
    async with httpx.AsyncClient(timeout=timeout_s, limits=limits) as client:
        t0 = time.perf_counter()
        t_next, i = 0.0, 0
        while t_next < warmup_s + window_s:
            delay = t0 + t_next - time.perf_counter()
            if delay > 0:
                await asyncio.sleep(delay)
            p = prompts[i % len(prompts)]
            task = asyncio.create_task(one_request(client, url, model, p, max_tokens, 0, headers))
            (measured if t_next >= warmup_s else others).append(task)
            i += 1
            t_next += rng.expovariate(rate)
        results = list(await asyncio.gather(*measured))
        await asyncio.gather(*others)
    return results, window_s


def summarize(rate: float, results: list[Result], window_s: float) -> dict:
    ok = [r for r in results if r.ok]
    n = len(results)
    row = {
        "rate_rps": rate,
        "achieved_rps": n / window_s,
        "requests": n,
        "errors": n - len(ok),
        "error_ratio": (n - len(ok)) / n if n else float("nan"),
        "ttft_p50_s": percentile([r.ttft_s for r in ok], 50),
        "ttft_p95_s": percentile([r.ttft_s for r in ok], 95),
        "latency_p50_s": percentile([r.latency_s for r in ok], 50),
        "latency_p95_s": percentile([r.latency_s for r in ok], 95),
        "output_tps": sum(r.output_tokens for r in ok) / window_s,
    }
    row["slo_ttft"] = row["ttft_p95_s"] <= SLO["ttft_p95_s"]
    row["slo_latency"] = row["latency_p95_s"] <= SLO["latency_p95_s"]
    row["slo_errors"] = row["error_ratio"] < SLO["error_ratio"]
    row["slo_pass"] = row["slo_ttft"] and row["slo_latency"] and row["slo_errors"]
    return row


def capacity_rps(rows: list[dict]) -> float:
    """Highest rate at which this rate and every lower one met the SLOs (0 if the lowest failed).

    A pass above a failed rate is not counted: a server that fails at 3 req/s cannot promise 5.
    """
    capacity = 0.0
    for r in sorted(rows, key=lambda r: r["rate_rps"]):
        if not r["slo_pass"]:
            break
        capacity = r["rate_rps"]
    return capacity


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", required=True)
    ap.add_argument("--model", default="default")
    ap.add_argument("--label", required=True)
    ap.add_argument("--prompts", default=str(Path(__file__).resolve().parent / "prompts" / "v1.jsonl"))
    ap.add_argument("--rates", type=float, nargs="+", default=[1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
    ap.add_argument("--warmup", type=float, default=10, help="seconds at each rate before measuring")
    ap.add_argument("--window", type=float, default=90, help="measured seconds at each rate")
    ap.add_argument("--max-tokens", type=int, default=128)
    ap.add_argument("--timeout", type=float, default=120)
    ap.add_argument("--api-key", default=None)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default="results/slo")
    ap.add_argument("--print-csv", action="store_true", help="print summary.csv and requests.csv at the end")
    a = ap.parse_args()

    headers = {"Authorization": f"Bearer {a.api_key}"} if a.api_key else {}
    prompts = [json.loads(line) for line in Path(a.prompts).read_text(encoding="utf-8").splitlines() if line]
    out = Path(a.out) / a.label
    out.mkdir(parents=True, exist_ok=True)
    rows, reqs, fails = [], [], 0
    for k, rate in enumerate(a.rates):
        res, window = asyncio.run(run_rate(a.url, a.model, prompts, rate, a.warmup, a.window, a.max_tokens,
                                           headers, a.timeout, a.seed + k))
        row = {"label": a.label} | summarize(rate, res, window)
        rows.append(row)
        reqs += [{"label": a.label, "rate_rps": rate} | asdict(r) for r in res]
        print(f"rate {rate:5.2f}/s  n={row['requests']:4d} err={row['errors']:3d}  TTFT p95 {row['ttft_p95_s']:6.2f} s"
              f"  latency p95 {row['latency_p95_s']:6.2f} s  {row['output_tps']:7.1f} tok/s  "
              f"{'PASS' if row['slo_pass'] else 'FAIL'}", flush=True)
        fails = 0 if row["slo_pass"] else fails + 1
        if fails >= 2:
            break
    capacity = capacity_rps(rows)
    print(f"capacity (highest rate with it and all lower rates meeting the SLOs): {capacity} req/s")
    for name, data in (("summary.csv", rows), ("requests.csv", reqs)):
        with (out / name).open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(data[0].keys()))
            w.writeheader()
            w.writerows(data)
    (out / "run.json").write_text(json.dumps({"label": a.label, "url": a.url, "slo": SLO, "capacity_rps": capacity,
                                              "warmup_s": a.warmup, "window_s": a.window, "max_tokens": a.max_tokens,
                                              "seed": a.seed, "time": time.strftime("%Y-%m-%dT%H:%M:%S")}, indent=2),
                                  encoding="utf-8")
    if a.print_csv:
        for name in ("summary.csv", "requests.csv", "run.json"):
            print(f"=== {name}")
            print((out / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
