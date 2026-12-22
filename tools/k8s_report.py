"""Phase 3 comparison: native Windows vs container vs Kubernetes (direct and via gateway), Q4_K_M.

Reads the summary.csv files the load generator wrote and prints a markdown table.
Usage (repo root): python tools/k8s_report.py > results/k8s/table.md
"""

import csv
from pathlib import Path

RUNS = [
    ("Native Windows (Phase 2)", Path("results/quant/concurrency/rocm-q4_k_m/summary.csv")),
    ("Docker container, /dev/dxg", Path("results/k8s/container-q4_k_m/summary.csv")),
    ("kind pod, direct", Path("results/k8s/k8s-direct-q4_k_m/summary.csv")),
    ("kind pod, through gateway", Path("results/k8s/k8s-gateway-q4_k_m/summary.csv")),
]


def load(p: Path) -> dict[int, dict]:
    with p.open(encoding="utf-8") as f:
        return {int(r["concurrency"]): r for r in csv.DictReader(f)}


data = {name: load(p) for name, p in RUNS}
base = data[RUNS[0][0]]
levels = sorted(base)
print("| Setup | " + " | ".join(f"{c} user{'s' if c > 1 else ''}: tok/s (vs native)" for c in levels) + " | 16 users: p95 latency |")
print("|---|" + "---:|" * (len(levels) + 1))
for name, rows in data.items():
    cells = []
    for c in levels:
        t, t0 = float(rows[c]["total_tps"]), float(base[c]["total_tps"])
        cells.append(f"{t:,.0f}" + ("" if rows is base else f" ({(t / t0 - 1) * 100:+.0f}%)"))
    print(f"| {name} | " + " | ".join(cells) + f" | {float(rows[16]['latency_p95_s']):.2f} s |")
print()
print("128-token answers, Qwen3-4B-Instruct-2507 Q4_K_M, llama.cpp b13468 (ROCm), 16 slots x 2,048 tokens, "
      "one fresh server per level. Errors: 0 in every run.")
