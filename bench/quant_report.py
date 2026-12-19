"""Combine Phase 2 results (size, VRAM, llama-bench, concurrency, perplexity, GSM8K) into one
table and plots.

Inputs (all under results/):
  quant/llama-bench/rocm-<Q>.json        llama-bench JSON (pp512, tg128)
  quant/concurrency/rocm-<q>/summary.csv concurrency harness, one row per level
  quant/concurrency/rocm-<q>/vram_gb.txt GPU memory in use while serving
  quality/perplexity.csv                 WikiText-2 perplexity per quant
  quality/gsm8k/<Q>/**/results_*.json    lm-evaluation-harness output
Outputs:
  quant/summary.csv, quant/table.md, quant/quality_vs_speed.png, quant/vram_and_throughput.png

Usage: python bench/quant_report.py
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "results"
MODELS = ROOT / "models" / "gguf"
QUANTS = ["BF16", "F16", "Q8_0", "Q6_K", "Q5_K_M", "Q4_K_M", "IQ4_XS", "Q3_K_M"]
N_PARAMS = 4.022e9  # Qwen3-4B parameter count (llama-bench "model_n_params")
# Label offsets (points) and alignment for points that sit close together on the plots
PPL_OFF = {"Q5_K_M": (4, -14, "left"), "Q4_K_M": (0, 9, "center"), "IQ4_XS": (6, -12, "left"), "Q6_K": (8, -6, "left")}
GSM_OFF = {"Q6_K": (-6, -14, "right"), "Q5_K_M": (0, 10, "center")}


def llama_bench(q: str) -> dict:
    p = RES / "quant" / "llama-bench" / f"rocm-{q}.json"
    if not p.exists():
        return {}
    rows = json.loads(p.read_text(encoding="utf-8-sig"))
    out = {}
    for r in rows:
        key = "pp512" if r.get("n_prompt", 0) > 0 else "tg128"
        out[key] = r["avg_ts"]
        out["n_params"] = r.get("model_n_params")
    return out


def concurrency(q: str) -> dict:
    d = RES / "quant" / "concurrency" / f"rocm-{q.lower()}"
    out: dict = {}
    s = d / "summary.csv"
    if s.exists():
        for r in csv.DictReader(s.open(encoding="utf-8")):
            c = int(r["concurrency"])
            out[f"total_tps_c{c}"] = float(r["total_tps"])
            out[f"lat_p95_c{c}"] = float(r["latency_p95_s"])
    v = d / "vram_gb.txt"
    if v.exists():
        nums = [float(x) for x in re.findall(r"c=\d+ ([\d.]+)", v.read_text())]
        out["vram_gb"] = max(nums) if nums else float("nan")
    return out


def perplexity() -> dict:
    p = RES / "quality" / "perplexity.csv"
    if not p.exists():
        return {}
    return {r["quant"]: (float(r["ppl"]), float(r["ppl_err"])) for r in csv.DictReader(p.open(encoding="utf-8-sig"))}


def gsm8k(q: str) -> tuple[float, float] | None:
    files = sorted((RES / "quality" / "gsm8k" / q).rglob("results_*.json"))
    if not files:
        return None
    r = json.loads(files[-1].read_text(encoding="utf-8"))["results"]["gsm8k"]
    return r["exact_match,flexible-extract"], r["exact_match_stderr,flexible-extract"]


def main() -> None:
    ppl = perplexity()
    rows = []
    for q in QUANTS:
        f = MODELS / f"qwen3-4b-instruct-2507-{q}.gguf"
        size_gb = f.stat().st_size / 1e9 if f.exists() else float("nan")
        row = {"quant": q, "size_gb": round(size_gb, 2), "bpw": round(size_gb * 8e9 / N_PARAMS, 2)}
        row |= {k: (round(v, 1) if isinstance(v, float) else v) for k, v in llama_bench(q).items() if k != "n_params"}
        row |= concurrency(q)
        if q in ppl:
            row["ppl"], row["ppl_err"] = ppl[q]
        g = gsm8k(q)
        if g:
            row["gsm8k"], row["gsm8k_err"] = g
        rows.append(row)

    base_ppl = ppl.get("BF16", (float("nan"),))[0]
    for r in rows:
        if "ppl" in r:
            r["ppl_delta_pct"] = round(100 * (r["ppl"] / base_ppl - 1), 2)

    keys = sorted({k for r in rows for k in r}, key=lambda k: list(rows[0]).index(k) if k in rows[0] else 99)
    out = RES / "quant"
    out.mkdir(parents=True, exist_ok=True)
    with (out / "summary.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)

    def fmt(v, spec):
        return format(v, spec) if isinstance(v, (int, float)) and v == v else "n/a"

    md = ["| Quant | File GB | Bits/weight | VRAM serving GB | pp512 tok/s | tg128 tok/s | Total tok/s, 16 users | p95 latency, 16 users (s) | WikiText-2 PPL (vs BF16) | GSM8K (5-shot) |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        ppl_s = f"{fmt(r.get('ppl'), '.3f')} ({fmt(r.get('ppl_delta_pct'), '+.1f')}%)" if "ppl" in r else "n/a"
        g_s = f"{100 * r['gsm8k']:.1f}% +/- {100 * r['gsm8k_err']:.1f}" if "gsm8k" in r else "n/a"
        md.append(f"| {r['quant']} | {fmt(r['size_gb'], '.2f')} | {fmt(r['bpw'], '.2f')} | {fmt(r.get('vram_gb'), '.1f')} | "
                  f"{fmt(r.get('pp512'), ',.0f')} | {fmt(r.get('tg128'), '.1f')} | {fmt(r.get('total_tps_c16'), ',.0f')} | "
                  f"{fmt(r.get('lat_p95_c16'), '.2f')} | {ppl_s} | {g_s} |")
    (out / "table.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib not installed; skipping plots")
        return

    # Colors and anatomy follow the dataviz skill's validated default palette (light surface).
    blue, orange, ink, ink2, grid = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"
    plt.rcParams.update({"axes.edgecolor": ink2, "axes.labelcolor": ink, "xtick.color": ink2, "ytick.color": ink2,
                         "text.color": ink, "axes.spines.top": False, "axes.spines.right": False, "font.size": 9})

    def style(ax):
        ax.grid(axis="y", color=grid, linewidth=0.8)
        ax.set_axisbelow(True)

    # Figure 1: quality vs speed, one series per panel (no legend needed), selective labels.
    plot = [r for r in rows if "ppl" in r and "tg128" in r and r["quant"] != "F16"]  # F16 == BF16 in quality
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    ax = axes[0]
    ax.plot([r["tg128"] for r in plot], [r["ppl"] for r in plot], "-", color=blue, linewidth=2)
    ax.plot([r["tg128"] for r in plot], [r["ppl"] for r in plot], "o", color=blue, markersize=8,
            markeredgecolor="white", markeredgewidth=2)
    for r in plot:
        ax.annotate(r["quant"], (r["tg128"], r["ppl"]), textcoords="offset points", xytext=PPL_OFF.get(r["quant"], (6, 6, "left"))[:2], ha=PPL_OFF.get(r["quant"], (6, 6, "left"))[2], fontsize=8, color=ink2)
    ax.set_xlabel("Single-user generation speed, tg128 (tok/s)")
    ax.set_ylabel("WikiText-2 perplexity (lower is better)")
    ax.set_title("Perplexity vs speed", loc="left")
    style(ax)
    ax = axes[1]
    gs = [r for r in plot if "gsm8k" in r]
    if gs:
        ax.errorbar([r["tg128"] for r in gs], [100 * r["gsm8k"] for r in gs], yerr=[100 * r["gsm8k_err"] for r in gs],
                    fmt="-o", color=blue, linewidth=2, markersize=8, markeredgecolor="white", markeredgewidth=2,
                    ecolor=ink2, elinewidth=1, capsize=3)
        for r in gs:
            ax.annotate(r["quant"], (r["tg128"], 100 * r["gsm8k"]), textcoords="offset points", xytext=GSM_OFF.get(r["quant"], (6, -12, "left"))[:2], ha=GSM_OFF.get(r["quant"], (6, -12, "left"))[2], fontsize=8, color=ink2)
    ax.set_xlabel("Single-user generation speed, tg128 (tok/s)")
    ax.set_ylabel("GSM8K accuracy, % (higher is better; bars = 1 std. error)")
    ax.set_title("Task score vs speed", loc="left")
    style(ax)
    fig.suptitle("Qwen3-4B-Instruct-2507 on RX 9070 XT, llama.cpp ROCm", fontsize=10, x=0.01, ha="left")
    fig.tight_layout()
    fig.savefig(out / "quality_vs_speed.png", dpi=130, facecolor="white")

    # Figure 2: two separate panels instead of a dual-axis chart.
    names = [r["quant"] for r in rows]
    size = [r["size_gb"] for r in rows]
    rest = [max(r.get("vram_gb", float("nan")) - r["size_gb"], 0) for r in rows]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2))
    a1.bar(names, size, color=blue, width=0.6, label="Model weights (file size)", edgecolor="white", linewidth=2)
    a1.bar(names, rest, bottom=size, color=orange, width=0.6, label="KV cache, buffers and desktop", edgecolor="white", linewidth=2)
    a1.set_ylabel("GPU memory in use while serving (GB)")
    a1.set_title("Memory: 16 slots x 2,048 tokens of KV cache", loc="left")
    a1.legend(frameon=False, fontsize=8, loc="upper right")
    style(a1)
    tps = [r.get("total_tps_c16", float("nan")) for r in rows]
    a2.bar(names, tps, color=blue, width=0.6, edgecolor="white", linewidth=2)
    for i, v in enumerate(tps):
        if v == v:
            a2.annotate(f"{v:,.0f}", (i, v), textcoords="offset points", xytext=(0, 3), ha="center", fontsize=8, color=ink2)
    a2.set_ylabel("Total output tok/s, 16 concurrent users")
    a2.set_title("Throughput at 16 users", loc="left")
    style(a2)
    for a in (a1, a2):
        a.tick_params(axis="x", labelsize=8)
    fig.tight_layout()
    fig.savefig(out / "vram_and_throughput.png", dpi=130, facecolor="white")
    print("plots saved")


if __name__ == "__main__":
    main()
