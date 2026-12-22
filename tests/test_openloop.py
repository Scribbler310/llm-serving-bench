"""Open-loop summary and capacity rule (DECISIONS D4.1, GUIDE T28)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bench"))
from loadgen import Result  # noqa: E402
from openloop import capacity_rps, summarize  # noqa: E402


def rows(*passes: bool) -> list[dict]:
    return [{"rate_rps": float(i + 1), "slo_pass": p} for i, p in enumerate(passes)]


def test_capacity_is_highest_rate_with_every_lower_rate_passing():
    assert capacity_rps(rows(True, True, True)) == 3.0
    # the native sweep in GUIDE 4.4: 3 req/s failed, 4 and 5 passed -> capacity 2, not 5
    assert capacity_rps(rows(True, True, False, True, True, False, False)) == 2.0


def test_capacity_zero_when_lowest_rate_fails_and_order_does_not_matter():
    assert capacity_rps(rows(False, True)) == 0.0
    assert capacity_rps(list(reversed(rows(True, True, False)))) == 2.0


def ok(ttft: float, latency: float) -> Result:
    return Result(concurrency=0, prompt_id=1, ok=True, ttft_s=ttft, latency_s=latency, output_tokens=128)


def test_summary_flags_each_slo():
    good = [ok(0.1, 1.0)] * 100
    s = summarize(2.0, good, window_s=50)
    assert s["slo_pass"] and s["achieved_rps"] == 2.0 and s["output_tps"] == 256.0

    slow = [ok(0.1, 5.0)] * 100
    s = summarize(2.0, slow, window_s=50)
    assert s["slo_ttft"] and not s["slo_latency"] and not s["slo_pass"]

    errors = good[:98] + [Result(concurrency=0, prompt_id=1, ok=False, error="HTTP 502")] * 2
    s = summarize(2.0, errors, window_s=50)
    assert s["error_ratio"] == 0.02 and not s["slo_errors"] and not s["slo_pass"]
