# GUIDE: LLM serving and benchmarking on a consumer AMD GPU

A lab notebook. Every step lists what was done and why, the exact commands (failed ones included), the files touched, how to verify it, and new concepts. Follow it top to bottom to redo the project by hand.

## Contents

- [Prerequisites](#prerequisites)
- [Phase 0: Discover](#phase-0-discover)
  - [0.1 Create the repo](#01-create-the-repo)
  - [0.2 System and GPU inventory](#02-system-and-gpu-inventory)
  - [0.3 Tool inventory](#03-tool-inventory)
  - [0.4 Model inventory](#04-model-inventory)
  - [0.5 Check current engine and model availability](#05-check-current-engine-and-model-availability)
- [Phase 1: Serve and baseline](#phase-1-serve-and-baseline)
  - [1.1 Get llama.cpp (Vulkan and ROCm builds)](#11-get-llamacpp-vulkan-and-rocm-builds)
  - [1.2 Convert the model to a BF16 GGUF](#12-convert-the-model-to-a-bf16-gguf)
  - [1.3 Compare the Vulkan and ROCm backends](#13-compare-the-vulkan-and-rocm-backends)
  - [1.4 Run llama-server and confirm the GPU is used](#14-run-llama-server-and-confirm-the-gpu-is-used)
  - [1.5 The load generator, and a surprise at 4 to 8 users](#15-the-load-generator-and-a-surprise-at-4-to-8-users)
  - [1.6 Baseline results](#16-baseline-results)
  - [1.7 vLLM (deferred)](#17-vllm-deferred)
- [Phase 2: Quantization sweep](#phase-2-quantization-sweep)
  - [2.1 Make every quant from the BF16 source](#21-make-every-quant-from-the-bf16-source)
  - [2.2 Perplexity on WikiText-2](#22-perplexity-on-wikitext-2)
  - [2.3 GSM8K task score with lm-evaluation-harness](#23-gsm8k-task-score-with-lm-evaluation-harness)
  - [2.4 Speed of every quant: llama-bench and 1 to 16 users](#24-speed-of-every-quant-llama-bench-and-1-to-16-users)
  - [2.5 The trade-off, and the default quant](#25-the-trade-off-and-the-default-quant)
  - [2.6 A realistic-size data point: Qwen3.5 9B](#26-a-realistic-size-data-point-qwen35-9b)
- [Phase 3: Kubernetes](#phase-3-kubernetes)
  - [3.1 llama-server in a container, on the GPU through /dev/dxg](#31-llama-server-in-a-container-on-the-gpu-through-devdxg)
  - [3.2 A kind cluster with a GPU pod](#32-a-kind-cluster-with-a-gpu-pod)
  - [3.3 The gateway](#33-the-gateway)
  - [3.4 What Kubernetes and the gateway cost](#34-what-kubernetes-and-the-gateway-cost)
- [Phase 4: Observability and load](#phase-4-observability-and-load)
  - [4.1 GPU metrics from Windows performance counters](#41-gpu-metrics-from-windows-performance-counters)
  - [4.2 Prometheus and Grafana in the cluster](#42-prometheus-and-grafana-in-the-cluster)
  - [4.3 The second upstream and the open-loop load generator](#43-the-second-upstream-and-the-open-loop-load-generator)
  - [4.4 Capacity against the SLOs](#44-capacity-against-the-slos)
  - [4.5 Why 3 req/s fails: two server flags and three reruns](#45-why-3-reqs-fails-two-server-flags-and-three-reruns)
- [Phase 5: CI/CD and write-up](#phase-5-cicd-and-write-up)
  - [5.1 Lint and unit tests](#51-lint-and-unit-tests)
  - [5.2 Smoke test on a throwaway cluster](#52-smoke-test-on-a-throwaway-cluster)
  - [5.3 The workflows](#53-the-workflows)
- [Troubleshooting](#troubleshooting)

## Prerequisites

As found on this machine (details in [inventory.md](inventory.md)):

- Windows 11 Pro (build 26300), AMD Radeon RX 9070 XT (16 GB, gfx1201) with Adrenalin driver 26.11.2, 32 GB RAM, about 650 GB free disk.
- git, Python 3.11, and curl (comes with Git for Windows).
- Commands are shown for **Windows PowerShell 5.1** unless marked **Git Bash**.

Later phases add more prerequisites (llama.cpp builds, WSL2 Ubuntu, ROCm), and each is recorded at the step where it is installed.

---

## Phase 0: Discover

Goal: find out what the machine and the local model collection can support, without installing anything, then propose an engine, a model and an OS path ([DECISIONS.md](DECISIONS.md)).

### 0.1 Create the repo

**What and why.** This makes an empty git repo outside OneDrive, because OneDrive sync and `.git` folders do not mix well. The `.gitignore` is written before anything else, so model weights and secrets can never be committed by accident.

**Commands** (PowerShell, any directory):

```powershell
git config --global user.name      # empty: no identity configured yet (see DECISIONS D0.6)
New-Item -ItemType Directory -Path C:\Users\badit\projects\llm-serving-bench
Set-Location C:\Users\badit\projects\llm-serving-bench
git init -b main
```

**Files.**

- `.gitignore`: ignores `models/`, `*.gguf`, `*.safetensors` and other weight formats, `vendor/` (downloaded engine builds), `results/raw/`, logs, `.env` and token files, and Python caches.

**Verify.** `git status` should report `On branch main` and `No commits yet`. Then `git check-ignore -v models/x.gguf` should print the `.gitignore` line that matches.

### 0.2 System and GPU inventory

**What and why.** This records the OS, CPU, RAM, disk and GPU, and asks each GPU API (Vulkan, OpenCL, HIP) whether it sees the card. On AMD, *which* API works decides which llama.cpp build you can use.

**Commands** (PowerShell):

```powershell
$os = Get-CimInstance Win32_OperatingSystem; $cpu = Get-CimInstance Win32_Processor; $cs = Get-CimInstance Win32_ComputerSystem
"OS: $($os.Caption) $($os.Version) build $($os.BuildNumber)"
"CPU: $($cpu.Name) cores=$($cpu.NumberOfCores) threads=$($cpu.NumberOfLogicalProcessors)"
"RAM: {0:N1} GB" -f ($cs.TotalPhysicalMemory/1GB)
Get-CimInstance Win32_PhysicalMemory | ForEach-Object { "{0} GB @ {1} MT/s {2}" -f ($_.Capacity/1GB), $_.ConfiguredClockSpeed, $_.PartNumber }
Get-CimInstance Win32_BaseBoard | Select-Object Manufacturer, Product
Get-CimInstance Win32_VideoController | Select-Object Name, DriverVersion, DriverDate
# Win32_VideoController caps VRAM at 4 GB, so read the real size from the driver's registry key:
Get-ItemProperty 'HKLM:\SYSTEM\ControlSet001\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}\0*' |
  Where-Object DriverDesc -match Radeon |
  ForEach-Object { "{0:N1} GB, Adrenalin {1}" -f ($_.'HardwareInformation.qwMemorySize'/1GB), $_.RadeonSoftwareVersion }
Get-PhysicalDisk | Select-Object FriendlyName, Size, MediaType, BusType
Get-PSDrive -PSProvider FileSystem
vulkaninfo --summary          # deviceName, apiVersion, driverName for each GPU
clinfo                        # OpenCL platforms and devices
Get-ChildItem C:\Windows\System32\amdhip64*.dll   # the HIP runtime the driver installs
```

Result summary: Vulkan 1.4 and OpenCL both see the RX 9070 XT. The HIP runtime DLLs (`amdhip64_6.dll`, `amdhip64_7.dll`) are present, but the ROCm/HIP SDK, `rocminfo` and `amd-smi` are not installed. There is also an Intel iGPU, which shows up as a second Vulkan device.

**Verify.** `vulkaninfo --summary` should list `deviceName = AMD Radeon RX 9070 XT` with `driverName = AMD proprietary driver`.

**Concepts.**

- **gfx target:** AMD's name for a GPU instruction set. The RX 9070 XT is gfx1201 (RDNA4). ROCm and HIP software must be compiled for that exact target, or it falls back to something slower or refuses to run. That is why RDNA4 support differs from release to release.
- **Vulkan vs ROCm/HIP:** two ways to run GPU code on AMD. Vulkan is a graphics-and-compute API that every driver ships, so llama.cpp's Vulkan build needs nothing extra. HIP is AMD's CUDA-like API (part of ROCm). It can be faster, but it needs libraries built for your gfx target. vLLM needs ROCm.

### 0.3 Tool inventory

**What and why.** This checks which build, container and cluster tools already exist, so later phases know what has to be installed (with your approval).

**Commands** (PowerShell):

```powershell
foreach ($t in 'git','python','uv','cmake','ninja','cl','clang','gcc','docker','podman','kubectl','kind','k3s','minikube','helm','ollama','lms','llama-server','vulkaninfo','clinfo','rocminfo','amd-smi','rocm-smi','hipcc','wsl','winget','k6','locust') {
  $c = Get-Command $t -ErrorAction SilentlyContinue; if ($c) { "$t -> $($c.Source)" } else { "$t -> (none)" } }
git --version; python --version; ollama --version
wsl --status; wsl -l -v
docker version            # FAILED (expected): "failed to connect to the docker API at npipe:////./pipe/dockerDesktopLinuxEngine" because Docker Desktop is not running
kubectl version --client; kubectl config get-contexts
python -m pip list | Select-String 'torch|vllm|httpx|aiohttp|fastapi|numpy|pandas|matplotlib|lm.eval|huggingface'
```

Result summary: git, Python 3.11, Docker Desktop (client only, not running), kubectl, Ollama 0.40.24 and winget are present. There are no compilers, no uv, helm, kind or k3s, and WSL has no distributions.

**Verify.** Re-run the `foreach` loop. Its output should match the Tools table in inventory.md.

### 0.4 Model inventory

**What and why.** This lists every local model with its family, size, quantization, context length and license, read from the GGUF file headers themselves rather than from model names. Ollama stores models as content-addressed GGUF "blobs", so each Ollama name is mapped to its blob path, which llama.cpp can load directly.

**Commands** (PowerShell, repo root):

```powershell
ollama list
powershell -ExecutionPolicy Bypass -File tools/ollama-blobs.ps1      # Ollama name -> blob path -> metadata (JSON lines)
python -I tools/gguf_meta.py (Get-ChildItem C:\Users\badit\AI-models\gguf\*.gguf).FullName    # loose GGUF files
Get-ChildItem C:\Users\badit -Recurse -File -Include *.gguf,*.safetensors -ErrorAction SilentlyContinue |
  Where-Object { $_.FullName -notmatch '\\AppData\\|\\\.ollama\\' } |
  ForEach-Object { "{0:N2} GB  {1}" -f ($_.Length/1GB), $_.FullName }
Get-ChildItem $env:USERPROFILE\.cache\huggingface\hub
```

Note: models pulled from the Ollama registry have manifest files under `.ollama\models\manifests`. Models you built yourself with `ollama create` did not appear there in this Ollama version, so the script reads their blob path from the `FROM` lines of `ollama show <name> --modelfile`.

**Files.**

- `tools/gguf_meta.py`: a read-only GGUF header parser (standard library only). It prints architecture, name, size label, license, file type (the quant), context length, layer count, MoE expert counts and base models.
- `tools/ollama-blobs.ps1`: maps Ollama models to their blobs, then calls `gguf_meta.py` on them.
- `docs/inventory.md`: the results.

**Verify.** `python -I tools/gguf_meta.py <any blob path>` should print one JSON line, for example `"arch": "qwen35", "file_type": "Q4_K_M", "ctx": 262144` for qwen3.5:9b.

**Concepts.**

- **GGUF:** llama.cpp's single-file model format. It holds the weights plus a metadata header (architecture, tokenizer, chat template, quant type), which is how `gguf_meta.py` reads model facts without loading the model.
- **Quant types:** names for how weights are compressed. F16 and BF16 use 16 bits per weight (no compression). Q8_0 uses about 8.5 bits. The K-quants (Q6_K, Q5_K_M, Q4_K_M) use about 6.6, 5.7 and 4.8 bits, with smarter block-wise scaling. IQ types (IQ4_NL, IQ4_XS) use lookup tables tuned with an importance matrix. Fewer bits mean a smaller file, more speed, and some quality loss. Measuring that loss is Phase 2.
- **Why a high-precision source matters:** quantizing Q4 to Q3, or Q8 to Q4, stacks rounding errors (re-quantization). A fair sweep makes every level from the same BF16 or F16 file.

### 0.5 Check current engine and model availability

**What and why.** Rule 8: RDNA4 support changes monthly, so current sources were checked before proposing anything. Dates are next to each fact in DECISIONS.md.

**Commands** (Git Bash, any directory):

```bash
# Model sizes and licenses from the public Hugging Face API
for r in Qwen/Qwen3-4B-Instruct-2507 Qwen/Qwen3.5-4B; do
  curl -s "https://huggingface.co/api/models/$r?blobs=true" | python -I -c "import sys,json; d=json.load(sys.stdin); s=[x for x in d['siblings'] if x['rfilename'].endswith('.safetensors')]; print('$r', [t for t in d['tags'] if t.startswith('license')], round(sum(x.get('size',0) for x in s)/1e9,2), 'GB')"
done
curl -sL https://huggingface.co/Qwen/Qwen3-4B-Instruct-2507/resolve/main/config.json   # layers, KV heads, head_dim

# llama.cpp prebuilt Windows binaries. "releases/latest" points at a source-only tag (v1.2.0),
# so list recent build releases instead:
curl -s "https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=8" | python -I -c "import sys,json; [print(d['tag_name'], d['published_at'][:10], [a['name'] for a in d['assets'] if 'win' in a['name']]) for d in json.load(sys.stdin)]"
```

Web pages read (2026-12-18): AMD's ROCm WSL compatibility matrix (lists the RX 9070 XT with ROCm 7.2.1 via ROCDXG), AMD's vLLM on ROCm docs (`rocm/vllm` images with RDNA tags), and community gfx1201 vLLM reports (no flash-attention kernels for gfx1201; patches sometimes needed). Links are in README.md, under Sources.

Result summary: release b13468 ships `win-vulkan-x64` and `win-rocm-10.0-x64` zips. Qwen3-4B-Instruct-2507 is Apache-2.0, 8.04 GB in BF16, with 36 layers, 8 KV heads and head_dim 128.

**Verify.** Re-run the curl commands. Build numbers will have moved on, which is expected; pick the newest and note its date.

**Concepts.**

- **KV cache:** while generating, the model stores each past token's attention keys and values, so it does not recompute them. Its size grows with (tokens in context) x (number of parallel requests). On a 16 GB card it competes with the weights for VRAM, which is why the D0.4 memory check matters and why concurrency is limited.

---

**Phase 0 stop.** Approved 2026-12-18: D0.2 to D0.5 as proposed, the Qwen3-4B download, and a GitHub noreply identity (D0.6).

### 0.6 Git identity and first commits

**What and why.** Commits need an author. A GitHub noreply address keeps your real email out of a public history. It is set for this repo only (no `--global`), so other repos are unaffected.

**Commands** (PowerShell, repo root):

```powershell
gh api user --jq .login     # Scribbler310
gh api user --jq .id        # 103482491
git config user.name "Scribbler310"
git config user.email "103482491+Scribbler310@users.noreply.github.com"
git add .gitignore; git commit -m "Step 0.1: repo skeleton and .gitignore"
git add -A; git commit -m "Phase 0: inventory, model and engine decisions, guide"
```

**Verify.** `git log --format='%an <%ae> %s'` should show the noreply address on every commit. `git config --global user.email` should still print nothing.

### 0.7 Download the primary model

**What and why.** This fetches the full-precision (BF16) source for every quantization in the study (DECISIONS D0.4). It goes into `models/`, which is gitignored, so the weights never enter git.

**Commands** (Git Bash, repo root). This uses `huggingface_hub`, which was already installed for the user. `python -I` stops Python from loading stray modules from the current folder.

```bash
mkdir -p models/Qwen3-4B-Instruct-2507
python -I -c "
from huggingface_hub import snapshot_download
p = snapshot_download('Qwen/Qwen3-4B-Instruct-2507', local_dir=r'C:/Users/badit/projects/llm-serving-bench/models/Qwen3-4B-Instruct-2507')
print('done', p)
"
```

It took about 2 minutes on this connection.

**Files.** `models/Qwen3-4B-Instruct-2507/` holds 3 safetensors shards (3,775 + 3,803 + 96 MiB, 7.6 GiB = 8.04 GB in total), plus `config.json`, the tokenizer files and the LICENSE (Apache-2.0).

**Verify.** `du -sh models/Qwen3-4B-Instruct-2507` should print about `7.6G`, and `git status` should show nothing from `models/`.


---

## Phase 1: Serve and baseline

Goal: run the model on the GPU with llama.cpp, compare the Vulkan and ROCm backends, build a load generator, and measure a baseline. Then try vLLM.

### 1.1 Get llama.cpp (Vulkan and ROCm builds)

**What and why.** llama.cpp publishes prebuilt Windows zips for each backend, so no compiler is needed. Both GPU builds are downloaded so the backends can be compared on identical settings. The source archive of the same build supplies `convert_hf_to_gguf.py`.

**Commands** (Git Bash, repo root). Build b13468 was the newest when checked on 2026-12-18.

```bash
mkdir -p vendor && cd vendor
T=b13468
for z in vulkan-x64 rocm-10.0-x64; do
  curl -sL -o llama-$T-bin-win-$z.zip "https://github.com/ggml-org/llama.cpp/releases/download/$T/llama-$T-bin-win-$z.zip"
done
curl -sL -o llama.cpp-$T-src.tar.gz "https://github.com/ggml-org/llama.cpp/archive/refs/tags/$T.tar.gz"
# compare against the digests GitHub lists for the release assets
curl -s "https://api.github.com/repos/ggml-org/llama.cpp/releases/tags/$T" | python -I -c "import sys,json; [print(a['name'], a.get('digest')) for a in json.load(sys.stdin)['assets'] if 'win-vulkan-x64' in a['name'] or 'win-rocm' in a['name']]"
sha256sum *.zip
mkdir -p vulkan rocm src
unzip -q -o llama-$T-bin-win-vulkan-x64.zip -d vulkan
unzip -q -o llama-$T-bin-win-rocm-10.0-x64.zip -d rocm
tar -xzf llama.cpp-$T-src.tar.gz -C src --strip-components=1
```

Checksums: Vulkan `c735ad82...50d3`, ROCm `473f71d2...54af`. Both matched GitHub's digests.

```powershell
# PowerShell, repo root
.\vendor\vulkan\llama-server.exe --list-devices
#   Vulkan0: AMD Radeon RX 9070 XT (16304 MiB, 15419 MiB free)
#   Vulkan1: Intel(R) Graphics (18308 MiB, 17540 MiB free)
.\vendor\rocm\llama-server.exe --list-devices
#   FAILED: "Available devices: (none)"
```

**Fixing the ROCm build.** `ggml-hip.dll` failed to load with Windows error 126 (a dependency is missing). Scanning the DLL for imported names showed it needs `hipblas.dll`, which the zip does not include. llama.cpp's own release workflow (`vendor/src/.github/workflows/release.yml`, the "Bundle HIP runtime DLLs" step) explains why: the zip bundles only `amdhip64_7.dll`, `rocm_kpack.dll` and `amd_comgr.dll`, and expects rocBLAS and hipBLAS to come from AMD's ROCm Python wheels on PATH. The same file lists the GPU targets compiled in, and gfx1201 is one of them. The wheels go into a repo venv, so nothing is installed system-wide.

```bash
# Git Bash, repo root (2.8 GB)
python -m venv .venv-rocm
.venv-rocm/Scripts/python.exe -m pip install --upgrade pip
.venv-rocm/Scripts/python.exe -m pip install --index-url https://stable.repo.amd.com/rocm/whl-next/ "rocm[libraries]==10.0.0"
.venv-rocm/Scripts/rocm-sdk path --bin
#   FAILED (harmless): "Could not load the rocm[devel] package". The libraries installed fine;
#   only this path helper needs the large devel package. The DLLs are found directly instead:
find .venv-rocm/Lib/site-packages -iname 'hipblas.dll' -o -iname 'rocblas.dll'
#   .venv-rocm/Lib/site-packages/_rocm_sdk_libraries/bin/hipblas.dll (and rocblas.dll)
```

```powershell
. .\tools\rocm-env.ps1
.\vendor\rocm\llama-server.exe --list-devices
#   ROCm0: AMD Radeon RX 9070 XT (16304 MiB, 16152 MiB free)
```

**Files.**

- `vendor/` (gitignored): zips, the extracted `vulkan/`, `rocm/` and `src/` folders.
- `.venv-rocm/` (gitignored): AMD ROCm 10.0.0 runtime libraries (`rocm-sdk-core`, `rocm-sdk-libraries`).
- `tools/rocm-env.ps1`: dot-source it in PowerShell to put the ROCm library folders first on PATH for that session only.

**Verify.** Both `--list-devices` commands should list the RX 9070 XT. For ROCm, run `tools/rocm-env.ps1` in the same PowerShell window first.

**Concepts.**

- **Backend:** the part of llama.cpp that runs the math on a device (CPU, Vulkan, HIP/ROCm, CUDA). The model file and server stay the same; only the backend DLL changes.
- **rocBLAS / hipBLAS:** AMD's libraries of fast matrix-multiply kernels (the equivalent of cuBLAS). llama.cpp's HIP backend uses them for large matrix multiplies, especially while processing the prompt.

### 1.2 Convert the model to a BF16 GGUF

**What and why.** llama.cpp reads only GGUF, so the downloaded safetensors are converted once, at full precision (BF16, no quality loss). Every quant in Phase 2 is made from this single file.

**Commands** (Git Bash, repo root):

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install --upgrade pip
.venv/Scripts/python.exe -m pip install -r vendor/src/requirements/requirements-convert_hf_to_gguf.txt   # torch 2.11.0+cpu, transformers 4.57.6, numpy 2.2.6
.venv/Scripts/python.exe -m pip install ./vendor/src/gguf-py
mkdir -p models/gguf
.venv/Scripts/python.exe -I vendor/src/convert_hf_to_gguf.py models/Qwen3-4B-Instruct-2507 --outtype bf16 --outfile models/gguf/qwen3-4b-instruct-2507-BF16.gguf
#   FAILED: "ModuleNotFoundError: No module named 'conversion'". The -I flag removes the
#   script's own folder from Python's search path, and the script imports a package next to it.
.venv/Scripts/python.exe vendor/src/convert_hf_to_gguf.py models/Qwen3-4B-Instruct-2507 --outtype bf16 --outfile models/gguf/qwen3-4b-instruct-2507-BF16.gguf
#   "Model successfully exported", 398 tensors, 8.05 GB, about 37 s
```

**Files.**

- `.venv/` (gitignored): the Python environment for the conversion and benchmark tools.
- `models/gguf/qwen3-4b-instruct-2507-BF16.gguf` (gitignored): the BF16 source GGUF.

**Verify.** `.venv/Scripts/python.exe -I tools/gguf_meta.py models/gguf/qwen3-4b-instruct-2507-BF16.gguf` should show `"arch": "qwen3"`, `"file_type": "BF16"`, `"layers": 36`, `"license": "apache-2.0"`.

**Concepts.**

- **BF16 vs F16:** both are 16-bit floats. BF16 keeps FP32's range but has less precision, and it is the format Qwen trained and published in. Converting BF16 to F16 can clip very large values, so the source stays BF16.

### 1.3 Compare the Vulkan and ROCm backends

**What and why.** This runs both llama.cpp backends on the same files with the same flags, so the only variable is the backend. The result decides which backend the server uses for the rest of the project. One quick Q4_K_M quant is made now so there are two data points: full precision and heavily compressed.

**Commands** (PowerShell, repo root):

```powershell
ollama ps     # must be empty: Ollama would otherwise hold VRAM
.\vendor\vulkan\llama-quantize.exe models\gguf\qwen3-4b-instruct-2507-BF16.gguf models\gguf\qwen3-4b-instruct-2507-Q4_K_M.gguf Q4_K_M   # 14 s, 2.50 GB
powershell -ExecutionPolicy Bypass -File tools/backend-compare.ps1
#   FAILED for ROCm BF16: "rocBLAS error: Cannot read ...\rocblas\library\TensileLibrary.dat ... for GPU arch : gfx1201"
#   rocm[libraries] ships the libraries without GPU-specific kernels. AMD splits those into
#   per-GPU packages, so install the one for this card:
.\.venv-rocm\Scripts\python.exe -m pip install --index-url https://stable.repo.amd.com/rocm/whl-next/ "rocm-sdk-device-gfx1201==10.0.0"   # +0.5 GB
# then re-run both ROCm measurements (Q4_K_M had run without rocBLAS kernels, so it was redone for fairness):
. .\tools\rocm-env.ps1
.\vendor\rocm\llama-bench.exe -m models\gguf\qwen3-4b-instruct-2507-BF16.gguf -dev ROCm0 -ngl 99 -fa 1 -p 512 -n 128 -r 5 -o json | Out-File -Encoding utf8 results\backend\rocm-BF16.json
.\vendor\rocm\llama-bench.exe -m models\gguf\qwen3-4b-instruct-2507-Q4_K_M.gguf -dev ROCm0 -ngl 99 -fa 1 -p 512 -n 128 -r 5 -o json | Out-File -Encoding utf8 results\backend\rocm-Q4_K_M.json
```

**Files.**

- `tools/backend-compare.ps1`: runs `llama-bench` for each backend and quant with identical flags, saving JSON.
- `results/backend/*.json`: raw `llama-bench` output, including build commit, flags and GPU name.
- `results/backend/summary.md`: the table below, plus a bandwidth sanity check.

**Result.**

| Quant | Backend | Prompt pp512 (tok/s) | Generation tg128 (tok/s) |
|---|---|---|---|
| BF16 | Vulkan | 7,085 | **73.6** |
| BF16 | ROCm | **10,086** | 66.7 |
| Q4_K_M | Vulkan | **8,150** | **197.6** |
| Q4_K_M | ROCm | 7,561 | 167.8 |

Decision D1.1 (DECISIONS.md): **Vulkan is the serving backend.** ROCm stays as a comparison point. *Update: D1.2 reversed this after the concurrency tests in step 1.5. llama-bench measures one request at a time, and serving many users behaves differently.*

**Verify.** Re-run `tools/backend-compare.ps1`. The numbers should land within a few percent of the table, unless the driver or the build changed.

**Concepts.**

- **pp vs tg:** `pp512` is prompt processing, reading 512 input tokens in one batch. It is compute-bound and drives *time to first token*. `tg128` is token generation, producing 128 tokens one at a time. Each token reads every weight once, so it is memory-bandwidth-bound and drives *how fast text streams*. Chat feels fast when tg is high. Long prompts (documents, RAG) feel fast when pp is high.
- **`-ngl 99`:** offload up to 99 layers (all of them) to the GPU. **`-fa 1`:** flash attention, a fused attention kernel that saves memory and time.
- **Why quantization speeds up generation:** fewer bytes per weight means fewer bytes to read per token. Q4_K_M is 3.2x smaller than BF16 and 2.7x faster at generation here.

### 1.4 Run llama-server and confirm the GPU is used

**What and why.** This starts the OpenAI-compatible server the way it will be benchmarked: 16 parallel slots of 2,048 tokens each, Prometheus metrics on, bound to localhost only. Then it proves from the log and from Windows counters that the model is really on the GPU.

**Commands** (Git Bash, repo root):

```bash
vendor/vulkan/llama-server.exe -m models/gguf/qwen3-4b-instruct-2507-BF16.gguf -dev Vulkan0 -ngl 99 -fa on \
  -c 32768 -np 16 --metrics --host 127.0.0.1 --port 8080 -lv 4 > results/raw/server-bf16.log 2>&1
```

The first start ran without `-lv 4`. The default log level does not print the offload lines, so the server was restarted with verbose logging.

```powershell
# PowerShell, while the server runs
Invoke-RestMethod http://127.0.0.1:8080/health                     # status: ok
Select-String -Path results\raw\server-bf16.log -Pattern 'offload|buffer size|KV|flash_attn|using device'
(Get-Counter '\GPU Adapter Memory(*)\Dedicated Usage').CounterSamples | Where-Object CookedValue -gt 1e8
$b = @{ messages=@(@{role='user';content='In one sentence, what is a KV cache?'}); max_tokens=60; temperature=0 } | ConvertTo-Json -Depth 4
Invoke-RestMethod http://127.0.0.1:8080/v1/chat/completions -Method Post -ContentType 'application/json' -Body $b
(Invoke-WebRequest http://127.0.0.1:8080/metrics -UseBasicParsing).Content
```

Key log lines:

```text
llama_prepare_model_devices: using device Vulkan0 (AMD Radeon RX 9070 XT) - 15408 MiB free
load_tensors: offloaded 37/37 layers to GPU
load_tensors:      Vulkan0 model buffer size =  7672.62 MiB
llama_context: flash_attn            = enabled
llama_kv_cache: size = 4608.00 MiB (  2048 cells,  36 layers, 16/16 seqs), K (f16): 2304.00 MiB, V (f16): 2304.00 MiB
```

The KV cache is **4,608 MiB, exactly as predicted in DECISIONS D0.4** (147,456 bytes per token x 32,768 tokens). Windows reported 14.5 GB of dedicated GPU memory in use, which includes the desktop's own share.

**Verify.** `/health` returns `ok`, the log says `offloaded 37/37 layers to GPU`, and `/metrics` lists counters such as `llamacpp:tokens_predicted_total`.

**Concepts.**

- **Slots (`-np`):** llama-server's parallel request lanes. Each slot gets `c / np` tokens of context (here 32,768 / 16 = 2,048). **Continuous batching** (on by default) packs one token from every active slot into a single GPU step, so the weights are read once per step for all users. That is why total throughput grows with users.
- **Prometheus metrics endpoint:** `/metrics` returns plain-text counters and gauges. Prometheus scrapes it periodically in Phase 4.

### 1.5 The load generator, and a surprise at 4 to 8 users

**What and why.** `bench/loadgen.py` simulates C users, each sending a request, waiting for the full streamed answer, then sending the next (a *closed loop*). Every request streams, so the time to the first token can be measured. Output length is pinned (`max_tokens=128` and `ignore_eos`), so every request does the same amount of work and runs are comparable.

**Commands** (Git Bash, repo root):

```bash
.venv/Scripts/python.exe -m pip install httpx
.venv/Scripts/python.exe -I bench/make_prompts.py          # writes bench/prompts/v1.jsonl (64 prompts, seed 20261218)
.venv/Scripts/python.exe -I bench/loadgen.py --label vulkan-bf16 --server-flags "<server command>"
```

**What went wrong, and how it was found.** The first sweeps on one long-running server gave numbers that made no sense. Four users got barely more total throughput than one, and 8 users got less per request than 16:

```text
first sweep, one server (warmup: 2 single requests)
c=  1  TTFT p50     33 ms  total    71 tok/s
c=  4  TTFT p50    953 ms  total   128 tok/s     <- TTFT 30x worse
c=  8  TTFT p50    247 ms  total   181 tok/s
c= 16  TTFT p50    462 ms  total   510 tok/s
```

The investigation took four steps:

1. **Shader warmup (part of the answer).** The Vulkan backend compiles GPU shaders the first time it sees each batch size (`ggml_vulkan: codegen: on`). A second sweep fixed the TTFT (953 to 94 ms), but throughput at 4 and 8 users stayed low. Fix: `loadgen.py` now warms up at the run's peak concurrency.
2. **Backend or server?** `llama-batched-bench` measures each batch size directly, without HTTP or slots:

   ```powershell
   .\vendor\vulkan\llama-batched-bench.exe -m <gguf> -dev Vulkan0 -ngl 99 -fa on -c 40960 -npp 128 -ntg 128 -npl 1,2,3,4,6,8,12,16 --output-format jsonl
   #   FAILED first with "-o jsonl" (not a batched-bench flag); the right flag is --output-format jsonl
   ```

   This showed a second, real backend effect: **Vulkan's generation speed stalls between batch 3 and 8**, then jumps at 12, while ROCm scales smoothly (table in step 1.6). Even so, ROCm at batch 4 gave 249 tok/s here but only 69 through the server, so the server added its own problem.
3. **The server's own logs** (`print_timing ... eval time`) showed each request decoding at only 10 to 20 tok/s with 4 to 8 users, versus 47 with 16. The slowdown was inside llama-server, not in the harness. Turning on `--kv-unified` made it worse: requests queued, with TTFT up to 11 s.
4. **Order matters.** Running 4 users on a *fresh* server gave 425 tok/s. Running 16 users first and then 4 users gave 196 tok/s. The slot IDs in the log explain it. On a fresh server the 4 users land in slots 0 to 3. After a 16-user burst, the server's least-recently-used slot picker spreads them across slots 0 to 15. With a non-unified KV cache, each GPU step then costs about as much as all 16 slots. Erasing the slots (`POST /slots/{id}?action=erase`, which needs `--slot-save-path`) recovered only part of the loss (273 tok/s, slots 3, 4, 7 and 8).

**Fix for the baseline** (DECISIONS D1.3): each concurrency level runs on a freshly started server (`tools/run-baseline.ps1`). This measures the server at its best for each level. The after-burst slowdown is a real production issue, since traffic does burst, so it is carried into Phase 4.

**Files.**

- `bench/make_prompts.py`: builds the fixed prompt set from templates and a fixed seed. `bench/prompts/v1.jsonl` is the committed output.
- `bench/loadgen.py`: the async load generator (httpx). It records TTFT, end-to-end latency, output tokens and decode tok/s per request, and per level p50/p95/p99 plus total throughput. It writes `requests.csv`, `summary.csv` and `run.json` (git SHA, server flags, `/props`). `--append` adds to existing files when each level runs separately.
- `tools/run-baseline.ps1`: for one backend and quant, starts a fresh server per concurrency level, waits for `/health`, records GPU memory, runs `loadgen.py`, and stops the server.

**Verify.** Run `.venv/Scripts/python.exe -I bench/loadgen.py --label smoke --out results/raw --concurrency 1 4` against a running server. It should print one line per level with `err=0`.

**Concepts.**

- **TTFT (time to first token):** the delay between sending a request and seeing the first word. It is dominated by queueing plus prompt processing.
- **p50 / p95 / p99:** percentiles. p95 = 3 s means 95% of requests finished within 3 s. Tail percentiles (p95, p99) matter more than averages for user experience and SLOs.
- **Per-request vs total tok/s:** per-request is how fast one user's text streams. Total is the server's combined output. Batching trades a little per-request speed for much more total throughput.

### 1.6 Baseline results

**Commands** (PowerShell, repo root):

```powershell
foreach ($b in 'rocm','vulkan') { foreach ($q in 'BF16','Q4_K_M') {
  powershell -ExecutionPolicy Bypass -File tools/run-baseline.ps1 -Backend $b -Quant $q } }
```

Each level: fresh server, `-np 16 -c 32768 -fa on -ngl 99`, 2 warmup rounds at that level, then max(16, 4 x users) requests of 128 output tokens.

| Config | Users | TTFT p50 / p95 (ms) | Latency p50 / p95 / p99 (s) | Per-request tok/s | Total tok/s |
|---|---|---|---|---|---|
| rocm-bf16 | 1 | 37 / 45 | 1.97 / 1.98 / 1.99 | 65.7 | 65 |
| rocm-bf16 | 4 | 117 / 131 | 2.24 / 2.26 / 2.27 | 59.6 | 229 |
| rocm-bf16 | 8 | 177 / 275 | 2.48 / 2.57 / 2.57 | 55.2 | 411 |
| rocm-bf16 | 16 | 280 / 534 | 2.98 / 3.22 / 3.22 | 47.2 | 676 |
| vulkan-bf16 | 1 | 32 / 47 | 1.79 / 1.80 / 1.80 | 72.5 | 72 |
| vulkan-bf16 | 4 | 137 / 170 | 3.33 / 3.35 / 3.36 | 39.7 | 154 |
| vulkan-bf16 | 8 | 233 / 274 | 4.81 / 4.93 / 4.93 | 27.6 | 212 |
| vulkan-bf16 | 16 | 405 / 456 | 3.69 / 3.73 / 3.74 | 38.7 | 556 |
| rocm-q4_k_m | 1 | 30 / 31 | 0.82 / 0.82 / 0.82 | 161.6 | 157 |
| rocm-q4_k_m | 4 | 75 / 99 | 1.17 / 1.19 / 1.19 | 116.4 | 438 |
| rocm-q4_k_m | 8 | 155 / 215 | 1.42 / 1.48 / 1.48 | 100.1 | 718 |
| rocm-q4_k_m | 16 | 328 / 400 | 1.97 / 2.05 / 2.05 | 77.2 | 1048 |
| vulkan-q4_k_m | 1 | 23 / 39 | 0.70 / 0.71 / 0.71 | 188.8 | 183 |
| vulkan-q4_k_m | 4 | 75 / 262 | 0.98 / 1.15 / 1.15 | 142.5 | 506 |
| vulkan-q4_k_m | 8 | 277 / 602 | 1.68 / 2.00 / 2.01 | 90.6 | 595 |
| vulkan-q4_k_m | 16 | 294 / 505 | 2.31 / 2.51 / 2.52 | 63.1 | 877 |


GPU memory in use (Windows counter): BF16 about 14.7 GB (ROCm) or 14.5 GB (Vulkan); Q4_K_M about 9.2 GB or 8.9 GB.

Generation throughput by batch size (`llama-batched-bench`, tok/s, Vulkan after a warm rerun):

| Config | B1 | B2 | B4 | B8 | B12 | B16 |
|---|---|---|---|---|---|---|
| ROCm BF16 | 66 | 120 | 249 | 479 | 690 | 879 |
| Vulkan BF16 | 72 | 133 | 164 | 237 | 536 | 698 |
| ROCm Q4_K_M | 163 | 300 | 493 | 916 | 1,283 | 1,599 |
| Vulkan Q4_K_M | 147 | 281 | 494 | 703 | 975 | 1,251 |

**Reading it.**

- **One user:** Vulkan is about 10 to 17% faster, matching llama-bench.
- **From 8 users up:** ROCm wins. At BF16 it delivers 411 vs 212 tok/s at 8 users and 676 vs 556 at 16, with lower latency at every level from 4 users.
- **Q4_K_M vs BF16** is roughly 1.6x to 2.4x more throughput on either backend, previewing Phase 2.
- **Latency stays low:** at 16 users on ROCm Q4_K_M, p95 latency for a 128-token answer is 2.05 s, and p95 TTFT is 0.4 s.

Decision D1.2: **ROCm serves from here on**, and Vulkan stays as a comparison point.

**Files.** `results/baseline/<config>/` (`summary.csv`, `requests.csv`, one `run-c<N>.json` per level with the exact server command, `vram_gb.txt`), `results/baseline/summary_all.csv`, `results/baseline/table.md`, `results/batched/*.jsonl`.

**Verify.** Re-run one config. Totals should land within about 5%.

### 1.7 vLLM (deferred)

**What and why.** vLLM is the most common production LLM server, so it was planned as a second engine. On this machine it needs Linux (WSL2 Ubuntu), ROCm inside it and a container. Those are system changes, and you decided to skip it for now. DECISIONS D1.4 lists exactly what the attempt would need (AMD docs checked 2026-12-18) and the known risks, so it can be picked up later without redoing the research.

**Commands.** None run.

---

**Phase 1 stop.** The llama.cpp baseline is complete and vLLM is deferred (D1.4). You chose to move on to Phase 2.


---

## Phase 2: Quantization sweep

Goal: make several quantization levels from one BF16 source, then measure size, memory, speed and quality at each, and recommend a default.

### 2.1 Make every quant from the BF16 source

**What and why.** Every level is made directly from the same BF16 GGUF. No level is made from another quant, so differences come only from the quant type. Q4_K_M already existed from step 1.3, made the same way.

**Commands** (PowerShell, repo root):

```powershell
"free on C: {0:N0} GB" -f ((Get-PSDrive C).Free/1GB)     # 617 GB
$src='models\gguf\qwen3-4b-instruct-2507-BF16.gguf'
foreach ($q in 'F16','Q8_0','Q6_K','Q5_K_M','IQ4_XS','Q3_K_M') {
  .\vendor\rocm\llama-quantize.exe $src "models\gguf\qwen3-4b-instruct-2507-$q.gguf" $q }
```

| Quant | File GB | Bits per weight (llama-quantize) | Time |
|---|---|---|---|
| BF16 / F16 | 8.05 | 16.00 | 9 s (F16) |
| Q8_0 | 4.28 | 8.50 | 7 s |
| Q6_K | 3.31 | 6.56 | 10 s |
| Q5_K_M | 2.89 | 5.73 | 12 s |
| Q4_K_M | 2.50 | (about 4.9) | 14 s |
| IQ4_XS | 2.29 | 4.54 | 16 s |
| Q3_K_M | 2.08 | 4.12 | 9 s |

Q3_K_M averages 4.1 bits rather than about 3.4, because llama.cpp keeps the token embedding (tied to the output layer in this model) and some sensitive tensors at higher precision. IQ4_XS was made **without** an importance matrix (imatrix), which IQ4_XS allows. An imatrix version would likely score a little better, which is a possible follow-up.

**Files.** `models/gguf/qwen3-4b-instruct-2507-<QUANT>.gguf` (gitignored).

**Verify.** `.venv/Scripts/python.exe -I tools/gguf_meta.py models/gguf/qwen3-4b-instruct-2507-Q6_K.gguf` should show `"file_type": "Q6_K"`.

**Concepts.**

- **K-quants:** weights are grouped into blocks of 256, each with its own scales, and "_S/_M/_L" decides how many tensors get bumped to a higher type (M = medium).
- **IQ quants:** use non-uniform lookup tables, so they pack more quality per bit. An imatrix (activation statistics from sample text) tells the quantizer which weights matter most.

### 2.2 Perplexity on WikiText-2

**What and why.** Perplexity measures how surprised the model is by real text: lower is better, and it is the standard first check for quantization damage. Every level is scored on the same file (the WikiText-2 raw test set, 1.29 MB) with the same context (512 tokens).

**Commands** (Git Bash, then PowerShell; repo root):

```bash
grep -h "http" vendor/src/scripts/get-wikitext-2.sh        # llama.cpp's own download location
printf "\n# Downloaded evaluation data\ndata/\n" >> .gitignore
mkdir -p data && cd data
curl -sL -o wikitext-2-raw-v1.zip https://huggingface.co/datasets/ggml-org/ci/resolve/main/wikitext-2-raw-v1.zip
unzip -q -o wikitext-2-raw-v1.zip
sha256sum wikitext-2-raw/wiki.test.raw      # 173c87a53759e0201f33e0ccf978e510c2042d7f2cb78229d9a50d79b9e7dd08
```

```powershell
powershell -ExecutionPolicy Bypass -File tools/perplexity.ps1
```

**Result** (`results/quality/perplexity.csv`, about 45 to 80 s per level):

| Quant | PPL | +/- | vs BF16 |
|---|---|---|---|
| BF16 | 10.5458 | 0.0843 | +0.00% |
| F16 | 10.5458 | 0.0843 | +0.00% |
| Q8_0 | 10.5511 | 0.0844 | +0.05% |
| Q6_K | 10.5022 | 0.0834 | -0.41% |
| Q5_K_M | 10.6528 | 0.0854 | +1.01% |
| Q4_K_M | 10.7259 | 0.0854 | +1.71% |
| IQ4_XS | 10.7046 | 0.0848 | +1.51% |
| Q3_K_M | 12.3345 | 0.1030 | +16.96% |

**Reading it.**

- **F16 equals BF16 exactly.** The conversion lost nothing, and F16 is dropped from the quality plots.
- **Q8_0 and Q6_K match BF16.** Q6_K even scores slightly *lower*, which is noise: an instruct model is not tuned for raw Wikipedia text, and tiny rounding changes can land either way.
- **Q5_K_M to IQ4_XS** cost 1 to 2%, a small but measurable effect.
- **Q3_K_M** costs 17%, a clear step down.
- **About the +/- figures:** they look as if they overlap, but all levels are scored on the same tokens, so their errors are strongly correlated. A consistent 1.7% shift (Q4_K_M) is real even though it is smaller than one +/-.

**Files.** `tools/perplexity.ps1` runs `llama-perplexity` (ROCm, `-c 512`, full GPU offload) for each quant and writes `results/quality/perplexity.csv`. Full logs go to `results/raw/ppl-<QUANT>.log` (gitignored).

**Verify.** Re-running any level should give exactly the same PPL, since the computation is deterministic.

**Concepts.**

- **Perplexity:** exp(average negative log-likelihood per token). A PPL of 10.5 means the model is, on average, about as unsure as choosing among 10.5 equally likely tokens.

### 2.3 GSM8K task score with lm-evaluation-harness

**What and why.** Perplexity tells you how well the model predicts text, not whether it still gets answers right. GSM8K (1,319 grade-school maths word problems, each with one numeric answer) is a cheap task check where a quantization error in the middle of a chain of reasoning shows up as a wrong final number. Each level runs the full test set through `llama-server`'s OpenAI-compatible chat endpoint, so what gets scored is exactly what a user of the server would get.

**Version check (2026-12-18).** lm-evaluation-harness 0.4.13 is the latest on PyPI (uploaded 2026-08-31).

**Commands** (Git Bash; repo root):

```bash
# Separate venv: lm_eval pulls huggingface-hub 2.x, which breaks transformers 4.57 in .venv (see Troubleshooting)
python -m venv .venv-eval          # Python 3.11.9
.venv-eval/Scripts/python.exe -m pip install "lm_eval[api]==0.4.13"

# Smoke test: 20 questions
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/eval-gsm8k.ps1 -Quants Q4_K_M -Limit 20

# FAILED: passing a list from bash arrives as ONE string ("BF16,Q8_0,..."), so no model file matched and every level "finished" in 1 s
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/eval-gsm8k.ps1 -Quants BF16,Q8_0,Q6_K

# Works: one level per call (about 9 to 16 minutes each, 1.5 h total)
for q in BF16 Q8_0 Q6_K Q5_K_M Q4_K_M IQ4_XS Q3_K_M; do
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/eval-gsm8k.ps1 -Quants $q 2>&1 | grep -E "done|gsm8k"
done
```

Settings: 5-shot, chat template applied, few-shot examples sent as earlier chat turns (`--fewshot_as_multiturn`), greedy decoding (`temperature=0`), up to 512 new tokens, 16 requests at once against a 16-slot server (`-c 65536`, so 4,096 tokens per slot), seed 1234.

**Result** (`results/quality/gsm8k/<QUANT>/`):

| Quant | flexible-extract | +/- | strict-match | +/- |
|---|---|---|---|---|
| BF16 | 0.8992 | 0.0083 | 0.8097 | 0.0108 |
| Q8_0 | 0.9045 | 0.0081 | 0.7983 | 0.0111 |
| Q6_K | 0.9037 | 0.0081 | 0.8112 | 0.0108 |
| Q5_K_M | 0.9030 | 0.0082 | 0.8385 | 0.0101 |
| Q4_K_M | 0.8923 | 0.0085 | 0.8029 | 0.0110 |
| IQ4_XS | 0.9075 | 0.0080 | 0.8681 | 0.0093 |
| Q3_K_M | 0.8704 | 0.0093 | 0.8044 | 0.0109 |

**Reading it.**

- **BF16 down to IQ4_XS all score about the same (0.89 to 0.91).** The gaps are about the size of one standard error, so GSM8K cannot rank these levels. Q4_K_M at 0.892 vs BF16 at 0.899 is a 0.7-point difference on 1,319 questions, about 9 questions.
- **Q3_K_M is the only clear drop:** 0.870, about 3 points (2 to 3 standard errors) below the others. This matches perplexity, where Q3_K_M was the only big jump (+17%).
- **flexible-extract is the headline.** It takes the last number in the answer. strict-match needs the exact `#### <answer>` format from the few-shot examples, so it mostly measures format-following, and that moves around (0.80 to 0.87) in a way that does not follow bit width.
- **Why perplexity sees differences GSM8K misses.** Perplexity averages over about 300k tokens and every level sees the same text, so a 1.7% shift is detectable. GSM8K is 1,319 pass/fail outcomes, which gives a noise floor of about +/-0.8 points.

**Files.** `tools/eval-gsm8k.ps1` starts a ROCm `llama-server` per level, runs `lm_eval --model local-chat-completions`, and stops the server. It uses `$ErrorActionPreference='Continue'` and `$env:PYTHONUTF8='1'` (see Troubleshooting). Per-level results JSON is under `results/quality/gsm8k/` (committed, 56 KB); full logs are in `results/raw/lm_eval-<QUANT>.log` (gitignored).

**Verify.** `grep "|gsm8k|" results/raw/lm_eval-Q4_K_M.log` shows the two score rows. A level whose run finishes in seconds instead of minutes failed to load its model; check the log.

**Concepts.**

- **Few-shot, multi-turn:** 5 solved examples come before each question, sent as earlier user/assistant turns so that an instruct model sees them the way it was trained to.
- **Standard error of a proportion:** sqrt(p(1-p)/n). With p = 0.9 and n = 1,319 that is 0.0083, so differences under about 2 standard errors (1.6 points) are not meaningful.
- **Paired comparison:** every level answers the same questions, so a stricter test (McNemar's, which counts only the questions where two levels disagree) could detect smaller gaps. Not done here, since the plain errors already show the one difference that matters.

### 2.4 Speed of every quant: llama-bench and 1 to 16 users

**What and why.** Quality is half the trade-off. This step measures what each level buys in speed: single-request prompt processing and generation (`llama-bench`), then the same closed-loop load test as step 1.6 (1, 4, 8 and 16 users, a fresh ROCm server per level, 16 slots x 2,048 tokens), so every number is comparable to the Phase 1 baseline.

**Commands** (Git Bash; repo root; Ollama must have no model loaded):

```bash
ollama ps                                        # header line only = nothing loaded
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/quant-speed.ps1     # all 8 levels, about 15 minutes
.venv/Scripts/python.exe -I bench/quant_report.py                                 # table + 2 plots
```

No list is passed to `quant-speed.ps1` on purpose (see Troubleshooting T13); its default is all 8 levels.

**Result: single request** (`results/quant/llama-bench/rocm-<QUANT>.json`, 5 repetitions each):

| Quant | File GB | Bits/weight | pp512 tok/s | tg128 tok/s | tg128 vs BF16 |
|---|---|---|---|---|---|
| BF16 | 8.05 | 16.01 | 9,969 | 65.7 | 1.00x |
| F16 | 8.05 | 16.01 | 10,859 | 65.2 | 0.99x |
| Q8_0 | 4.28 | 8.51 | 9,031 | 113.3 | 1.72x |
| Q6_K | 3.31 | 6.58 | 4,902 | 142.8 | 2.17x |
| Q5_K_M | 2.89 | 5.75 | 7,303 | 155.1 | 2.36x |
| Q4_K_M | 2.50 | 4.97 | 7,554 | 167.8 | 2.55x |
| IQ4_XS | 2.29 | 4.55 | 9,115 | 177.9 | 2.71x |
| Q3_K_M | 2.08 | 4.13 | 7,616 | 192.9 | 2.94x |

**Result: under load** (`results/quant/concurrency/rocm-<quant>/`; total output tok/s, and p95 request latency for 128 output tokens):

| Quant | 1 user | 4 users | 8 users | 16 users | p95 latency, 1 user (s) | p95 latency, 16 users (s) | VRAM serving (GB) |
|---|---|---|---|---|---|---|---|
| BF16 | 64 | 227 | 407 | 668 | 2.01 | 3.26 | 14.7 |
| F16 | 63 | 193 | 408 | 675 | 2.03 | 3.14 | 14.7 |
| Q8_0 | 109 | 359 | 570 | 895 | 1.18 | 2.41 | 10.9 |
| Q6_K | 134 | 418 | 652 | 975 | 0.96 | 2.20 | 10.0 |
| Q5_K_M | 145 | 412 | 678 | 1,000 | 0.89 | 2.13 | 9.6 |
| Q4_K_M | 156 | 439 | 729 | **1,061** | 0.83 | **2.03** | 9.2 |
| IQ4_XS | 165 | 497 | 713 | 1,039 | 0.78 | 2.08 | 8.9 |
| Q3_K_M | 178 | 482 | 669 | 949 | 0.72 | 2.26 | 8.7 |

All 1,024 requests (128 per level) completed with 0 errors. Reproducibility check against Phase 1, which ran the same harness hours earlier: BF16 at 16 users 668 vs 676 tok/s, Q4_K_M 1,061 vs 1,048 (within 1.3%).

**Reading it.**

- **One user: smaller is faster, almost in proportion to file size.** Generating one token reads every weight once, so it is limited by memory bandwidth: Q4_K_M reads 2.50 GB per token, and 2.50 GB x 168 tok/s = 420 GB/s, about 65% of the card's 644 GB/s. Q3_K_M is the fastest (193 tok/s).
- **Sixteen users: the order changes.** With 16 requests per step the weights are read once for all 16, so the GPU spends more time computing than reading. Low-bit formats then pay for their more complex unpacking: Q4_K_M (1,061) beats IQ4_XS (1,039) and Q3_K_M (949), even though both are smaller. The best multi-user level is not the smallest one.
- **Q6_K prompt processing is slow** (4,902 tok/s, about 35% below its neighbours, with a spread of only 21 tok/s over 5 runs, so it is not noise). The ROCm build's matrix kernel for Q6_K is apparently slower on this GPU than the one for Q5_K/Q4_K. Generation is not affected. This matters only for long prompts, but it is a reason not to choose Q6_K as the default here.
- **F16 vs BF16:** the same speed for generation; F16 is 9% faster at prompt processing. They are equal in quality (step 2.2).
- **Memory:** KV cache and buffers take about 6.6 GB at every level (16 slots x 2,048 tokens, plus the desktop), so going from Q8_0 to Q4_K_M saves only 1.7 GB of the 16 GB. The big saving is BF16 to Q8_0 (3.8 GB).

**Files.**

- `tools/quant-speed.ps1`: llama-bench, then `run-baseline.ps1 -OutDir results/quant/concurrency` for each level.
- `bench/quant_report.py`: joins llama-bench, load test, VRAM, perplexity and GSM8K into `results/quant/summary.csv` and `table.md`, and draws `quality_vs_speed.png` and `vram_and_throughput.png`.
- PowerShell's `Out-File -Encoding utf8` writes a byte-order mark, so Python must read those JSON files with `encoding="utf-8-sig"`.

**Verify.** `results/quant/table.md` has 8 rows with no `n/a` except F16's GSM8K (not run, since F16 is identical to BF16). Every `summary.csv` under `results/quant/concurrency/` shows `errors` = 0.

**Concepts.**

- **Memory-bound vs compute-bound:** at batch size 1 the GPU waits on memory, so fewer bytes per weight means more speed. At larger batches the same bytes serve many requests, arithmetic becomes the limit, and the cost of unpacking each format starts to matter.
- **K-quants vs I-quants:** K-quants (Q4_K_M and others) store blocks of weights with per-block scales and are cheap to unpack. I-quants (IQ4_XS) use a lookup table (a non-uniform grid) to fit more accuracy per bit, at some extra compute.
- **Bits per weight (bpw):** file size x 8 / parameter count. It is above the nominal number (Q4_K_M = 4.97, not 4.0) because of the scales and because some tensors are kept at higher precision.

### 2.5 The trade-off, and the default quant

**What and why.** This step puts quality and speed side by side and picks the level the rest of the project serves (DECISIONS D2.3).

![Quality vs speed](../results/quant/quality_vs_speed.png)

![Memory and throughput](../results/quant/vram_and_throughput.png)

Full table: [results/quant/table.md](../results/quant/table.md).

**In plain words.**

- **Going from 16 bits to 8 bits is free.** Q8_0 halves the file, is 1.7x faster for one user and 1.3x faster at 16, and no quality check can tell it apart from BF16.
- **Going from 8 bits down to about 4.5 bits is almost free.** Perplexity rises by 1 to 2%, GSM8K does not move beyond its noise, and speed keeps climbing.
- **Below 4 bits it breaks.** Q3_K_M loses 17% on perplexity and about 3 points on GSM8K, and under load it is not even faster than Q4_K_M.
- **The multi-user winner is not the smallest file.** At 16 users the GPU is limited by arithmetic, not memory, and Q4_K_M's simple unpacking beats the smaller IQ4_XS and Q3_K_M.

**Recommendation: Q4_K_M** for serving. It has the highest 16-user throughput (1,061 tok/s) and the lowest 16-user p95 latency (2.03 s), with no task-level quality loss. For a single user who wants the fastest replies, IQ4_XS is about 6% faster with the same quality.

**Caveats.**

- One model (4B, dense) and one GPU. A larger model is more memory-bound and may favour smaller levels more (step 2.6 adds a 9B data point).
- GSM8K tests maths reasoning in English. Quantization damage can show up first elsewhere (long-context recall, code, other languages), which these two checks do not cover.
- The prompts are short (about 50 to 150 tokens). With long prompts, prompt-processing speed matters more, and there Q8_0 and IQ4_XS beat Q4_K_M.

**Files.** `results/quant/summary.csv`, `table.md` and the two PNGs, all made by `bench/quant_report.py` from the committed raw results.

**Verify.** `.venv/Scripts/python.exe -I bench/quant_report.py` rebuilds the same table and plots from `results/`.

**Concepts.**

- **Pareto front:** the set of levels where no other level is both faster and better. On perplexity vs single-user speed, the front here is Q6_K, Q5_K_M, IQ4_XS and Q3_K_M (BF16 and Q8_0 are beaten by Q6_K, Q4_K_M by IQ4_XS). On GSM8K, every level from BF16 to IQ4_XS ties within noise, so speed decides. The front only says which levels are worth considering; which one to pick depends on the metric that matters, here 16-user throughput.

### 2.6 A realistic-size data point: Qwen3.5 9B

**What and why.** A 4B model is small for a 16 GB card. `qwen3.5:9b` (Q4_K_M, already on disk from Ollama, DECISIONS D0.5) shows what a typical model size costs on the same harness. Its GGUF is read in place from the Ollama blob store, read-only; nothing is copied or changed.

**Commands** (Git Bash; repo root):

```bash
B=C:/Users/badit/.ollama/models/blobs/sha256-02d45dc1cf451ba2475ac33b301c2dd8f985abe4c182ce04a1f2f5bf0260278d
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ". ./tools/rocm-env.ps1; & vendor/rocm/llama-bench.exe -m '$B' -ngl 99 -fa 1 -p 512 -n 128 -r 5 -o json | Out-File -Encoding utf8 results/second-model/llama-bench-rocm-qwen3.5-9b-q4_k_m.json"

# FAILED first time: every request "no content received" (see Troubleshooting T16)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File tools/run-baseline.ps1 -Backend rocm -ModelPath "$B" -Label rocm-qwen3.5-9b-q4_k_m -OutDir results/second-model
# after fixing bench/loadgen.py, the same command again: 0 errors
```

`run-baseline.ps1` gained a `-ModelPath` parameter for this (any GGUF; it overrides `-Quant`). Only the text model is loaded; the vision projector (a separate blob) is not used.

**Result** (`results/second-model/`):

| | Qwen3-4B Q4_K_M | Qwen3.5 9B Q4_K_M | 9B / 4B |
|---|---|---|---|
| Parameters | 4.02 B | 8.95 B | 2.23x |
| File | 2.50 GB | 5.62 GB | 2.25x |
| pp512 (tok/s) | 7,554 | 3,901 | 0.52x |
| tg128 (tok/s) | 167.8 | 98.7 | 0.59x |
| Total tok/s: 1 / 4 / 8 / 16 users | 156 / 439 / 729 / 1,061 | 93 / 260 / 402 / 601 | 0.57x at 16 |
| TTFT p95 at 16 users | 393 ms | 753 ms | 1.9x |
| p95 latency at 16 users (128 tokens) | 2.03 s | 3.54 s | 1.7x |
| VRAM while serving (16 x 2,048 tokens) | 9.2 GB | 8.9 GB | 0.96x |

**Reading it.**

- **Generation is more memory-bound for the bigger model:** 5.62 GB x 98.7 tok/s = 555 GB/s, 86% of the card's 644 GB/s, vs 65% for the 4B. Larger matrices keep the GPU busier per byte read.
- **It is 2.2x larger but only 1.7x slower** in every load test, so per parameter it is the more efficient model to serve.
- **It uses less memory while serving than the 4B,** despite more than twice the weights. Only every 4th layer (8 of 32, `qwen35.full_attention_interval = 4`) is full attention with a KV cache; the rest are linear-attention (recurrent) layers with a small fixed-size state per request. KV cache: 2 x 8 layers x 4 KV heads x 256 head size x 2 bytes = 32 KB per token, about 1 GiB for 32,768 tokens, vs 4.5 GiB for the 4B (step 1.4). It would also leave room for far longer contexts.
- **One user still gets 93 tok/s,** far faster than reading speed, so a 9B is a practical size for this card.

**Files.** `results/second-model/` (llama-bench JSON, and `rocm-qwen3.5-9b-q4_k_m/` with the same files as the baseline); `tools/run-baseline.ps1` (`-ModelPath`); `bench/loadgen.py` (counts `reasoning_content`).

**Verify.** `results/second-model/rocm-qwen3.5-9b-q4_k_m/summary.csv` shows 4 rows with `errors` = 0.

**Concepts.**

- **Hybrid attention:** most layers use a linear-attention (state-space style) block whose memory does not grow with context length, and a few full-attention layers keep exact recall. This keeps the KV cache small, which is the main memory cost of serving many users.
- **Thinking models in a benchmark:** Qwen3.5 starts each answer with a reasoning section, and llama-server streams it as `reasoning_content`. With `ignore_eos` and a fixed `max_tokens`, the GPU work is the same either way, so counting those tokens keeps the comparison fair.

## Paused (2026-12-19)

Work stopped at the end of Phase 2 at the user's request, to start another project. Nothing is half done: every step above is complete and committed, and no server is left running.

Resumed 2026-12-21 with Phase 3 (below), after the downloads in DECISIONS D3.1 were approved.

## Phase 3: Kubernetes

**Goal:** run llama-server on the GPU as a Kubernetes workload, put an authenticated gateway in front of it, and measure what each layer costs against the native Windows numbers from Phase 2. Approach and alternatives: DECISIONS D3.1.

### 3.1 llama-server in a container, on the GPU through /dev/dxg

**What and why.** Under WSL2 the GPU is not a Linux `amdgpu` device (`/dev/kfd`, `/dev/dri`); it is the paravirtual `/dev/dxg`, which AMD's ROCDXG library (librocdxg) bridges to ROCm. Before building anything, a 4 MB Alpine container checked that Docker Desktop's WSL2 VM passes `/dev/dxg` and `/usr/lib/wsl/lib/libdxcore.so` into containers, privileged ones included. It does, so no Ubuntu distro and no host ROCm install are needed.

**Commands** (Git Bash, repo root):

```bash
# Probe (no install): does a container see the WSL GPU bridge?
MSYS_NO_PATHCONV=1 docker run --rm --device /dev/dxg -v /usr/lib/wsl:/usr/lib/wsl:ro alpine \
  sh -c 'ls -l /dev/dxg; ls /usr/lib/wsl/lib'
#   crw-rw-rw- 1 root root 10, 258 /dev/dxg ... libd3d12.so libd3d12core.so libdxcore.so

# ROCm 10.0 dev image (8.22 GB compressed, 29.1 GB unpacked). 10.0 rather than 10.2 so the
# container uses the same ROCm version as the native Windows build (DECISIONS D3.1 said 10.2).
docker pull rocm/dev-ubuntu-24.04:10.0.0-full

# librocdxg 1.2.2 from github.com/ROCm/librocdxg releases; SHA-256 matched the release page
curl -sSLO https://github.com/ROCm/librocdxg/releases/download/v1.2.2/rocdxg-roct_1.2.2_amd64.deb   # into vendor/rocdxg/

# ROCm sees the card from inside a container:
MSYS_NO_PATHCONV=1 docker run --rm --device /dev/dxg -v /usr/lib/wsl/lib/libdxcore.so:/usr/lib/libdxcore.so:ro \
  -v "$(pwd -W)/vendor/rocdxg:/debs:ro" rocm/dev-ubuntu-24.04:10.0.0-full \
  bash -c 'dpkg -i /debs/rocdxg-roct_1.2.2_amd64.deb >/dev/null && rocminfo | grep -E "Marketing Name|gfx"'
#   Name: gfx1201   Marketing Name: AMD Radeon RX 9070 XT

# Build llama.cpp b13468 (the release every benchmark used, from vendor/) for gfx1201 only
docker build -f deploy/llama-server/Dockerfile -t llama-server-rocm:b13468 .
```

`deploy/llama-server/Dockerfile` has three stages: `build` compiles llama-server and llama-bench with `-DGGML_HIP=ON -DAMDGPU_TARGETS=gfx1201`; `collect` copies only the ROCm libraries that `ldd` says llama-server links against, plus the gfx1201 kernels of rocBLAS and hipBLASLt and librocdxg; `runtime` is plain Ubuntu 24.04 with those files. The runtime image is **1.29 GB instead of 29.9 GB**, which matters because kind copies every image into its node. First build: about 2 minutes of compiling; the first runtime build failed on a `cp` of a kernel folder (T17).

```bash
# Run it like llama-server on Windows, port 8081, model folder read-only
MSYS_NO_PATHCONV=1 docker run -d --name llama-test --device /dev/dxg \
  -v /usr/lib/wsl/lib/libdxcore.so:/usr/lib/libdxcore.so:ro -v "$(pwd -W)/models/gguf:/models:ro" \
  -p 127.0.0.1:8081:8080 llama-server-rocm:b13468 -m /models/qwen3-4b-instruct-2507-Q4_K_M.gguf \
  -ngl 99 -fa on -c 32768 -np 16 --metrics --host 0.0.0.0 --port 8080 -lv 4
docker logs llama-test 2>&1 | grep -E "using device|offloaded|KV buffer"
#   using device ROCm0 (AMD Radeon RX 9070 XT) (0000:04:00.0) - 13539 MiB free
#   load_tensors: offloaded 37/37 layers to GPU
#   llama_kv_cache: ROCm0 KV buffer size = 4608.00 MiB

tools/run-container-baseline.sh            # 1/4/8/16 users, one fresh container per level (D1.3)
MSYS_NO_PATHCONV=1 docker run --rm --device /dev/dxg -v /usr/lib/wsl/lib/libdxcore.so:/usr/lib/libdxcore.so:ro \
  -v "$(pwd -W)/models/gguf:/models:ro" --entrypoint /opt/llama/llama-bench llama-server-rocm:b13468 \
  -m /models/qwen3-4b-instruct-2507-Q4_K_M.gguf -ngl 99 -fa 1 -p 512 -n 128 -r 5
```

**Result: the WSL GPU path costs about a third of the throughput under load.**

| Q4_K_M | Native Windows | Container (/dev/dxg) | Change |
|---|---:|---:|---:|
| llama-bench pp512 (prompt), tok/s | 7,554 | 4,965 ± 348 | -34% |
| llama-bench tg128 (one stream), tok/s | 167.8 | 151.5 ± 0.4 | -10% |
| Server, 1 user, total tok/s | 156 | 132 | -15% |
| Server, 16 users, total tok/s | 1,061 | 716 | -32% |

The loss is in the GPU path, not in the HTTP server: llama-bench, which has no server, shows it too. It is largest where the GPU does big batched matrix work (prompt processing, many users) and smallest for one token stream. Switching rocBLAS to or from hipBLASLt (`ROCBLAS_USE_HIPBLASLT=0` or `1`) changed nothing beyond noise (5,032 and 4,790 pp512), as expected: llama.cpp runs Q4_K_M matrix products mostly in its own quantized kernels, not in rocBLAS. The prompt-processing spread is also far wider in the container (±348 against a tight native run), which points at the paravirtualized submission path. The exact cause was not isolated within the timebox; the native Windows release may also have been built with different options (its build flags are not in the source tarball).

**Verify.** `rocminfo` lists gfx1201; the server log shows `ROCm0 (AMD Radeon RX 9070 XT)` and `offloaded 37/37 layers to GPU`; a chat request answers at about 138 tok/s.

**Concepts.**

- **/dev/dxg and ROCDXG:** WSL2 exposes the Windows GPU driver to Linux through one paravirtual device. ROCm normally talks to `/dev/kfd`; librocdxg translates those calls to `/dev/dxg`, and Microsoft's `libdxcore.so` (from the Windows driver, mounted from `/usr/lib/wsl/lib`) carries them to Windows. From ROCm 7.13 the runtime looks for the bridge on its own, so `HSA_ENABLE_DXG_DETECTION=1` is not needed with ROCm 10.0.
- **Multi-stage image:** build tools and the full ROCm SDK stay in earlier stages; only the files the program loads are copied into the final image.

### 3.2 A kind cluster with a GPU pod

**What and why.** kind runs a Kubernetes node as a Docker container. Its nodes are privileged, so the node sees `/dev/dxg` the same way the probe container did. There is no device plugin for `/dev/dxg` (AMD's plugin needs `/dev/kfd` and `/dev/dri`), so the pod mounts the device and `libdxcore.so` as hostPath volumes and runs privileged.

**Commands** (Git Bash, repo root; kind v0.33.0 in `tools/bin/`, SHA-256 matched the release):

```bash
tools/bin/kind.exe create cluster --config deploy/k8s/kind-config.yaml   # node "llm-control-plane"
docker exec llm-control-plane sh -c 'ls -l /dev/dxg; ls /usr/lib/wsl/lib/libdxcore.so; ls /models'
tools/bin/kind.exe load docker-image llama-server-rocm:b13468 llm-gateway:0.2 llm-loadgen:0.1 --name llm
kubectl apply -f deploy/k8s/llama-server.yaml
kubectl -n llm wait --for=condition=available deploy/llama-server --timeout=300s
```

`deploy/k8s/kind-config.yaml` mounts `/usr/lib/wsl` and the model folder (read-only) into the node and maps the gateway's NodePort 30800 to `127.0.0.1:8000` on Windows. `deploy/k8s/llama-server.yaml` runs one replica with the Phase 2 flags (Q4_K_M, 16 slots of 2,048 tokens, `--metrics`), a startup probe that allows 5 minutes for model loading, readiness and liveness probes on `/health`, and the `Recreate` strategy so two servers never share the 16 GB card during an update.

**Verify.** The pod becomes Ready (its `/health` probe passes only once the model is loaded on the GPU), and a request through the gateway (3.3) is answered at GPU speed (prompt 418 tok/s, decode 120 tok/s for a 2-token reply).

**Concepts.**

- **Probes:** the startup probe holds off the other probes while the model loads; readiness decides whether the Service sends traffic; liveness restarts a hung server.
- **hostPath with type `CharDevice`:** mounts a device node from the node into the pod; Kubernetes checks the type before starting the pod.

### 3.3 The gateway

**What and why.** llama-server has no per-client keys, rate limits or request IDs, and its metrics do not describe what clients see. `deploy/gateway/app.py` is a small FastAPI service in front of it: API keys (`Authorization: Bearer`, from the Secret `gateway-keys`), a per-key token bucket (600 requests a minute, burst 60, then 429 with `Retry-After`), request IDs (kept from `X-Request-ID` or created, sent upstream and back), streaming passthrough, Prometheus metrics (`gateway_requests_total`, `gateway_request_seconds`, `gateway_ttft_seconds`, `gateway_output_tokens_total`, `gateway_inflight_requests`, `gateway_rate_limited_total`) and a JSON access log without prompt or answer text. Two replicas, non-root, read-only root file system, all capabilities dropped.

**Commands:**

```bash
py -3.12 -m venv .venv-gateway && .venv-gateway/Scripts/python.exe -m pip install fastapi "uvicorn[standard]" httpx prometheus-client pytest
(cd deploy/gateway && ../../.venv-gateway/Scripts/python.exe -m pytest -q)     # 6 passed, fake upstream, no GPU
docker build -t llm-gateway:0.2 deploy/gateway
python -c "import secrets;print(secrets.token_urlsafe(32))" > secrets/gateway-key.txt   # gitignored
kubectl -n llm create secret generic gateway-keys --from-literal=keys="$(cat secrets/gateway-key.txt)"
kubectl apply -f deploy/k8s/gateway.yaml
K=$(cat secrets/gateway-key.txt)
curl -s -o /dev/null -w '%{http_code}\n' localhost:8000/v1/models                          # 401
curl -s localhost:8000/health                                                              # {"gateway":"ok","upstream":"ok"}
curl -s -D - localhost:8000/v1/chat/completions -H "Authorization: Bearer $K" -H 'X-Request-ID: phase3-smoke' \
  -H 'content-type: application/json' -d '{"messages":[{"role":"user","content":"Name one planet."}],"max_tokens":20}'
kubectl -n llm logs -l app=gateway --tail=1
#   {"rid": "phase3-smoke", "route": "/v1/chat/completions", "status": 200, "s": 0.0394, "tokens": 2}
```

The first version pinned package versions written from memory; they were replaced with the versions pip actually installed (T22). Two test failures came from the test setup, not the gateway (T20, T21).

**Concepts.**

- **Token bucket:** each key earns tokens at a fixed rate up to a cap; a request spends one. Short bursts pass, sustained overload gets 429.
- **Secret as environment variable:** the key never appears in a manifest or in git; `kubectl create secret` puts it in the cluster, and the Deployment reads it with `secretKeyRef`.

### 3.4 What Kubernetes and the gateway cost

**What and why.** The same 1/4/8/16-user runs, from inside the cluster so no port-forward sits in the path: the load generator runs as a pod (`deploy/loadgen/Dockerfile`), once against `llama-server:8080` and once against `gateway:8000` with the key from the Secret. llama-server is restarted before every level (D1.3).

```bash
docker build -f deploy/loadgen/Dockerfile -t llm-loadgen:0.1 .
tools/run-k8s-baseline.sh
python tools/k8s_report.py > results/k8s/table.md
```

**Result** (`results/k8s/table.md`):

| Setup | 1 user | 4 users | 8 users | 16 users | 16 users: p95 latency |
|---|---:|---:|---:|---:|---:|
| Native Windows (Phase 2) | 156 | 439 | 729 | 1,061 | 2.03 s |
| Docker container, /dev/dxg | 132 (-15%) | 328 (-25%) | 504 (-31%) | 716 (-32%) | 3.34 s |
| kind pod, direct | 132 (-15%) | 327 (-25%) | 516 (-29%) | 710 (-33%) | 3.32 s |
| kind pod, through gateway | 133 (-14%) | 329 (-25%) | 514 (-30%) | 720 (-32%) | 3.25 s |

Total tok/s for 128-token answers; 0 errors in every run.

- **Kubernetes and the gateway cost nothing measurable.** The pod matches the plain container, and the gateway path matches the direct path, within run-to-run noise at every level.
- **All of the loss is the WSL2 GPU path** (3.1). Serving through Kubernetes on this machine means trading about a third of the 16-user throughput, and about 1.3 s of p95 latency, for orchestration.

**Verify.** Each level's log in `results/k8s/<label>/` shows `err=0`; the summary rows match the printed lines.


## Phase 4: Observability and load

**Goal:** see the serving stack while it works (Prometheus, Grafana, GPU counters), define what "fast enough" means (SLOs), and measure how much open-loop traffic each upstream sustains within them. Approach: DECISIONS D4.1. Both upstreams from D3.2 are measured: the GPU pod in the cluster and the native Windows llama-server.

### 4.1 GPU metrics from Windows performance counters

**What and why.** Under WSL2 the GPU is reached through `/dev/dxg`, so `rocm-smi` and AMD's device metrics exporter (both need `/dev/kfd`) cannot see it. Windows accounts for every GPU workload in its performance counters, including the work coming from WSL2. `tools/gpu_exporter.py` reads them with pywin32 (PDH) and serves Prometheus metrics on `127.0.0.1:9835`:

- `gpu_engine_utilization_percent{luid, engtype}`: summed over processes, capped at 100;
- `gpu_dedicated_memory_bytes{luid}` (VRAM) and `gpu_shared_memory_bytes{luid}`.

The RX 9070 XT is `luid="0x00000000_0x00017142"`.

**Commands** (Git Bash, repo root):

```bash
py -3.12 -m venv .venv-exporter && .venv-exporter/Scripts/python.exe -m pip install prometheus-client==0.27.0 pywin32==312
.venv-exporter/Scripts/python.exe tools/gpu_exporter.py > results/raw/gpu-exporter.log 2>&1 &
curl -s localhost:9835/metrics | grep -E "^gpu_(dedicated|engine_utilization_percent\{.*Compute 0)"
```

**Result.** ROCm work shows on the `Compute 0` engine, not on `3D`. Under load, Compute 0 read 60 to 76% (2-minute averages) for both the pod and the native server, with 0% at idle. 3D stayed at about 5% throughout. VRAM peaked at 11.96 GB with the model, a 32,768-token KV cache and the desktop. At first only the 3D engine was checked, and the counters were wrongly judged blind to ROCm (T27).

**Concepts.**

- **PDH counters:** Windows' performance counter API. `GPU Engine(*)` has one instance per process, adapter and engine, so totals are sums.
- **Engine types:** a GPU exposes several queues (3D, Compute, Copy, Video). HIP kernels go to a compute queue.

### 4.2 Prometheus and Grafana in the cluster

**What and why.** Prometheus scrapes every 5 s: pods in namespace `llm` that carry the annotation `prometheus.io/scrape: "true"` (llama-server on 8080, both gateways on 8000), plus two static targets outside the cluster through `host.docker.internal`: the GPU exporter (9835) and the native llama-server (8090). Grafana reads Prometheus and loads the dashboard from a ConfigMap, so the dashboard lives in git as JSON (generated by `tools/make_dashboard.py`).

**Commands:**

```bash
kubectl -n llm create secret generic grafana-admin --from-literal=password="$(cat secrets/grafana-admin.txt)"   # gitignored file
python tools/make_dashboard.py           # writes deploy/k8s/monitoring/llm-serving.json
kubectl apply -k deploy/k8s/monitoring   # Prometheus v3.17.0, Grafana 13.3.3, RBAC to list pods
kubectl apply -f deploy/k8s/llama-server.yaml -f deploy/k8s/gateway.yaml   # now with scrape annotations
kubectl -n llm port-forward svc/prometheus 9090:9090 &
kubectl -n llm port-forward svc/grafana 3000:3000 &
curl -s localhost:9090/api/v1/targets | python -c "import json,sys;[print(t['labels']['job'],t['health']) for t in json.load(sys.stdin)['data']['activeTargets']]"
```

Loading the Prometheus and Grafana images into the node with `kind load` failed (T26), so the node pulls them from Docker Hub instead.

**The dashboard** (`docs/img/grafana-phase4.png`, from the runs in 4.4 and 4.5): TTFT p95 and end-to-end p95 with SLO lines, requests per second by status, error ratio with the 1% line, generated tokens per second, requests in flight (at the gateway and decoding in llama-server), tokens per decode step, VRAM, and GPU engine busy.

![Grafana during the Phase 4 runs](img/grafana-phase4.png)

**Verify.** Every target is `up`. Under load, the gateway's request rate matches the load generator's.

**Concepts.**

- **Service discovery with annotations:** Prometheus asks the Kubernetes API for pods and keeps those whose annotations opt in, so a new Deployment is scraped without editing Prometheus.
- **Histogram quantiles:** p95 is estimated from bucket counts (`histogram_quantile`), so it can never exceed the largest finite bucket. TTFT buckets stop at 8 s, which is why the `--kv-unified` run flattens at 8 s in the TTFT panel.
- **Error ratio as `1 - ok/total`:** with no errors there are no non-200 series, so `errors/total` is empty ("No data") rather than 0 (T31).

### 4.3 The second upstream and the open-loop load generator

**What and why.** `deploy/k8s/gateway-native.yaml` adds a second gateway Deployment (same image and settings) whose upstream is an ExternalName Service `llama-native` pointing at `host.docker.internal:8090`. The native server stays bound to 127.0.0.1. Only one llama-server holds the GPU at a time: the pod is scaled to 0 while the native server runs.

The Phase 1 load generator is closed-loop: N users each wait for an answer before sending the next request, so when the server slows down, so does the traffic, and overload hides. `bench/openloop.py` sends requests at a fixed average rate with random (Poisson) gaps, whatever the server does. Each rate gets a 10 s warmup and a 90 s measured window. The arrival schedule comes from a seed (`--seed` + the step index), so a rerun of the same step offers exactly the same requests. A sweep stops after two failing rates in a row.

**Commands:**

```bash
powershell -ExecutionPolicy Bypass -File tools/native-restart.ps1        # native server, default flags, waits for /health
kubectl -n llm scale deploy/llama-server --replicas=0
kubectl apply -f deploy/k8s/gateway-native.yaml
docker build -f deploy/loadgen/Dockerfile -t llm-loadgen:0.3 . && tools/bin/kind.exe load docker-image llm-loadgen:0.3 --name llm
tools/run-slo.sh gateway-native native 1 2 3 4 5 6 7 8 9 10            # writes results/slo/native/
```

`tools/run-slo.sh` runs the load generator as a pod with the API key from the Secret, then splits its output into `summary.csv` (one row per rate), `requests.csv` (one row per request) and `run.json`.

**Concepts.**

- **Open loop vs closed loop:** real users do not wait for each other. Closed-loop tests report how fast a server answers N users; open-loop tests report how much arriving traffic it can absorb before latency breaks.
- **ExternalName Service:** a DNS alias inside the cluster, so the gateway's upstream setting is a plain service name in both Deployments.

### 4.4 Capacity against the SLOs

**What and why.** Capacity is the highest arrival rate at which that rate and every lower rate meet all three SLOs (D4.1): TTFT p95 at most 1.0 s, end-to-end p95 at most 4.0 s, errors under 1%. The first version of the rule took the highest passing rate even if a lower one had failed, and reported 5 req/s for the native server (T28).

**Commands:** for the pod, `tools/native-restart.ps1` is not used: stop the native server, `kubectl -n llm scale deploy/llama-server --replicas=1`, wait for Ready, then `tools/run-slo.sh gateway k8s-pod 1 2 3 4 5 6 7 8`. The pod was freshly restarted before its sweep.

**Result** (`results/slo/<label>/summary.csv`; 128-token answers, 0 errors in every step):

| Upstream | Rate (req/s) | TTFT p95 | Latency p95 | Output tok/s | SLOs |
|---|---:|---:|---:|---:|---|
| GPU pod (WSL2) | 1 | 0.23 s | 1.82 s | 110 | pass |
| | 2 | 0.21 s | 4.63 s | 269 | fail (latency) |
| | 3 | 0.51 s | 4.77 s | 375 | fail (latency) |
| Native Windows | 1 | 0.07 s | 1.39 s | 110 | pass |
| | 2 | 0.08 s | 2.90 s | 269 | pass |
| | 3 | 0.12 s | 4.36 s | 375 | fail (latency) |
| | 4 | 0.14 s | 3.85 s | 519 | pass |
| | 5 | 0.26 s | 3.66 s | 576 | pass |
| | 6 | 1.06 s | 3.38 s | 801 | fail (TTFT) |
| | 7 | 2.31 s | 4.39 s | 889 | fail (both) |

- **Capacity: 1 req/s on the pod, 2 req/s native.** The WSL2 GPU path halves what the cluster can serve within the SLOs.
- **Latency breaks first, and early.** At 2 req/s the pod has about 8 requests in flight, and each decodes at a median 33.5 tok/s. Closed-loop at 8 users on a fresh server, each got about 64 tok/s (516 / 8). TTFT stays low until all 16 slots are busy (native at 6 req/s), and then requests queue.
- **Native latency is not monotonic in load:** 3 req/s fails while 4 and 5 pass. 4.5 looks into why.

**Concepts.**

- **Little's law:** requests in flight = arrival rate x time in the system. At 3 req/s and 3.4 s mean latency, about 10 requests are in flight.

### 4.5 Why 3 req/s fails: two server flags and three reruns

**What and why.** Phase 1 found that llama-server slows down once requests have been spread across its slots (T9, D1.3), and a long-running server under open-loop traffic spreads them all the time. Two flags look aimed at this: `--no-cache-prompt` (do not keep old prompts in the KV cache) and `--kv-unified` (one KV buffer shared by all slots). Each was tested on the native server, which restarts in seconds, with a full sweep. Then the 3 req/s step was repeated three times on a fresh default server.

**Commands:**

```bash
tools/run-slot-experiment.sh   # restart with --no-cache-prompt, sweep 2-6; restart with --kv-unified, sweep 2-6
tools/run-rate3-reruns.sh      # restart with default flags, then 3 req/s three times in a row
```

**Result, the flags** (latency p95; `results/slo/native-nocacheprompt/`, `results/slo/native-kvunified/`):

| Rate (req/s) | Default | `--no-cache-prompt` | `--kv-unified` |
|---:|---:|---:|---:|
| 2 | 2.90 s | 2.82 s | 23.1 s (TTFT 21.4 s) |
| 3 | 4.36 s | 4.44 s | 36.9 s (TTFT 32.6 s) |
| 4 | 3.85 s | 3.75 s | stopped |
| 5 | 3.66 s | 3.54 s | |
| 6 | TTFT 1.06 s | 3.57 s | |

- **`--no-cache-prompt`** is within noise of the default and leaves the 3 req/s failure in place. At 6 req/s it passed, but the seeded schedule for that step happened to offer only 5.36 req/s, against 6.26 in the default sweep, so this is not a capacity gain.
- **`--kv-unified`** made requests queue for 15 to 30 s even at 2 req/s, as in Phase 1 (T9). The dashboard shows up to 100 requests waiting at the gateway while llama-server decodes 16. Not used.

**Result, the reruns at 3 req/s** (`results/slo/native-r3-{a,b,c}/`; same seed, so the same 269 requests each time):

| Run | Latency p50 | Latency p95 | TTFT p95 | SLOs |
|---|---:|---:|---:|---|
| a (fresh server) | 2.96 s | 3.80 s | 0.09 s | pass |
| b | 3.46 s | 4.15 s | 0.10 s | fail |
| c | 3.31 s | 4.02 s | 0.09 s | fail |

- **3 req/s sits on the 4 s line:** it passes only on a freshly started server, and fails once the server has been under load. With the offered traffic identical, the drift is the server's.
- **Per-step time falls as the batch grows.** From Prometheus, at about 10 sequences per decode step, a step takes about 26 ms (39 steps/s); at about 15 sequences, about 18 ms (55 steps/s). Latency for a 128-token answer follows step time, so 4 and 5 req/s finish faster than 3. The GPU compute engine is about 75% busy in both cases (4.1). The cause is not established: candidates are per-step overhead outside the GPU kernels and the GPU's clock behaviour at partial load. Neither was measured.

**Decision.** Default flags on both upstreams. Reported capacity stays at 1 req/s (pod) and 2 req/s (native), with 3 req/s native marked as marginal.

**Verify.** `summary.csv` rows match the printed lines in each `run.log`, and `run.json` holds the capacity under the corrected rule.


## Phase 5: CI/CD and write-up

**Goal:** every change is checked automatically (lint, unit tests, and a deployment of the real manifests on a fresh cluster), version tags publish the images, and the README states what was found. Scope and limits: DECISIONS D5.1.

### 5.1 Lint and unit tests

**What and why.** ruff for the Python code (settings in `pyproject.toml`), and pytest for the logic that the results depend on:

- `tests/test_openloop.py`: the capacity rule, including the native sweep from 4.4 (3 req/s fails, 4 and 5 pass, so capacity is 2, not 5; T28) and the SLO flags;
- `tests/test_loadgen.py`: the streaming parser against a fake server, including reasoning tokens (T16), HTTP errors and empty streams;
- `tests/test_dashboard.py`: the committed Grafana JSON must equal what `tools/make_dashboard.py` generates, so the two cannot drift;
- `deploy/gateway/tests/test_gateway.py`: the 6 gateway tests from 3.3.

**Commands:**

```bash
.venv-gateway/Scripts/python.exe -m pip install -r requirements-dev.txt   # adds pytest 9.2.0, ruff 0.17.8
.venv-gateway/Scripts/python.exe -m ruff check .      # All checks passed!
.venv-gateway/Scripts/python.exe -m pytest -q         # 15 passed
```

The first ruff run found 27 issues, mostly long lines and one-line `if x: return y` statements in `tools/gguf_meta.py` (rewritten). Long lines are allowed (`E501` ignored): PromQL and table rows read better unwrapped.

### 5.2 Smoke test on a throwaway cluster

**What and why.** The unit tests cannot show that the manifests work together. `tools/ci-smoke.sh` creates a separate kind cluster (`llm-ci`, from `deploy/ci/kind-ci.yaml`: no GPU, no host port, so it runs next to the main cluster) and deletes it at the end. GitHub's runners have no GPU, so `deploy/ci/fake_llama.py` (standard library only, run from a ConfigMap in the plain Python image) answers as `llama-server`: `/health`, `/metrics` and streamed chat completions. The gateway, Prometheus and Grafana manifests run unchanged. The script checks:

1. a server-side dry run of every manifest, the GPU server included (the API server validates them without running them);
2. through the gateway: health, 401 without a key, the request ID echoed, JSON and streamed answers;
3. the rate limit: 120 requests at once must see some 429s;
4. an open-loop run in the cluster with `tools/run-slo.sh` (2 and 5 req/s, 15 s each): capacity must be 5 req/s against the fake server;
5. Prometheus scrapes 3 pods (2 gateways and the server) and has gateway metrics.

**Commands:**

```bash
tools/ci-smoke.sh            # KEEP=1 leaves the cluster up for a look
#   burst of 120: 81 x 200, 39 x 429
#   rate  5.00/s  n=  75 err=  0  TTFT p95   0.01 s  latency p95   0.17 s    160.0 tok/s  PASS
#   llm-pods targets up: 3 (2 gateway + 1 llama-server)
#   SMOKE TEST PASSED
```

The first run stopped at the deploy step: on Windows `python3` is the Microsoft Store stub (T32).

**Result worth noting.** 81 of the 120 burst requests passed, not 60. Each of the two gateway replicas keeps its own token bucket in memory, so a key's real limit is the configured limit times the number of replicas. A shared limit would need a store both replicas use (for example Redis). It is recorded as a known limitation, not fixed.

**Concepts.**

- **Server-side dry run:** `kubectl apply --dry-run=server` sends the objects through the API server's validation and admission without storing them. It catches schema errors that a client-side check misses, but not runtime problems such as a missing device.
- **Test double:** a stand-in with the same interface as the real dependency. The fake server tests the plumbing (routing, auth, streaming, metrics), not the model.

### 5.3 The workflows

**What and why.**

- `.github/workflows/ci.yml`, on every push and pull request: job `test` (ruff, pytest) and then job `smoke` (installs kind v0.33.0, checking its SHA-256 against the release, then runs `tools/ci-smoke.sh`). These are the commands from 5.1 and 5.2.
- `.github/workflows/release.yml`, on a tag `v*`: builds the gateway and load generator images and pushes them to the GitHub Container Registry with the workflow's own token. The GPU image is not published: it bundles AMD's ROCm libraries and needs a local llama.cpp tarball (3.1).

Action versions are the ones already in use in the other repos (`actions/checkout@v7`, `actions/setup-python@v7`; v4 and v5 drew a Node 20 deprecation warning on the first run). Registry login uses plain `docker login`, with no third-party action.

**Verify.** Both files parse as YAML, and both kind download URLs answer 200. On GitHub (private repo, 2026-12-22) the first run failed on file permissions (T34); after the fix, `ci.yml` passes.


## Troubleshooting

Every problem hit so far, the symptom you would see, and the fix. Newest phase last.

| # | Symptom | Cause | Fix | Step |
|---|---|---|---|---|
| T1 | `git status` showed 2.8 GB staged after a commit; `.git` ballooned | `.gitignore` had `.venv/` but not `.venv-rocm/` | `git reset --soft HEAD~1`, add `.venv-*/` to `.gitignore`, `git reflog expire --expire=now --all && git gc --prune=now`, recommit. `.git` back to 143 KB. Lesson: run `git status --short \| head` and `du -sh .git` before every commit that adds a new folder | 1.1 |
| T2 | ROCm `llama-cli --list-devices` lists nothing; loading `ggml-hip.dll` fails with Windows error 126 | The release zip bundles the HIP runtime but not hipBLAS/rocBLAS | `pip install "rocm[libraries]==10.0.0"` into `.venv-rocm` from AMD's wheel index, then dot-source `tools/rocm-env.ps1` to put its DLL folders on PATH | 1.1 |
| T3 | `rocm-sdk path --bin` errors | That subcommand needs the `rocm[devel]` extra | Found the DLL folders by hand (`_rocm_sdk_libraries\bin`, `_rocm_sdk_core\bin`); hard-coded in `tools/rocm-env.ps1` | 1.1 |
| T4 | rocBLAS: `Cannot read ...TensileLibrary.dat ... for GPU arch : gfx1201` | Kernel library for the RX 9070 XT ships in a separate wheel | `pip install rocm-sdk-device-gfx1201==10.0.0` | 1.1 |
| T5 | `convert_hf_to_gguf.py`: `ModuleNotFoundError: No module named 'conversion'` | `python -I` (isolated mode) drops the script's own folder from `sys.path`, and the script imports a sibling package | Run it without `-I` (it is llama.cpp's own script from the release tag, not downloaded data) | 1.2 |
| T6 | llama-server log has no `offloaded N/N layers` line | Default log verbosity hides it | Start with `-lv 4` once to confirm offload | 1.4 |
| T7 | `llama-batched-bench -o jsonl`: unknown argument | Flag name differs from llama-bench | `--output-format jsonl` | 1.5 |
| T8 | First Vulkan runs much slower than later ones | Vulkan compiles shaders at first use of each batch shape | Warm up at the peak concurrency before measuring (`loadgen.py --warmup 2`) | 1.5 |
| T9 | 4 users get 200 tok/s after a 16-user run but 425 on a fresh server | llama-server keeps requests spread over the slots used before; `--kv-unified` made it worse (queueing) | Fresh server per concurrency level (`tools/run-baseline.ps1`, DECISIONS D1.3) | 1.5 |
| T10 | Installing lm_eval broke `transformers` in `.venv` | lm_eval upgraded `huggingface-hub` to 2.x | Separate `.venv-eval`; in `.venv`, reinstall `huggingface-hub<1.0` and remove `datasets`/`evaluate`; `pip check` clean | 2.3 |
| T11 | `eval-gsm8k.ps1` aborts at the first lm_eval warning | Windows PowerShell 5.1 turns native stderr into errors, and `$ErrorActionPreference='Stop'` makes them fatal | `$ErrorActionPreference='Continue'` in scripts that run Python tools | 2.3 |
| T12 | lm_eval crashes with `UnicodeEncodeError: 'charmap' codec` | Console code page is cp1252 and the results table prints a `↑` | `$env:PYTHONUTF8='1'` | 2.3 |
| T13 | `powershell -File script.ps1 -Quants A,B,C` from Git Bash: every level "done" in 1 s | With `-File`, a comma list arrives as one string `"A,B,C"`, not an array | Loop in bash and pass one value per call, or call the script with no list (use its default) | 2.3 |
| T14 | `sed: unknown option to s` while editing docs | The replacement text contained the character used as the `s` command delimiter | Use a delimiter that is not in the text, or an editor | 2.3 |
| T15 | Python `json.load` fails with `Expecting value: line 1 column 1` on llama-bench output | PowerShell 5.1 `Out-File -Encoding utf8` writes a byte-order mark | Read with `encoding="utf-8-sig"` | 2.4 |
| T16 | Load test against Qwen3.5: every request fails with `no content received`, yet the server log shows 128 tokens generated | Thinking models stream their output as `delta.reasoning_content`, and the load generator only counted `delta.content` | Count both (`bench/loadgen.py`). Earlier results are unaffected: Qwen3-4B-Instruct-2507 does not think | 2.6 |
| T17 | Runtime image build: `cp: -r not specified; omitting directory '/opt/rocm/lib/hipblaslt/library/gfx1201'` | hipBLASLt keeps its per-GPU kernels in a folder, rocBLAS in files | `cp -rL` for both kernel globs | 3.1 |
| T18 | The ROCm dev image is 29.1 GB unpacked; copying it into a kind node would take that much again | The `-full` image is the whole SDK | Multi-stage build: copy only the libraries llama-server links against (found with `ldd`) and the gfx1201 kernels; runtime image 1.29 GB | 3.1 |
| T19 | `ldd libggml-hip.so` in the dev image: `libhipblas.so.3 => not found` | `/opt/rocm/lib` is not on the dynamic linker's search path in that image (cmake found the libraries by absolute path) | Run `ldd` with `LD_LIBRARY_PATH=.:/opt/rocm/lib`; the runtime image sets `LD_LIBRARY_PATH=/opt/llama:/opt/rocm/lib` | 3.1 |
| T20 | Gateway tests: `prometheus_client ... Duplicated timeseries` | The tests reloaded the module to change settings, which registers the metrics a second time | Settings are read inside `create_app()`; metrics stay module-level; tests compare metric deltas | 3.3 |
| T21 | Streaming test: `httpx.StreamConsumed` | A fake `httpx.Response(content=...)` counts as already read, so streaming it again fails | The fake upstream returns `stream=httpx.ByteStream(...)`; real upstreams were never affected | 3.3 |
| T22 | `requirements.txt` pinned versions that were never checked (Claude's mistake: written from memory) | Pins should come from a real install | Installed into `.venv-gateway`, pinned what `pip freeze` reported (fastapi 0.168.4, uvicorn 0.58.0, httpx 0.29.0, prometheus-client 0.27.0) | 3.3 |
| T23 | Gateway pod logs flooded with `HTTP Request: GET http://llama-server:8080/health` | httpx logs every call at INFO, including the readiness probe's upstream check | `logging.getLogger("httpx").setLevel(logging.WARNING)`; the JSON access log covers requests | 3.3 |
| T24 | `results/k8s/k8s-*/summary.csv` had no header row | In `cmd | { [ -f f ] ... } >> f`, the shell creates `f` for `>>` before the test runs, so the "first level keeps the header" check always saw a file (Claude's mistake) | Test before the pipeline (`tools/run-k8s-baseline.sh`); both files rebuilt from the per-level logs | 3.4 |
| T25 | `ar: command not found` when listing the librocdxg package on Windows | Git for Windows has no binutils | Inspected the package inside the ROCm container with `dpkg -L` | 3.1 |
| T26 | `kind load docker-image` for the Prometheus and Grafana images: `content digest ... not found` | Both are multi-platform images. The likely cause is that Docker Desktop holds only the amd64 layers while the export asks for the full image index | Do not load them: the node pulls public images from Docker Hub itself (a fixed tag defaults to `imagePullPolicy: IfNotPresent`). Only locally built images are loaded | 4.2 |
| T27 | The GPU looked idle in Windows counters during a full load test (3D engine about 5%), and the first notes said the counters could not see ROCm (Claude's mistake) | Only the `3D` engine was checked; HIP kernels run on the `Compute 0` engine | Checked every engine type in Prometheus: Compute 0 reads 60 to 76% under load and 0% at idle, for the pod and the native server. Dashboard panel added; exporter and DECISIONS D4.1 corrected | 4.1 |
| T28 | Open-loop sweep reported native capacity 5 req/s although 3 req/s had failed (Claude's mistake) | The rule took the highest passing rate, not the highest rate with every lower rate passing | Rule fixed in `bench/openloop.py`; image rebuilt as `llm-loadgen:0.3`; `capacity_rps` in every `results/slo/*/run.json` recomputed from `summary.csv` (native 5 to 2) | 4.4 |
| T29 | `kubectl run -i --rm` for the load generator printed nothing | The pod can finish before `kubectl` attaches, and the output is lost | `kubectl run` without `-i`, then `kubectl logs -f` (`tools/run-slo.sh`) | 4.3 |
| T30 | The Grafana port-forward exited with code 1 after a dashboard change, and localhost:3000 stopped answering | `kubectl port-forward svc/...` attaches to one pod; the rollout replaced that pod | Start the port-forward again after every Grafana rollout | 4.2 |
| T31 | Error-ratio panel showed "No data" during clean runs, then a y axis up to 10000% | `errors / total` has no series when there are no errors; with the series flat at 0, Grafana's automatic y range ran to 10000% | Query `1 - ok / total`; fixed y range 0 to 5% (`axis=` in `tools/make_dashboard.py`) | 4.2 |
| T32 | `tools/ci-smoke.sh` stopped at the deploy step with `Python was not found; run without arguments to install from the Microsoft Store` (exit 49) | On Windows, `python3` on PATH is the Store's placeholder, so `command -v python3` finds it | Pick the first interpreter that actually runs (`python3 -c ''`, then `python`) | 5.2 |
| T33 | `git diff` warned `CRLF will be replaced by LF` for `.sh` and `.py` files edited by a Python script (Claude's mistake; caught before any script broke) | `Path.write_text` on Windows writes CRLF; bash fails on `\r` | Rewrote the files with LF; `make_dashboard.py` writes with `newline="\n"`; `.gitattributes` also pins `*.yml`, `*.json` and `*.toml` to LF | 5.1 |
| T34 | First GitHub Actions run: smoke job failed with `tools/ci-smoke.sh: Permission denied` (exit 126) | Git on Windows recorded the shell scripts as mode 100644; Git Bash runs them anyway, Linux does not | `git update-index --chmod=+x tools/*.sh` | 5.3 |
| T35 | The PC had 0.9 GiB of RAM left while Gemma worked on one task; its server held 16.9 GiB | llama-server keeps up to 32 copies of the sliding-window cache per slot in normal memory. Glimmer's are 78 MiB each; Gemma's are estimated at close to 0.5 GiB | Stopped the server, set `-ctxcp 4`; `agentbench/phase7.py` now stops a run below 2 GiB free | 7 |
| T36 | Stock gpt-oss at 64K wrote 39 tok/s | The 16-bit cache did not fit: 1.7 GiB went to shared memory, with no warning. Seen in the Windows counter `GPU Process Memory, Shared Usage` | 8-bit cache (`-ctk q8_0 -ctv q8_0`): 0.2 GiB shared, 87 tok/s | 7 |
| T37 | The Ollama file of gpt-oss has no chat template | Ollama keeps the template outside the GGUF | `--chat-template-file` with the template that ships with llama.cpp, for both gpt-oss models. Found by reading the file header before the first run | 7 |
| T38 | Glimmer 1.5 pictures need a newer llama.cpp than b13468 | Support was merged about 8 hours after that build | b13718 in `vendor/rocm-vision`. Found by comparing the merge date with the build before downloading | 9 |
| T39 | A projector file named `Muse-Glimmer-1.5` is marked as the 1.0 type | Seen in the file header (`clip.vision.projector_type`). It would probably load and place image parts wrongly, without an error; not tried | Used unsloth's file, marked `muse-glimmer-1.5` | 9 |
| T40 | Document numbers misread (4.97 as 4.7, "half" as "20%") with no sign of doubt | The default of 1,024 tokens per picture shrinks a full page too far | `--image-max-tokens 2048` | 9 |
| T41 | After the first picture, text is read at 510 to 580 tok/s instead of 1,380 | Projector on the card with 1,024 tokens per picture; cause not found. Not seen at 2,048 or with the projector on the CPU | Use 2,048, or restart the server | 9 |
| T42 | First website screenshots had the navigation bar over the headings (Claude's mistake; caught before any scored run) | The views were scrolled to the start of an element, which puts it under the floating bar | One scroll offset per view in `agentbench/phase9_views.json`, and every picture checked by eye | 9 |
