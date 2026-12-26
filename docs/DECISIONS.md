# Decisions log

Each entry has a date, the options considered, the choice made and the reasons. Entries marked PROPOSED wait for approval at a phase stop.

---

## 2026-12-18 D0.1: Repo location (decided)

- **Options:** the folder Claude Code was started in (`OneDrive\Desktop\AI model`), or a new folder outside OneDrive.
- **Choice:** `C:\Users\badit\projects\llm-serving-bench`.
- **Why:** The guide asks for an empty folder. The OneDrive folder is not empty, and OneDrive sync can corrupt a `.git` folder or lock files while builds run.

## 2026-12-18 D0.2: OS path (APPROVED 2026-12-18)

| Option | Phases it covers | Cost and risk |
|---|---|---|
| A. Native Windows only | 1 and 2 with llama.cpp (Vulkan and ROCm builds). No vLLM (AMD documents vLLM on Radeon for Linux only). Kubernetes through Docker Desktop, but containers there cannot see the AMD GPU. | No system changes. Phases 3 and 4 would run on CPU only, which weakens the project. |
| B. Windows for 1 and 2, then WSL2 Ubuntu for vLLM, 3 and 4 | Everything, if ROCm on WSL works | Needs a WSL distro and the ROCm WSL stack (AMD lists the RX 9070 XT for WSL with ROCm 7.2.1 through the ROCDXG path, checked 2026-12-18). In WSL the GPU appears as `/dev/dxg`, not `/dev/kfd` and `/dev/dri`, so the standard AMD Kubernetes device plugin does not apply. Pods would need the device and the `/usr/lib/wsl` libraries mounted by hand. Reversible: removing the distro undoes it. |
| C. Windows for 1 and 2, then dual-boot Ubuntu 24.04 | Everything, on the best-supported path (amdgpu driver, ROCm, `/dev/kfd`, AMD device plugin, amd-smi exporter) | Needs a new partition on the 2 TB SSD (644 GB free), a USB installer and a boot menu. That is the largest system change and the hardest to undo. |

- **Recommendation:** B, keeping C as the fallback. Phases 1 and 2 start natively on Windows right away and need no system changes. Before Phase 1's vLLM step I will ask to install Ubuntu in WSL2 and the ROCm WSL packages, showing the exact commands. If GPU access from vLLM or from a Kubernetes pod fails in WSL after a couple of documented attempts, the blocker gets recorded and we discuss C.
- **Why:** It gets results fastest with the least risk. The WSL GPU path is itself an interesting, documentable finding for an AMD consumer GPU project.

## 2026-12-18 D0.3: Inference engine (APPROVED 2026-12-18)

- **Options:** llama.cpp `llama-server` (Vulkan build, ROCm/HIP build), vLLM on ROCm, Ollama.
- **Choice:**
  1. **First:** llama.cpp `llama-server`, using the official prebuilt Windows zips. Release b13468 (published 2026-12-18, checked 2026-12-18) has both `llama-b13468-bin-win-vulkan-x64.zip` and `llama-b13468-bin-win-rocm-10.0-x64.zip`. Both run against the same GGUF with the same `-ngl` and `-fa` settings, so they can be compared with `llama-bench`. Whether the ROCm 10.0 build includes gfx1201 kernels will be checked in Phase 1.
  2. **Second:** vLLM on ROCm, inside WSL2 (D0.2), timeboxed to about 8 hours. AMD's docs list `rocm/vllm` images with RDNA-specific tags (seen 2026-12-18). The exact tag will be picked from AMD's vLLM page at that point. Community reports say flash-attention kernels have no gfx1201 code and some setups need patches, so a blocker is a real possibility.
  3. **Not Ollama.** It runs llama.cpp underneath, but it hides the server flags, and its metrics are not llama-server's Prometheus endpoint. It stays as your everyday tool and must be idle during benchmarks.
- **Why:** llama.cpp has the most mature RDNA4 support on Windows, needs no compiler here, and exposes `--metrics` and an OpenAI-compatible API.

## 2026-12-18 D0.4: Primary model (APPROVED 2026-12-18, download approved)

Requirements: open license, a family readers recognize, an instruct model, small enough that its BF16 weights plus KV cache fit in 16 GB, and a high-precision source so every quant comes from one file.

