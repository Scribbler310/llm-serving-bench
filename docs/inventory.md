# Phase 0 inventory

Collected 2026-12-18 with read-only commands (see GUIDE.md, Phase 0). Nothing was installed or changed.

## System

| Item | Found |
|---|---|
| OS | Windows 11 Pro, version 10.0.26300 (build 26300), 64-bit |
| CPU | Intel Core Ultra 7 270K Plus, 24 cores / 24 threads |
| RAM | 2 x 16 GB DDR5 at 6000 MT/s (G.Skill F5-6000J3636F16G), 31.4 GB usable |
| Board | Gigabyte Z890 EAGLE WIFI7 PLUS |
| Disk | Samsung SSD 9100 PRO 2 TB (NVMe), single drive C: with 644 GB free of 1,862 GB |
| GPU 1 | AMD Radeon RX 9070 XT, 15.9 GB VRAM reported by the driver (17.1 GB in OpenCL), 32 compute units (OpenCL) |
| GPU 2 | Intel integrated graphics (CPU iGPU). Benchmarks must select the AMD card explicitly. |
| AMD driver | Adrenalin 26.11.2, driver 32.0.32029.2010 (Nov 2026) |
| gfx target | gfx1201 (RDNA4). Not read from rocminfo (not installed); inferred from the card model, which AMD's HIP SDK docs list as gfx1201. |

Your hardware description matched everything checked.

## GPU software

| Tool or API | Status |
|---|---|
| Vulkan | Works. vulkaninfo sees "AMD Radeon RX 9070 XT", Vulkan 1.4.359, AMD proprietary driver (LLPC) 26.11.2 |
| OpenCL | Works. clinfo sees the card, driver 3686.0 (PAL,LC) |
| HIP runtime | amdhip64_6.dll and amdhip64_7.dll are present in System32 (installed by the Adrenalin driver) |
| ROCm / HIP SDK | Not installed (no C:\Program Files\AMD\ROCm, no HIP_PATH, no hipcc) |
| rocminfo, rocm-smi, amd-smi | Not installed (these are Linux tools; on Windows, VRAM is read from Task Manager or performance counters) |
| Linux amdgpu driver | Not applicable: there is no Linux install, and WSL has no distributions |

## Tools

| Tool | Status |
|---|---|
| git | 2.55.0.windows.5. No user.name or user.email is configured yet. |
| Python | 3.11.9 (with httpx 0.28.1, numpy 2.4.6, huggingface_hub 2.7.0; no torch) |
| uv | Not installed |
| cmake, ninja, MSVC (cl), clang, gcc | None installed. That is fine, because llama.cpp ships prebuilt Windows binaries. |
| Docker | Docker Desktop client 29.9.3 is installed; the engine was not running |
| kubectl | v1.36.1 (bundled with Docker Desktop); no cluster contexts |
| kind, k3s, minikube, helm, k6, locust | Not installed |
| WSL | WSL 2 is the default, but no distributions are installed. A hypervisor is running. |
| Ollama | 0.40.24, models in %USERPROFILE%\.ollama\models |
| LM Studio | Not installed |
| llama.cpp, vLLM | Not installed |
| winget | Present |

## Local models

