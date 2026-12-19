# llm-serving-bench

Serving and benchmarking an open LLM on a consumer AMD GPU (Radeon RX 9070 XT, 16 GB, RDNA4 / gfx1201): speed and quality across quantization levels and concurrency, a local Kubernetes deployment behind a FastAPI gateway, Prometheus and Grafana monitoring with two SLOs, and CI/CD. No cloud, $0 budget.

**Status:** Phase 0 (discovery) done, awaiting approval of the engine, model and OS path. See [docs/DECISIONS.md](docs/DECISIONS.md).

## Planned architecture

```mermaid
flowchart LR
    client[Client / bench harness / k6] -->|OpenAI API + API key| gw[FastAPI gateway<br/>rate limit, request IDs, /metrics]
    gw --> ls[llama-server<br/>llama.cpp, GPU]
    gw -. optional .-> vllm[vLLM on ROCm]
    ls --> gpu[(RX 9070 XT<br/>16 GB)]
    models[(Host model folder<br/>read-only mount)] --> ls
    prom[Prometheus] -->|scrape| gw
    prom -->|scrape| ls
    prom -->|scrape| gexp[GPU metrics exporter]
    graf[Grafana] --> prom
```

## Hardware and software

| | |
|---|---|
| GPU | AMD Radeon RX 9070 XT, 16 GB, gfx1201, Adrenalin 26.11.2 |
| CPU / RAM | Intel Core Ultra 7 270K Plus, 32 GB DDR5-6000 |
| OS | Windows 11 Pro (Phases 1 and 2 native; Linux via WSL2 proposed for vLLM and Kubernetes) |
| Proposed engine | llama.cpp `llama-server` (Vulkan and ROCm builds), vLLM on ROCm as a timeboxed second engine |
| Proposed model | Qwen3-4B-Instruct-2507 (Apache-2.0), quantized from BF16 to F16, Q8_0, Q6_K, Q5_K_M and Q4_K_M; Qwen3.5 9B Q4_K_M as a realistic-size data point |

## Results

None yet. Tables for baseline speed, quality vs speed by quant, latency under load and SLO findings will appear here.

## Reproduce

Everything, step by step, including the commands that failed: [docs/GUIDE.md](docs/GUIDE.md). What the machine has: [docs/inventory.md](docs/inventory.md).

## Sources

Checked 2026-12-18:

- [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases) (build b13468 with Windows Vulkan and ROCm 10.0 zips)
- [AMD ROCm WSL compatibility matrix](https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/compatibility/compatibilityrad/wsl/wsl_compatibility.html) and [WSL how-to](https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/install/installrad/wsl/howto_wsl.html)
- [Phoronix: AMD production ROCDXG for WSL](https://phoronix.com/news/amd-wsl-rocm-rocdxg) (2026-03-30)
- [AMD: vLLM inference and serving on ROCm](https://rocm.docs.amd.com/projects/ai-ecosystem/en/latest/inference/vllm.html) and [rocm/vllm image tags](https://hub.docker.com/r/rocm/vllm/tags)
- [Community gfx1201 vLLM image notes](https://hub.docker.com/r/stilldeadcode/vllm-radiance) (no flash-attention kernels for gfx1201)
- [Qwen/Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) and [Qwen/Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B)
- [rocmate gfx1201 notes](https://t0nd3.github.io/rocmate/gfx1201/)
