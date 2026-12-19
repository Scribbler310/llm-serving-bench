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

## 2026-12-18 D1.1: Serving backend (decided)

- **Options:** llama.cpp Vulkan build, llama.cpp ROCm (HIP) build. Both are b13468, measured on the same files with the same flags (results/backend/summary.md).
- **Choice:** Vulkan.
- **Why:** It generates tokens 10% faster at BF16 and 18% faster at Q4_K_M, and token generation is what users feel in chat. It also needs no extra libraries (ROCm needed 3.3 GB of AMD wheels plus a per-GPU kernel package), and on Linux it needs only `/dev/dri` in a container. ROCm's one clear win is 42% faster prompt processing at BF16, so it stays as a comparison point in the quantization sweep. ROCm is also the only route to vLLM.