| Candidate | Verdict |
|---|---|
| phi4-mini:3.8b (MIT) | Right size and recognizable, but only Q4_K_M is on disk. There is no high-precision source. |
| qwen2.5-coder:7b (Apache-2.0) | Q4_K_M only, coder-specific, and an older generation. |
| d3:4b (Apache-2.0, Q8_0) | Q8_0 is a source, but this is a niche decision-scoring fine-tune. Re-quantizing from Q8_0 is less clean than from BF16. |
| tev1:4b (Q8_0) | No license in the file, and niche. |
| defiant-fable:9b (Q8_0) | A community uncensored merge. Its BF16 version (about 18 GB) would not fit in VRAM. |
| Safetensors on disk | None is a chat model. |
| **Download: Qwen/Qwen3-4B-Instruct-2507** | Apache-2.0. BF16 safetensors total 8.04 GB (Hugging Face API, checked 2026-12-18). A dense transformer that llama.cpp, vLLM and lm-evaluation-harness all support well. |
| Download: Qwen/Qwen3.5-4B | Apache-2.0, 9.32 GB. Newer, but it is a hybrid linear-attention model with a vision tower. Engine support on gfx1201 (especially vLLM kernels) is less proven, and its KV cache does not grow the way a normal transformer's does, which muddies the concurrency analysis. |

- **Recommendation:** download **Qwen3-4B-Instruct-2507** BF16 safetensors (8.04 GB) into `./models/` (gitignored). The download is over 5 GB, so it needs your yes. One download serves both engines: vLLM loads safetensors directly, and llama.cpp's `convert_hf_to_gguf.py` makes the BF16 GGUF that every quant comes from.
- **Memory check (to be measured in Phase 1):** Qwen3-4B has 36 layers, 8 KV heads and head size 128 (from its `config.json`, read 2026-12-18). The KV cache is therefore 2 x 36 x 8 x 128 x 2 bytes, about 147 KB per token at F16. BF16 weights take about 8 GB. That leaves room for about 32K tokens of KV cache in total (about 4.8 GB), for example 16 parallel slots of 2,048 tokens. The prompt set will be sized to fit.

## 2026-12-18 D0.5: Second, realistic-size model (APPROVED 2026-12-18)

- **Choice:** `qwen3.5:9b` Q4_K_M, the Ollama blob `sha256-02d45dc1cf45...` (5.63 GB, Apache-2.0), loaded by path and read-only.
- **Why:** It is already on disk, recognizable, and a typical size for a 16 GB card. It also contrasts a newer hybrid architecture with the dense primary model. Alternatives: `hermes4:14b` Q6_K (12.1 GB, leaves little room for KV cache) and `deepseek-r1:14b` Q4_K_M (its long reasoning output distorts latency numbers).

## 2026-12-18 D0.6: Git identity (DECIDED 2026-12-18)

- git has no `user.name` or `user.email`. Setting them globally would edit `~/.gitconfig`, which is outside this repo (rule 1). The commits will become public when pushed.
- **Options:** a repo-only identity with your GitHub noreply address (`<id>+<username>@users.noreply.github.com`), recommended for a public repo; a repo-only identity with a real email; or a global setting.
- **Choice:** a repo-only identity, `Scribbler310 <103482491+Scribbler310@users.noreply.github.com>` (GitHub noreply), set with `git config` without `--global`. Global git settings are unchanged.

## 2026-12-18 D1.1: Serving backend (SUPERSEDED by D1.2)

- **Options:** llama.cpp Vulkan build, llama.cpp ROCm (HIP) build. Both are b13468, measured on the same files with the same flags (results/backend/summary.md).
- **Choice:** Vulkan.
- **Why:** It generates tokens 10% faster at BF16 and 18% faster at Q4_K_M, and token generation is what users feel in chat. It also needs no extra libraries (ROCm needed 3.3 GB of AMD wheels plus a per-GPU kernel package), and on Linux it needs only `/dev/dri` in a container. ROCm's one clear win is 42% faster prompt processing at BF16, so it stays as a comparison point in the quantization sweep. ROCm is also the only route to vLLM.

## 2026-12-18 D1.2: Serving backend, revised (decided)

