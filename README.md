# llm-serving-bench

Serving and benchmarking an open LLM on a consumer AMD GPU (Radeon RX 9070 XT, 16 GB, RDNA4 / gfx1201): speed and quality across quantization levels and concurrency, a local Kubernetes deployment behind a FastAPI gateway, Prometheus and Grafana monitoring with two SLOs, and CI/CD. No cloud, $0 budget.

**Status:** all five phases done: llama.cpp baseline, quantization sweep, Kubernetes deployment behind a gateway, Prometheus and Grafana with SLO capacity tests, and CI/CD (vLLM deferred, DECISIONS D1.4). Phases 6 to 8 choose a local model for coding by finished tasks, not by tokens per second. Phase 9 tests the same model on pictures. Default serving quant: **Q4_K_M**. Decisions and their outcomes: [docs/DECISIONS.md](docs/DECISIONS.md).

## What I found

- **Q4_K_M is the serving default.** Against BF16 it costs 1.7% perplexity and no measurable GSM8K score (89.2% vs 89.9%, standard error about 0.9 points), and serves 16 users at 1,061 tok/s on one 16 GB card (Phase 2).
- **Kubernetes and the gateway cost nothing measurable; the WSL2 GPU path costs a third.** The same server in a container on Windows loses 15% at 1 user and 32% at 16 users, and the kind pod and the gateway add nothing on top (Phase 3).
- **Under open-loop traffic, capacity is 1 req/s in the cluster and 2 req/s native** at p95 TTFT 1 s and p95 latency 4 s. Latency, not time to first token, breaks first: requests spread over the server's 16 slots decode at about half their closed-loop speed (Phase 4).
- **Some fixes did not help, and are kept in the record:** `--no-cache-prompt` changed nothing, and `--kv-unified` queued requests for 15 to 30 s.
- **Every change is checked on a fresh cluster.** CI deploys the real manifests with a stub model server and runs auth, streaming, rate-limit, load and scrape checks (Phase 5).
- **The local coding model is Muse Glimmer 1.5 30B, and tokens per second would have picked another one.** With the tests visible it solved 50 of 52 runs at 102 finished tasks per hour; Qwen4-35B-A3B writes about 2.6 times as fast in the same runs, solved 43 and finished 79 per hour, spending 42% of its tokens on runs that failed. More thinking cost 67% more tokens and solved nothing extra (Phases 7 and 8). Small sample: it picks a model for this machine, it is not a benchmark score.

## Architecture

As built: the gateway, llama-server as a GPU pod in a kind cluster, the in-cluster load generator, Prometheus and Grafana. A second gateway can point at the native Windows llama-server instead of the pod (DECISIONS D3.2). The GPU exporter runs on Windows.

```mermaid
flowchart LR
    client[Client / load generator pod] -->|OpenAI API + API key| gw[FastAPI gateway<br/>rate limit, request IDs, /metrics]
    gw --> ls[llama-server pod<br/>llama.cpp, ROCm via /dev/dxg]
    client -.-> gwn[gateway-native]
    gwn -.-> lsn[llama-server on Windows<br/>native ROCm]
    ls --> gpu[(RX 9070 XT<br/>16 GB)]
    lsn --> gpu
    models[(Host model folder<br/>read-only mount)] --> ls
    prom[Prometheus] -->|scrape| gw
    prom -->|scrape| ls
    prom -->|scrape| lsn
    prom -->|scrape| gexp[GPU exporter on Windows<br/>performance counters]
    graf[Grafana] --> prom
```

## Hardware and software

| | |
|---|---|
| GPU | AMD Radeon RX 9070 XT, 16 GB, gfx1201, Adrenalin 26.11.2 |
| CPU / RAM | Intel Core Ultra 7 270K Plus, 32 GB DDR5-6000 |
| OS | Windows 11 Pro (Phases 1 and 2 native; Linux via WSL2 proposed for vLLM and Kubernetes) |
| Engine | llama.cpp `llama-server` b13468, ROCm build for serving (Vulkan compared); vLLM deferred (see DECISIONS D1.4) |
| Model | Qwen3-4B-Instruct-2507 (Apache-2.0), quantized from BF16 to F16, Q8_0, Q6_K, Q5_K_M, Q4_K_M, IQ4_XS and Q3_K_M; Qwen3.5 9B Q4_K_M as a realistic-size data point |

