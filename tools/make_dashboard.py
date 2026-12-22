"""Writes the Grafana dashboard deploy/k8s/monitoring/llm-serving.json (provisioned into Grafana).

Panels follow the SLOs in DECISIONS D4.1 (TTFT p95 <= 1 s, latency p95 <= 4 s, errors < 1%),
split by gateway (`app`: gateway = GPU pod upstream, gateway-native = Windows llama-server).
Usage (repo root): python tools/make_dashboard.py
"""

import json
from pathlib import Path

DS = {"type": "prometheus", "uid": "prom"}


def panel(pid, title, exprs, x, y, unit="short", slo=None, w=12, h=8, desc="", axis=None):
    p = {
        "id": pid, "type": "timeseries", "title": title, "description": desc, "datasource": DS,
        "gridPos": {"x": x, "y": y, "w": w, "h": h},
        "targets": [{"refId": chr(65 + i), "expr": e, "legendFormat": leg, "datasource": DS} for i, (e, leg) in enumerate(exprs)],
        "fieldConfig": {"defaults": {"unit": unit, "custom": {"lineWidth": 2, "fillOpacity": 0}}, "overrides": []},
        "options": {"legend": {"displayMode": "list", "placement": "bottom"}, "tooltip": {"mode": "multi"}},
    }
    if slo is not None:
        p["fieldConfig"]["defaults"]["thresholds"] = {"mode": "absolute", "steps": [
            {"color": "green", "value": None}, {"color": "red", "value": slo}]}
        p["fieldConfig"]["defaults"]["custom"]["thresholdsStyle"] = {"mode": "line"}
    if axis:  # fixed y range, e.g. (0, 0.05) so a 1% threshold is readable
        p["fieldConfig"]["defaults"]["min"], p["fieldConfig"]["defaults"]["softMax"] = axis
        p["fieldConfig"]["defaults"]["custom"]["axisSoftMax"] = axis[1]
    return p


CHAT = 'route="/v1/chat/completions"'
panels = [
    panel(1, "Time to first token, p95 (SLO 1 s)",
          [('histogram_quantile(0.95, sum by (le, app) (rate(gateway_ttft_seconds_bucket[1m])))', "{{app}}")],
          0, 0, "s", slo=1.0, desc="Measured by the gateway on streamed requests."),
    panel(2, "End-to-end latency, p95 (SLO 4 s)",
          [(f'histogram_quantile(0.95, sum by (le, app) (rate(gateway_request_seconds_bucket{{{CHAT}}}[1m])))', "{{app}}")],
          12, 0, "s", slo=4.0),
    panel(3, "Requests per second by status",
          [('sum by (app, status) (rate(gateway_requests_total[1m]))', "{{app}} {{status}}")], 0, 8, "reqps"),
    panel(4, "Error ratio (SLO 1%)",
          [('1 - sum by (app) (rate(gateway_requests_total{status="200"}[1m])) / sum by (app) (rate(gateway_requests_total[1m]))', "{{app}}")],
          12, 8, "percentunit", slo=0.01, axis=(0, 0.05), desc="Non-200 answers, including 429 from the rate limit and 502 when the upstream is down."),
    panel(5, "Generated tokens per second (llama-server)",
          [('sum by (app) (rate(llamacpp:tokens_predicted_total[1m]))', "{{app}}")], 0, 16, "short"),
    panel(6, "Requests in flight",
          [('sum by (app) (gateway_inflight_requests)', "at {{app}}"), ('sum by (app) (llamacpp:requests_processing)', "decoding in {{app}}")],
          12, 16, "short", desc="At the gateway, and being decoded by llama-server (at most 16 slots)."),
    panel(7, "Batch size: tokens per decode step",
          [('sum by (app) (rate(llamacpp:tokens_predicted_total[1m])) / clamp_min(sum by (app) (rate(llamacpp:n_decode_total[1m])), 1e-9)', "{{app}}")],
          0, 24, "short", desc="How many sequences share each GPU step (continuous batching)."),
    panel(8, "GPU dedicated memory (Windows counters)",
          [('max(gpu_dedicated_memory_bytes)', "VRAM in use")], 12, 24, "bytes",
          desc="From tools/gpu_exporter.py (Windows GPU Adapter Memory counters)."),
    panel(9, "GPU compute engine busy (Windows counters)",
          [('max by (engtype) (gpu_engine_utilization_percent{engtype=~"Compute.*|3D"})', "{{engtype}}")], 0, 32, "percent",
          desc="From tools/gpu_exporter.py. ROCm work, native or through WSL2, shows on the Compute 0 engine, not 3D (GUIDE 4.1)."),
]
dash = {
    "uid": "llm-serving", "title": "LLM serving (llama-server on RX 9070 XT)", "schemaVersion": 39, "version": 1,
    "refresh": "5s", "time": {"from": "now-30m", "to": "now"}, "tags": ["llm"], "timezone": "browser", "panels": panels,
}
OUT = Path(__file__).resolve().parent.parent / "deploy" / "k8s" / "monitoring" / "llm-serving.json"


def render() -> str:
    return json.dumps(dash, indent=2) + "\n"


if __name__ == "__main__":
    OUT.write_text(render(), encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(OUT.parents[3])}")