- **What changed:** D1.1 was based on `llama-bench`, which measures one request at a time. Under concurrency (`llama-batched-bench`, and the load generator on fresh servers), Vulkan's generation speed stalls between batch 3 and 8, while ROCm scales smoothly.
- **Choice:** ROCm (HIP) build for serving. Vulkan stays as a comparison point.
- **Why:** At BF16, ROCm delivers 1.9x the total throughput at 8 users (411 vs 212 tok/s) and 22% more at 16 users (676 vs 556), with lower latency at every level from 4 users up. Q4_K_M behaves the same way from 8 users (718 vs 595, 1,048 vs 877). Vulkan wins only at 1 user (10 to 17%) and at 4 users for Q4_K_M. This project is about serving many users. ROCm is also the backend that carries over to Linux and WSL for Kubernetes, where Vulkan has no native AMD driver under WSL.
- **Cost:** about 3.3 GB of AMD ROCm wheels in `.venv-rocm`, set up by `tools/rocm-env.ps1`.

## 2026-12-18 D1.3: Baseline method, one fresh server per concurrency level (decided)

- **Problem found:** on a long-running llama-server (`-np 16`, non-unified KV cache), a lower-concurrency run that follows a higher one is up to 2.2x slower (4 users: 425 tok/s fresh vs 196 after a 16-user burst). The least-recently-used slot picker spreads requests across slots 0 to 15, and each GPU step then costs about as much as all 16 slots. `--kv-unified` was worse (requests queued). Erasing slots recovered only part of the loss.
- **Options:** a fresh server per level; `-np` equal to the level; one shared server (realistic, but order-dependent).
- **Choice:** a fresh server per level, with `-np 16` kept fixed so the memory layout is identical across levels.
- **Why:** The results are reproducible and independent of run order, and they show the server at its best. The after-burst behaviour is a real production risk, so it is tested on purpose in Phase 4 (load ramps against the SLOs), where fixes such as matching `-np` to the expected load can be compared.

## 2026-12-18 D1.4: vLLM attempt deferred (decided by user)