## Results

### Baseline: llama-server, Qwen3-4B-Instruct-2507, 128-token answers

Total throughput in tok/s (TTFT p95 in brackets). Each level runs on a fresh server with 16 slots of 2,048 tokens.

| Config | 1 user | 4 users | 8 users | 16 users |
|---|---|---|---|---|
| ROCm BF16 | 65 (45 ms) | 229 (131 ms) | 411 (275 ms) | 676 (534 ms) |
| Vulkan BF16 | 72 (47 ms) | 154 (170 ms) | 212 (274 ms) | 556 (456 ms) |
| ROCm Q4_K_M | 157 (31 ms) | 438 (99 ms) | 718 (215 ms) | 1,048 (400 ms) |
| Vulkan Q4_K_M | 183 (39 ms) | 506 (262 ms) | 595 (602 ms) | 877 (505 ms) |

Findings so far:

- Single-request benchmarks favour Vulkan, but under concurrency ROCm wins: Vulkan's generation speed stalls between batch 3 and 8.
- A long-running llama-server that has served 16 users runs later, lighter loads up to 2.2x slower, because requests get spread across slots (details in [GUIDE step 1.5](docs/GUIDE.md#15-the-load-generator-and-a-surprise-at-4-to-8-users)).

Full tables: [results/baseline/table.md](results/baseline/table.md).

### Quantization sweep: quality vs speed (ROCm)

| Quant | File GB | 1-user tok/s | 16-user tok/s | p95 latency, 16 users | VRAM serving | WikiText-2 PPL | GSM8K 5-shot |
|---|---|---|---|---|---|---|---|
| BF16 | 8.05 | 65.7 | 668 | 3.26 s | 14.7 GB | 10.546 | 89.9% |
| Q8_0 | 4.28 | 113.3 | 895 | 2.41 s | 10.9 GB | 10.551 (+0.1%) | 90.4% |
| Q6_K | 3.31 | 142.8 | 975 | 2.20 s | 10.0 GB | 10.502 (-0.4%) | 90.4% |
| Q5_K_M | 2.89 | 155.1 | 1,000 | 2.13 s | 9.6 GB | 10.653 (+1.0%) | 90.3% |
| **Q4_K_M** | 2.50 | 167.8 | **1,061** | **2.03 s** | 9.2 GB | 10.726 (+1.7%) | 89.2% |
| IQ4_XS | 2.29 | 177.9 | 1,039 | 2.08 s | 8.9 GB | 10.705 (+1.5%) | 90.8% |
| Q3_K_M | 2.08 | 192.9 | 949 | 2.26 s | 8.7 GB | 12.335 (+17.0%) | 87.0% |

1-user speed is llama-bench tg128; GSM8K standard error is about 0.8 to 0.9 points. F16 is identical to BF16 in quality and speed ([full table](results/quant/table.md)).

![Quality vs speed](results/quant/quality_vs_speed.png)

![Memory and throughput](results/quant/vram_and_throughput.png)

Findings:

- 16 to 8 bits is free, and 8 to about 4.5 bits costs 1 to 2% perplexity with no measurable GSM8K change. Q3_K_M is where quality breaks.
- At 1 user, speed tracks file size (memory-bound). At 16 users, Q4_K_M beats the smaller IQ4_XS and Q3_K_M because the GPU becomes compute-bound and simpler unpacking wins.
- Default for serving: **Q4_K_M** (highest 16-user throughput and lowest p95 latency, no task-level quality loss). Reasoning: [DECISIONS D2.3](docs/DECISIONS.md).

### Second model: Qwen3.5 9B Q4_K_M

| Model | File GB | 1 user | 4 users | 8 users | 16 users | TTFT p95, 16 users | VRAM serving |
|---|---|---|---|---|---|---|---|
| Qwen3-4B Q4_K_M | 2.50 | 156 | 439 | 729 | 1,061 | 393 ms | 9.2 GB |
| Qwen3.5 9B Q4_K_M | 5.62 | 93 | 260 | 402 | 601 | 753 ms | 8.9 GB |

Total tok/s, same harness. The 9B is 2.2x larger but only about 1.7x slower, and needs less memory while serving: its hybrid attention keeps a full KV cache in only some layers ([GUIDE step 2.6](docs/GUIDE.md#26-a-realistic-size-data-point-qwen35-9b)).

### Kubernetes: what the container, the cluster and the gateway cost (Phase 3)

llama-server runs in a kind pod on the GPU through WSL2's `/dev/dxg` bridge (AMD librocdxg, no device plugin), behind a FastAPI gateway with API keys, per-key rate limits, request IDs and Prometheus metrics.

| Setup (Q4_K_M) | 1 user | 4 users | 8 users | 16 users | 16 users: p95 latency |
|---|---:|---:|---:|---:|---:|
| Native Windows (Phase 2) | 156 | 439 | 729 | 1,061 | 2.03 s |
| Docker container, /dev/dxg | 132 (-15%) | 328 (-25%) | 504 (-31%) | 716 (-32%) | 3.34 s |
| kind pod, direct | 132 (-15%) | 327 (-25%) | 516 (-29%) | 710 (-33%) | 3.32 s |
| kind pod, through gateway | 133 (-14%) | 329 (-25%) | 514 (-30%) | 720 (-32%) | 3.25 s |

Total tok/s, 128-token answers, one fresh server per level, 0 errors. Kubernetes and the gateway cost nothing measurable; the whole loss is the WSL2 GPU path, which also shows without any server in llama-bench (prompt processing -34%, single-stream generation -10%). Details: [GUIDE Phase 3](docs/GUIDE.md#phase-3-kubernetes).

### Capacity against SLOs, open-loop traffic (Phase 4)

SLOs: time to first token p95 at most 1 s, end-to-end p95 at most 4 s, errors under 1%. Requests arrive at a fixed average rate (Poisson), whatever the server does; capacity is the highest rate at which it and every lower rate meet all three.

| Upstream (through the gateway) | Capacity | At 1 req/s: latency p95 | At 2 req/s: latency p95 | First SLO to break |
|---|---:|---:|---:|---|
| GPU pod in kind (WSL2) | 1 req/s | 1.82 s | 4.63 s | latency p95 |
| Native Windows llama-server | 2 req/s | 1.39 s | 2.90 s | latency p95 (3 req/s passes only on a fresh server) |

0 errors in every step. Two llama-server flags were tested against the slowdown under open-loop traffic: `--no-cache-prompt` changed nothing, `--kv-unified` caused 15 to 30 s of queueing. Details, the 3 req/s reruns and the dashboard: [GUIDE Phase 4](docs/GUIDE.md#phase-4-observability-and-load).

![Grafana dashboard during the Phase 4 runs](docs/img/grafana-phase4.png)

### CI/CD (Phase 5)

| Workflow | When | What |
|---|---|---|
| `ci.yml` | every push and pull request | ruff, 15 unit tests, then `tools/ci-smoke.sh`: a fresh kind cluster with the real gateway, Prometheus and Grafana manifests and a stub model server; checks auth, streaming, request IDs, the rate limit, an open-loop run and Prometheus targets |
| `release.yml` | tag `v*` | builds the gateway and load generator images and pushes them to the GitHub Container Registry |

The GPU path cannot run on GitHub's runners, so the benchmarks stay manual (DECISIONS D5.1). All of it runs locally: [GUIDE Phase 5](docs/GUIDE.md#phase-5-cicd-and-write-up).

### Coding agent pilot (Phase 6)

Tokens per second do not say whether a model gets work done, so this phase counts finished tasks. [Caldera](https://github.com/yassinsolim/caldera) (an AMD port of the Basalt engine, commit `52bef0b`, built natively on Windows) runs Qwen4-35B-A3B with 91% of its expert weights in VRAM and 1 GiB in RAM.

| Qwen4-35B-A3B | Chat tok/s | Code tok/s | RAM it takes, chat and code |
|---|---|---|---|
| 4-bit (NVFP4) | 122 | 168 | 12.5 GiB |
| **3-bit (STQ 3.0 bpw)** | **133** | **178** | **6.2 GiB** |

The 3-bit pack leaves room for other programs, so it went into the pilot: 13 tasks drawn at random with a fixed seed, one run each. Three are agent tasks written for this project (find the file, edit it, run the tests; scored by hidden tests), ten are exercises from the Aider polyglot benchmark with one retry.

| | Qwen4-35B-A3B 3-bit, thinking low | Qwen3.5 9B, coding settings | Qwen3.5 9B, general settings |
|---|---|---|---|
| Agent tasks | **3 of 3** | 2 of 3 | 2 of 3 |
| Exercises | **6 of 10** | 1 of 10 | 2 of 9 |
| Finished tasks per hour | **21** | 4 | 9 |

The 9B solved nothing that the larger model did not. With its coding settings, 4 of 13 tasks had a reply that never ended. The planned full run (82 exercises, 20 agent tasks three times) was not done, and the cost of 3-bit against 4-bit on tasks is not measured. The harness, all tasks, the plan with its decision rule, and every problem on the way: [`agentbench/`](agentbench/) and [docs/PLAN-coding-agent.md](docs/PLAN-coding-agent.md).

### More models on the same tasks (Phase 7)

Same 13 tasks, prompts, limits and harness. The decision rule was committed before the first scored run ([DECISIONS D7.1](docs/DECISIONS.md)).

| | Solved | Finished tasks per hour | Tokens per solved task | Writing tok/s | First token, 32K prompt |
|---|---:|---:|---:|---:|---:|
| **Muse Glimmer 1.5 30B, IQ3_XXS** | **9 of 13** | **42** | **3,215** | 39 | 24.4 s |
| Qwen4-35B-A3B, 3-bit (Phase 6) | **9 of 13** | 21 | 17,528 | 104 | 32.5 s |
| gpt-oss 20B, MXFP4 | 5 of 13 | 78 | 3,454 | 87 | 7.1 s |
| Qwen3.5 9B, Q4_K_M (Phase 6) | 3 of 13 | 4 | 87,957 | 82 | 10.2 s |
| gpt-oss 20B "heretic", IQ4_NL | 2 of 13 | 41 | 11,380 | 112 | 7.4 s |
| Gemma 4 12B, Q6 | 4 of 7, stopped early | 6 | 27,029 | 45 | 37.1 s |

- **Daily driver: Glimmer.** It fits on the card with 64K of context (11.7 GiB) and leaves just over 6 GiB of RAM free.
- **It is not faster at a task both can do.** On the 7 tasks both solved, Qwen4 needed 187 s and Glimmer 294 s. Qwen4 lost its lead on four long attempts that failed, 63% of its time.
- **Tasks per hour alone misleads:** stock gpt-oss leads that column with 5 of 13 solved, because it also fails fast.
- **The exercises partly measure guessing.** Two of Glimmer's four failures pass every test once only the input or output format is changed, a format the task never shows. 11 of the 12 exercises that Glimmer and Qwen4 solved needed the retry with the test output.

Full tables, failure causes and memory: [results/phase7/table.md](results/phase7/table.md).

### Fresh tasks with the tests visible (Phase 8)

26 tasks that were in neither earlier phase, two rounds, browser and editor open. Rule fixed first: [docs/PLAN-phase8.md](docs/PLAN-phase8.md).

| | Solved, of 52 runs | Finished tasks per hour | Tokens per solved task | Tokens lost to failures |
|---|---:|---:|---:|---:|
| **Glimmer, thinking `low`** | **50** | **102** | **1,285** | 6% |
| Glimmer, thinking `medium` | 50 | 62 | 2,163 | 5% |
| Qwen4 3-bit, thinking `low` | 43 | 79 | 4,385 | 42% |

- **Glimmer on `low` stays the daily model** and leaves 8 GiB of RAM free with Chrome and VS Code open.
- **Showing the tests matters as much as the model.** With them hidden, Glimmer solved 1 of 20 exercise runs on the first try; with them shown, 18 of 20. Six of the ten hidden-test failures pass once only names, messages or the form of the input and output are changed.
- **The gap to Qwen4 is less certain than it looks.** Round 1 was 26 against 18, round 2 was 24 against 25, with the same settings.

Full tables and every failure: [results/phase8/table.md](results/phase8/table.md). Decision: [DECISIONS D8.1](docs/DECISIONS.md).

### Pictures with the same model (Phase 9)

Glimmer 1.5 with its image projector, on the same card, as a separate launch at 32K context. Rules fixed first: [docs/PLAN-phase9.md](docs/PLAN-phase9.md).

| Job | Score | Verdict |
|---|---|---|
| One document page to structured data | 162 of 162 fields and numbers over three runs | usable daily |
| Layout problems on a website | 19 of 24 planted problems found; on the live site 3 of 14 findings were real | usable with verification |
| Flooded road or not, 20 camera pictures | 4 of 10 floods found, no false alarms; the trained flood model found all 10 | not usable |

- **The picture size decides whether documents work.** At the default 1,024 tokens per picture the model misread numbers and sounded just as sure. At 2,048 it made no mistake.
- **Check what it says about contrast.** Four of its five invented findings called readable text too faint.
- **A trained flood model beats a general one** at its own job, and answers in about 0.02 s instead of 16 s.

Full results with example answers: [results/phase9/table.md](results/phase9/table.md). Launch command: [DECISIONS D9.1](docs/DECISIONS.md).

## Limitations

- One machine and one consumer GPU, under Windows; the cluster is kind on Docker Desktop, not a multi-node cluster.
- The model is small (4B, plus a 9B check); answers are fixed at 128 tokens, and prompts are short chat questions.
- The gateway's rate limit is per replica (in memory), so with 2 replicas a key gets twice the configured limit (GUIDE 5.2).
- The coding results are small: 13 tasks with one run each in Phases 6 and 7, 26 tasks with two in Phase 8. In Phase 8 Qwen4 moved from 18 to 25 between two identical rounds, and Glimmer is so close to the maximum that these tasks cannot show further gains. The exercises are public and the models may have seen them.
- The picture tests are small: 12 website views, 1 page and 20 pictures from one road camera, judged without a second person.
- The coding comparison is between whole setups. Qwen4 runs on Caldera and the others on llama.cpp, at different quantizations. The two gpt-oss files differ in quantization as well as in the removed refusals, so their gap cannot be assigned to either.
- Models with thinking levels ran on `low`. Only Glimmer was also tested on `medium`.
- Why decode steps get faster as more requests share them (GUIDE 4.5) is measured but not explained.

## Reproduce

Everything, step by step, including the commands that failed: [docs/GUIDE.md](docs/GUIDE.md). What the machine has: [docs/inventory.md](docs/inventory.md). The deployment: `deploy/` (image definitions, Kubernetes manifests, monitoring), started as in GUIDE 3.1 to 3.3 and 4.1 to 4.3. Lint, tests and the smoke test: `ruff check .`, `pytest -q`, `tools/ci-smoke.sh`.

## Sources

Checked 2026-12-18:

- [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases) (build b13468 with Windows Vulkan and ROCm 10.0 zips)
- [AMD ROCm WSL compatibility matrix](https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/compatibility/compatibilityrad/wsl/wsl_compatibility.html) and [WSL how-to](https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/install/installrad/wsl/howto_wsl.html)
- [Phoronix: AMD production ROCDXG for WSL](https://phoronix.com/news/amd-wsl-rocm-rocdxg) (2026-03-30)
- [AMD: vLLM inference and serving on ROCm](https://rocm.docs.amd.com/projects/ai-ecosystem/en/latest/inference/vllm.html) and [rocm/vllm image tags](https://hub.docker.com/r/rocm/vllm/tags)
- [Community gfx1201 vLLM image notes](https://hub.docker.com/r/stilldeadcode/vllm-radiance) (no flash-attention kernels for gfx1201)
- [Qwen/Qwen3-4B-Instruct-2507](https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507) and [Qwen/Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B)
- [rocmate gfx1201 notes](https://t0nd3.github.io/rocmate/gfx1201/)

## License

The code is MIT licensed ([LICENSE](LICENSE)). llama.cpp, ROCm and the model weights are not part of this repository and keep their own licenses.