All GGUF metadata was read from the file headers with `tools/gguf_meta.py`. "Blob" means the file under `C:\Users\badit\.ollama\models\blobs\`; llama.cpp can load it by that path.

### Ollama (GGUF)

| Ollama name | Family / base | Params | Quant | File GB | Context | License | Blob (sha256 prefix) |
|---|---|---|---|---|---|---|---|
| qwen3.5:9b | Qwen3.5 9B (hybrid attention), with vision projector | 9.0B | Q4_K_M | 5.63 (+0.92 projector) | 262,144 | Apache-2.0 | 02d45dc1cf45 (projector f836f08f9211) |
| phi4-mini:3.8b | Phi-4 mini instruct | 3.8B | Q4_K_M | 2.49 | 131,072 | MIT | 3c168af1dea0 |
| qwen2.5-coder:7b | Qwen2.5 Coder 7B Instruct | 7B | Q4_K_M | 4.68 | 32,768 | Apache-2.0 | 60e05f210007 |
| ministral-3:8b | Mistral 3 8B | 8B | Q4_K_M | 6.02 | 262,144 | not in file (Apache-2.0 on Ollama's page) | 3ea32f882c99 |
| deepseek-r1:14b | DeepSeek R1 Distill Qwen 14B (Qwen2) | 14B | Q4_K_M | 8.99 | 131,072 | not in file (MIT upstream) | 6e9f90f02bb3 |
| gemma4:12b | Gemma 4 12B, vision | 12B | Q4_K_M | 7.38 (+0.18) | 262,144 | Apache-2.0 | bb722270d543 |
| gemma4:26b | Gemma 4 26B A4B (MoE, 128 experts, 8 active), vision | 26B | Q4_K_M | 17.07 (+1.19) | 262,144 | Apache-2.0 | a8bdd07a49b8 (too big for 16 GB VRAM) |
| gpt-oss:20b | gpt-oss 20B (MoE, 32 experts, 4 active) | 20B | MXFP4 (Ollama build) | 13.79 | 131,072 | not in file (Apache-2.0 upstream) | 8ecb5d4ad617 |
| gpt-oss-heretic:20b | gpt-oss 20B, refusals removed (community) | 20B | IQ4_NL | 11.82 | 131,072 | Apache-2.0 | fed72782bd0a |
| hermes4:14b | Hermes 4 14B (Qwen3 14B fine-tune) | 14B | Q6_K | 12.12 | 40,960 | Apache-2.0 | f7156c9ad8e9 |
| nouscoder:14b | NousCoder 14B (Qwen3 14B fine-tune) | 14B | Q6_K | 12.12 | 81,920 | Apache-2.0 | 919959ba34f0 |
| defiant-fable:9b | Qwen3.5 9B community merge, uncensored | 9B | Q8_0 | 10.48 (+0.92) | 262,144 | Apache-2.0 | a0ed28f9af66 |
| defiant-fable:9b-mtp | Same, with an MTP draft layer | 9B | Q8_0 | 10.74 (+0.92) | 262,144 | Apache-2.0 | 1830f3beffb4 |
| d3:4b | d3 decision model (Qwen3.5 4B fine-tune), vision | 4B | Q8_0 | 5.16 (+0.68) | 262,144 | Apache-2.0 | bea9ace37fcc |
| tev1:4b | tev1 decision model (Qwen3.5 4B fine-tune), MTP layer | 4B | Q8_0 | 4.61 | 262,144 | not in file | 50696f76ca4e |
| qwen3-embedding:0.6b | Qwen3 Embedding (not a chat model) | 0.6B | Q8_0 | 0.64 | 32,768 | Apache-2.0 | 06507c7b4268 |

### Loose GGUF files (C:\Users\badit\AI-models\gguf)

| File | What | GB |
|---|---|---|
| Qwen3.5-9B-The-Defiant-Fable-Uncnr-Heretic-NEO-MAX-Q8_0.gguf | Same weights as defiant-fable:9b | 10.48 |
| Qwen3.5-9B-The-Defiant-Fable-Uncnr-Heretic-NEO-MAX-MTP-Q8_0.gguf | Same weights as defiant-fable:9b-mtp | 10.74 |
| mmproj-F16.gguf | Qwen3.5 9B vision projector | 0.92 |

### Safetensors (C:\Users\badit\AI-models\huggingface)

None of these is a chat model that can serve as the main model for this study.

| Folder | What | GB |
|---|---|---|
| baidu__Unlimited-SVG | Text-to-SVG generator | 6.21 |
| tencent__WeMM-Video-2B | Video understanding | 6.11 |
| openai__whisper-large-v3-turbo | Speech to text | 1.51 |
| apple__DepthPro2-L | Depth estimation | 1.24 |
| google__timesfm-3.0-pytorch | Time-series forecasting | 1.23 |
| ZhengPeng7__BiRefNet | Background removal | 0.41 |
| hexgrad__Kokoro-82M | Text to speech (.pth weights) | 0.34 |

The Hugging Face cache (`%USERPROFILE%\.cache\huggingface\hub`) holds only empty folder stubs; the files are in the folders above.

## What this means for the project

- **No high-precision source for a 3B to 7B instruct model.** Every recognizable small model (phi4-mini, qwen2.5-coder, qwen3.5:9b) exists only as Q4_K_M. The Q8_0 files are niche community fine-tunes or merges. Making Q4 from Q4 or Q8 is re-quantization, and its results would not be a fair sweep. See DECISIONS.md for the proposed download.
- **Native Windows can do Phases 1 and 2** with prebuilt llama.cpp Vulkan and ROCm builds and no compilers.
- **vLLM and Kubernetes with GPU access need Linux** (WSL2 or a native install). Neither exists yet.
- **Ollama shares the GPU.** Ollama keeps models in VRAM for 5 minutes after use, so it must be idle or stopped during benchmarks.