- **Status:** skipped for now at the user's request; may be revisited after Phase 2 or alongside the WSL work in Phase 3.
- **What it would need** (AMD docs checked 2026-12-18): Ubuntu 24.04 in WSL2, ROCm 7.14 inside it (the `/dev/dxg` "ROCDXG" path is built in from ROCm 7.13; the RX 9070 XT is listed), Docker with WSL access, and the image `rocm/vllm:rocm7.14.1_rdna_ubuntu24.04_py3.14_pytorch_2.11_vllm_0.23.0`. A WSL container also needs `--device=/dev/dxg` and mounts of `libdxcore.so`, `librocdxg.so` and `dids.conf` (librocdxg README).
- **Known risks:** AMD documents vLLM for Radeon on native Linux only, not under WSL. The librocdxg README lists a WSL2 vLLM failure ("UVA is not available", vLLM PR #41496), and community reports say flash-attention kernels are missing for gfx1201.
- **Effect on the project:** llama.cpp is the only engine benchmarked for now. The README states this as a limitation.

## 2026-12-18 D2.1: Quantization set (decided)

- **Choice:** BF16 (source), F16, Q8_0, Q6_K, Q5_K_M, Q4_K_M, plus the two optional levels IQ4_XS and Q3_K_M. All made with `llama-quantize` from the BF16 GGUF into `./models/gguf/` (gitignored); the original model folders were not touched.
- **IQ4_XS without an importance matrix:** an imatrix needs a calibration run and calibration text, and choosing that text is a separate experiment. Without one, IQ4_XS is a slightly pessimistic version of itself. It still matched Q4_K_M on both quality checks, so the shortcut did not hide a result.
- **Why both F16 and BF16:** Qwen3 is trained in BF16, and some GPU kernels are faster in F16. Measuring both shows the conversion is lossless (identical perplexity) and what the speed difference is.

## 2026-12-18 D2.2: Task score method (decided)

- **Choice:** GSM8K, full test set (1,319), 5-shot, chat template with multi-turn few-shot, greedy, 512 new tokens, scored by lm-evaluation-harness 0.4.13 through `llama-server`'s `/v1/chat/completions` (model type `local-chat-completions`). Headline metric: `exact_match, flexible-extract`.
- **Why:** it tests the server as users reach it (same template, same endpoint), it needs no log-probabilities (which chat endpoints do not return), and maths answers break visibly when quantization damage piles up along a reasoning chain. flexible-extract is the headline because strict-match mostly measures whether the model copies the `####` answer format, which varies with no relation to bit width.
- **Alternatives:** MMLU or HellaSwag (need log-likelihoods, so the `/v1/completions` route with a different prompt format), or a larger suite (hours per level).

## 2026-12-18 D2.3: Default quantization for serving: Q4_K_M (decided)

- **Choice:** Q4_K_M is the default for Phases 3 to 5. Runner-up: IQ4_XS. Quality reference if memory allows: Q8_0.
- **Why:**
  - **Fastest under load:** Q4_K_M has the highest throughput at 16 users (1,061 tok/s, 1.59x BF16) and the lowest p95 latency (2.03 s for 128 tokens). The project is about serving many users, so this is the deciding metric.
  - **Quality cost too small to detect on a task:** GSM8K 89.2% vs 89.9% for BF16, inside one standard error (0.8 to 0.9 points). Perplexity is 1.7% higher, measurable but small.
  - **Memory:** 9.2 GB while serving 16 x 2,048-token slots, which leaves about 6.8 GB for longer contexts, more slots or a second model.
  - **Portable:** a K-quant runs well on every llama.cpp backend (ROCm, Vulkan, CPU), which matters for the Linux and container work in Phase 3.
- **Why not the others:**
  - IQ4_XS is 6% faster for one user and slightly better on both quality checks, but 2% slower at 16 users. It is a close second and the better pick for single-user chat.
  - Q5_K_M and Q6_K cost 6% and 8% of 16-user throughput for a perplexity gain that does not show up on GSM8K. Q6_K also has slow prompt processing on this GPU (4,902 vs 7,554 tok/s).
  - Q8_0 is indistinguishable from BF16 on quality, but 16% slower than Q4_K_M at 16 users and 1.7 GB larger.
  - Q3_K_M is the only level with a clear quality loss (+17% perplexity, -2.9 points GSM8K), and it is slower than Q4_K_M at 8 and 16 users.
- **Revisit if:** a task needs long prompts (re-check prompt throughput), or vLLM comes back (it uses different formats, such as AWQ or GPTQ, not GGUF).

## 2026-12-21 D3.1: How the GPU gets into Kubernetes (APPROVED 2026-12-21, done)

- **Found (probe, 2026-12-21):** Docker Desktop's WSL2 VM passes `/dev/dxg` into containers, including privileged ones, and `/usr/lib/wsl/lib` holds `libdxcore.so`. kind nodes are privileged containers, so a pod could reach the GPU through the same path, with no Ubuntu distro installed and no change to Windows.
- **Options:**

| Option | What runs where | Cost and risk |
|---|---|---|
| A. GPU in the cluster through `/dev/dxg` | kind cluster on Docker Desktop; llama-server (ROCm, gfx1201) in a pod that mounts `/dev/dxg`, `/usr/lib/wsl/lib` and librocdxg | Needs a ROCm image: build our own from `rocm/dev-ubuntu-24.04:10.2.0-full` (9.46 GB compressed) pinned to llama.cpp b13468, the version every benchmark used. AMD documents ROCm on Radeon under WSL, not inside Kubernetes; `rocm-smi` does not work under WSL, so GPU metrics need another route in Phase 4. |
| B. GPU outside the cluster | llama-server stays native on Windows (the measured setup); the cluster runs the gateway, Prometheus and Grafana and reaches llama-server through a selector-less Service pointing at `host.docker.internal` | Small downloads only. Works for sure, but the model server is not a Kubernetes workload, which weakens the project. |
| C. Dual-boot Ubuntu (from D0.2) | Native Linux with the AMD device plugin | Largest system change; only if A fails and B is not enough. |

- **Recommendation:** A, timeboxed: if the pod cannot run llama-server on the GPU after two documented attempts, fall back to B and record the blocker. Everything in A is removable with `kind delete cluster` and `docker rmi`.
- **Downloads and installs for A (all need approval):** the ROCm dev image above (build stage only; the runtime image keeps only the libraries llama-server needs); the librocdxg 1.2.2 packages from ROCm/librocdxg (small); the kind v0.33.0 binary into `tools/bin/` (gitignored, about 10 MB) and its node image. kubectl 1.36.1 is already installed. Nothing is installed on Windows or in a WSL distro.
- **Phase 3 steps if approved:** 3.1 llama-server in a plain container on the GPU (`rocminfo`, then a short 1/8/16-user run compared with the native numbers); 3.2 kind cluster and a GPU pod with a readiness probe on `/health`; 3.3 the FastAPI gateway (API key, rate limit, request IDs, `/metrics`) as a Deployment in front of it; 3.4 the same load runs through the gateway, to measure what containers, the WSL GPU bridge and the gateway cost against native Windows.
- **Outcome (2026-12-21):** option A worked on the first attempt. llama-server runs in a kind pod on the RX 9070 XT through `/dev/dxg` (GUIDE 3.1 and 3.2). One change from the proposal: the build image is ROCm 10.0 (8.22 GB), not 10.2, so the container matches the ROCm version of the native Windows build.

## 2026-12-21 D3.2: Where llama-server runs in Phases 4 and 5 (APPROVED 2026-12-21: option 3)

- **Finding (GUIDE 3.4):** the WSL2 GPU path costs 15% of throughput at 1 user and 32% at 16 users against native Windows (716 vs 1,061 tok/s; p95 latency 3.3 vs 2.0 s). Kubernetes and the gateway add nothing measurable on top.
- **Options:**
  1. **In the cluster** (as built): one deployment, probes and restarts by Kubernetes, the GPU server visible to Prometheus as a pod. Costs a third of peak throughput on this machine.
  2. **Native on Windows, cluster in front:** gateway, Prometheus and Grafana in the cluster; llama-server as a Windows process reached through a selector-less Service (`host.docker.internal`). Full speed, but the model server is outside Kubernetes and needs its own supervision.
  3. **Both, switchable:** the gateway's upstream is one setting, so Phase 4 can measure SLOs on both and report the gap.
- **Recommendation:** 3. Keep the in-cluster server as the main deployment (it is the point of the project) and add the native upstream as a measured alternative, so the write-up can state the cost of running on Kubernetes under WSL2 with numbers rather than claim one setup is best.

## 2026-12-21 D4.1: SLOs and how capacity is measured (decided at the start of Phase 4; open to change at the phase stop)

- **SLOs** for the benchmark's workload (chat prompts, 128-token answers, streamed), measured at the client:
  - time to first token, p95 at most **1.0 s** (the user sees the answer start within a second);
  - end-to-end latency, p95 at most **4.0 s** (about 32 tokens/s per user, faster than reading speed);
  - errors (non-200 or no content) under **1%**.
- **Capacity** = the highest arrival rate (requests per second) at which all three SLOs hold for a 90-second window, and at every lower rate. Arrivals are open-loop (Poisson, fixed rate, independent of how fast the server answers), because closed-loop users slow down when the server does and hide overload. Rates step up until two rates in a row fail.
- **Tool:** the repo's load generator, with a new open-loop driver (`bench/openloop.py --rates ...`). Not k6: k6 cannot read a streamed response chunk by chunk without the xk6-sse extension, so it cannot measure time to first token, which is the SLO users feel most.
- **Upstreams compared (D3.2):** the GPU pod in the cluster, and the native Windows llama-server through a second gateway Deployment whose upstream is `host.docker.internal`. Docker Desktop forwards that name to Windows localhost, so the native server stays bound to 127.0.0.1. Only one server holds the GPU at a time.
- **GPU metrics:** `rocm-smi` does not work under WSL, and the AMD device-metrics exporter needs `/dev/kfd`. Windows performance counters (`GPU Engine` utilization, `GPU Adapter Memory` dedicated usage) see the card whichever side uses it; a small exporter on Windows (`tools/gpu_exporter.py`, 127.0.0.1 only) serves them to Prometheus.
- **Outcome (2026-12-21, GUIDE 4.4 and 4.5):** capacity is **1 req/s** on the GPU pod and **2 req/s** on the native server; 3 req/s native passes only on a freshly started server. Latency p95 is the SLO that breaks first on both. ROCm work appears on the Windows `Compute 0` engine counter (60 to 76% busy under load), not on `3D`. The capacity rule was tightened during the phase: a rate counts only if every lower rate also passed (GUIDE T28). The SLO values themselves are unchanged and open to review.

## 2026-12-21 D4.2: llama-server flags for open-loop traffic (decided)

- **Problem (GUIDE 4.5):** on a long-running server, per-request decode speed under open-loop traffic is about half the closed-loop figure, and native latency p95 at 3 req/s sits on the 4 s line.
- **Tested:** `--no-cache-prompt` (no change beyond noise) and `--kv-unified` (15 to 30 s of queueing even at 2 req/s, as in Phase 1).
- **Decision:** keep the default flags on both upstreams. Not tested, left for later: fewer slots than 16 (fewer sequences per step but less spread), and measuring GPU clocks during partial load.

## 2026-12-21 D5.1: What CI checks, and what it cannot (decided at the start of Phase 5)

- **CI (GitHub Actions, on every push):** ruff and pytest, then a smoke test that deploys the real gateway and monitoring manifests on a fresh kind cluster with a stub model server (`deploy/ci/fake_llama.py`) and runs auth, streaming, rate-limit, open-loop and scrape checks (GUIDE 5.2).
- **Not in CI:** anything that needs the GPU. GitHub's hosted runners have none, and a self-hosted runner on this PC would run untrusted workflow code on a personal machine. The GPU image, the benchmarks and the SLO sweeps stay manual and documented (GUIDE 3.1, 4.4).
- **CD:** a version tag publishes the gateway and load generator images to the GitHub Container Registry. There is no deployment target to roll out to (the cluster is local), so "deploy" stops at published images.
- **Status:** run locally (lint, 15 tests, smoke test passed), then on GitHub after the repo was created as private on 2026-12-22 (GUIDE T34 for the one fix needed).

## 2026-12-25 D7.1: Which models can replace the 3-bit Qwen4, and how that is decided (written before the first scored run)

- **Question:** does a dense model, or an older mixture-of-experts model already on disk, beat Qwen4-35B-A3B 3-bit (Phase 6: 9 of 13 tasks, 21 finished tasks per hour) for coding on this card?
- **Candidates:**

  | Model | File | GB | Engine | Thinking | Cache |
  |---|---|---:|---|---|---|
  | Gemma 4 12B, dense | unsloth `gemma-4-12b-it-UD-Q6_K_XL.gguf` | 10.69 | llama.cpp b13468, ROCm | on (it has no levels) | 16-bit |
  | Muse Glimmer 1.5 30B, dense, text only | bartowski `Muse-Glimmer-1.5-30B-IQ3_XXS.gguf` | 11.55 | same | `low` | 16-bit |
  | gpt-oss 20B, stock | Ollama blob `8ecb5d4ad617`, MXFP4 | 13.79 | same | `low` | 8-bit |
  | gpt-oss 20B "heretic", refusals removed | Ollama blob `fed72782bd0a`, IQ4_NL | 11.82 | same | `low` | 8-bit |

- **Unchanged from Phase 6:** the 13 pilot tasks, prompts, tools, limits (30 steps, 10 minutes, 65,536 tokens), one run per task, and each publisher's sampling settings. The incumbents are not run again on the tasks. `agentbench/phase7.py` only starts the servers and calls that harness.
- **Settings chosen before the results:**
  - Models with thinking levels run on `low`, as Qwen4 did. Glimmer's own default is `xhigh` and gpt-oss's is `medium`, so both may do better with more thinking and more time.
  - Gemma runs at Q6, not Q8: Q8 at 64K spills about 0.5 GiB into normal memory and writes at 28 instead of 40 tok/s (measured with a file of zeros, so only memory and speed).
  - The gpt-oss pair uses an 8-bit cache: with 16 bits the stock model spills 1.7 GiB at 64K and writes at 39 instead of 87 tok/s. Qwen4 also uses an 8-bit cache.
  - The stock gpt-oss file has no chat template inside, so both gpt-oss models get the one shipped with llama.cpp.
  - `-ctxcp 4` for all four: llama-server keeps up to 32 copies of the sliding-window cache in normal memory. In the one-task check of Gemma its server grew to 16.9 GiB of RAM and left 0.9 GiB free, so it was stopped and the limit set. The driver now stops a run when less than 2 GiB is free. Added before the first scored run.
- **Before the pilot,** each new model does one agent task that is not among the 13 (`shop-coupon`). For Glimmer this checks an open llama.cpp report of broken tool calls (issue 35250). If the engine fails on it, the pilot waits for a decision.
- **Rule, daily driver:** a candidate replaces Qwen4 only if it finishes **at least 9 of 13** tasks, **more than 21 tasks per hour**, all 3 agent tasks, and leaves at least 6 GiB of RAM free. If several do, the one with the most finished tasks per hour.
- **Rule, hard-problem model:** a candidate is picked for occasional hard problems only if it finishes **at least 10 of 13** and at least 2 of the 4 tasks Qwen4 failed (`python/react`, `python/paasio`, `javascript/rest-api`, `javascript/zipper`). Otherwise there is no separate hard-problem model.
- **Reported separately:** wrong answers, out of time, endless replies, malformed tool calls and engine errors. An engine error counts as not finished and is not quietly rerun.
- **What this cannot show:** with 13 tasks and one run each, a lead of one or two tasks is within chance. The 4 "hard" tasks are the ones Qwen4 failed once, which favours every other model on them. Qwen4 runs on a different engine (Caldera), so this compares whole setups. The gpt-oss pair differs in quantization as well as in the removed refusals, so it tests both together.
- **Outcome (2026-12-25, [results/phase7/table.md](../results/phase7/table.md)):**
  - **Daily driver: Muse Glimmer 1.5 30B IQ3_XXS, thinking `low`.** 9 of 13 solved, 42 finished tasks per hour, 3 of 3 agent tasks, at least 6.3 GiB of RAM free. It meets every condition. Qwen4 also solved 9, at 21 per hour.
  - **Hard-problem model: none.** Nobody reached 10 of 13. Glimmer solved two of the four tasks Qwen4 failed (`react`, `zipper`) and failed two that Qwen4 solved (`alphametics`, `state-of-tic-tac-toe`). Together they solved 11, so trying the other model when the tests fail is a sensible habit, but the rule does not pick it.
  - **gpt-oss:** stock 5 of 13, heretic 2 of 13. The two files differ in the removed refusals and in the quantization (MXFP4 against IQ4_NL), so the gap cannot be put down to either one.
  - **Gemma** was stopped by the user after 7 tasks (4 solved). It had already failed an agent task by running out of steps, so it could no longer be the daily driver.
- **How firm this is:**
  - The memory margin is thin. 6.3 GiB against a limit of 6 was measured while the user was closing programs; with a browser and an editor open Glimmer may miss its own rule. Phase 8 measures that.
  - The time advantage rests on a few long tasks: on the 7 tasks both solved, Qwen4 was faster (187 against 294 s). Glimmer is ahead because it fails cheaply.
  - Two of Glimmer's four failures were format guesses, not coding errors, and most solved exercises needed the retry. Phase 8 shows the tests.
  - Phase 2 found that quality breaks at 3 bits, but on a 4B model. That may not carry over to a 30B model, and none of the four failures points clearly at the quantization.
- **Launch commands** (Windows, from the repository folder in PowerShell):

  ```powershell
  # Daily driver. rocm-env.ps1 is needed: without it llama-server runs on the CPU and says nothing.
  . .\tools\rocm-env.ps1
  .\vendor\rocm\llama-server.exe -m models\gguf\Muse-Glimmer-1.5-30B-IQ3_XXS.gguf -dev ROCm0 -ngl 99 -fa on --fit off --cache-ram 0 -ctxcp 4 -c 65536 -np 1 --jinja --host 127.0.0.1 --port 18091
  # Per request: "reasoning_effort": "low", "temperature": 1.0, "top_p": 0.95, "top_k": 64, "min_p": 0.0

  # Second opinion: Qwen4 on Caldera, port 18090 (settings in vendor\cfg-c.json)
  python vendor\serve.py cfg-c.json qwen4.log
  # Per request: "reasoning_effort": "low", "temperature": 1.0, "top_p": 0.95, "top_k": 20
  ```

## 2026-12-26 D8.1: Daily coding model after a run with visible tests (rule fixed 2026-12-25 in PLAN-phase8.md, before the results)

- **Question:** do Phase 7's pick and its `low` thinking hold on fresh tasks once the model can read the tests?
- **Results (26 tasks, two rounds, [results/phase8/table.md](../results/phase8/table.md)):** Glimmer `low` solved 50 of 52 runs at 102 finished tasks per hour, Glimmer `medium` 50 at 62, Qwen4 `low` 43 at 79.
- **Rule by rule:**
  1. **Level: `low` stays.** `medium` solved the same number (it needed 3 more tasks per round) and wrote 67% more tokens on the runs both solved.
  2. **Daily model: Glimmer `low`.** 25 against 21.5 tasks per round, a lead of 3.5 with 3 needed. It also finishes more tasks per hour. Free RAM never fell below 8.0 GiB with Chrome and VS Code open, so the memory condition that was in doubt after Phase 7 holds.
  3. **Second opinion: none.** Glimmer failed no task in both rounds, so there is nothing for Qwen4 to rescue. It solved both of its misses in the other round.
  4. **Larger Glimmer file (IQ3_M): not proposed, on a reading the rule left open.** The rule asks for at least 4 failures, more than half of them real bugs, and does not say whether the hidden-test runs count. Without them there are 2 failures and the rule does not apply. With them there are 6, of which 4 are real bugs, and it would. The runs with tests shown are used, because that is how the model will be used. On those, a larger file could win back at most 2 of 52 runs, too few to measure.
- **Format guessing:** showing the tests was worth 2 of 10 exercises for each model, and moved Glimmer from 1 to 18 first-try solutions in 20 runs. Six of the ten hidden-test failures were format guesses, proven by patches.
- **How firm this is:**
  - The lead over Qwen4 comes from round 1 (26 against 18). In round 2 Qwen4 solved 25 and Glimmer 24. The settings were identical, so this is sampling variation, and two rounds do not measure it well.
  - Glimmer is at the ceiling. These tasks can no longer show whether `medium` or a larger file helps; that needs harder tasks.
  - The agent tasks and the failure labels come from this project's own author and agent.
- **Launch command:** unchanged from D7.1, with `"reasoning_effort": "low"`.

## 2026-12-26 D9.1: Pictures with the daily model (rules fixed in PLAN-phase9.md before the scored runs)

- **Question:** is Glimmer 1.5 with its image projector good enough for website checks, documents and road pictures?
- **Results ([results/phase9/table.md](../results/phase9/table.md)) against the rules:**
  - **Documents: usable daily,** at 2,048 tokens per picture. 162 of 162 fields and numbers over three runs, nothing invented. At the default 1,024 it misreads numbers, so the flag matters more than anything else here.
  - **Website checks: usable with verification.** It found 19 of 24 planted problems (79%), but only 3 of its 14 findings on the live site were real. Check every contrast complaint with a tool, and do not rely on it for small shifts on wide screens.
  - **Road pictures: not usable.** 4 of 10 floods. The trained flood model stays.
  - **Floor plans:** not tested, no plans available.
- **Engine:** b13718 in its own folder. b13468 does not know the 1.5 projector. The text setup keeps b13468, its port and its settings.
- **Projector file:** unsloth's Q8_0. bartowski's file has 1.5 in its name but is marked as the 1.0 type.
- **CPU or card:** the scored runs used the CPU, by the rule agreed before (a spill means CPU). Measured afterwards, the card is faster (48 against 64 s per page) and leaves more RAM free (6.4 against 5.7 GiB), although 0.8 to 1.0 GiB sits in shared memory. **The launch command uses the card.** This departs from the agreed rule, on evidence from the document test and the speed checks. If the PC gets slow, add `--no-mmproj-offload`.
- **Context:** 32K. With 64K the card would need about 0.4 GiB more, and it is already full.
- **Launch command (PowerShell, from the repo folder).** Stop the text server first; both do not fit on the card.

  ```powershell
  . .\tools\rocm-env.ps1
  .\vendor\rocm-vision\llama-server.exe -m models\gguf\Muse-Glimmer-1.5-30B-IQ3_XXS.gguf --mmproj models\gguf\mmproj-Muse-Glimmer-1.5-30B-Q8_0.gguf --image-max-tokens 2048 -dev ROCm0 -ngl 99 -fa on --fit off --cache-ram 0 -ctxcp 4 -c 32768 -np 1 --jinja --host 127.0.0.1 --port 18092 --alias glimmer-vision --reasoning-effort low --temp 1.0 --top-p 0.95 --top-k 64 --min-p 0.0
  # Then open http://127.0.0.1:18092 and drop a picture into the chat.
  ```
