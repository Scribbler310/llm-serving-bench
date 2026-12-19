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
- Phase 2: Quantization sweep (not started)
- Phase 3: Kubernetes (not started)
- Phase 4: Observability and load (not started)
- Phase 5: CI/CD and write-up (not started)
- Troubleshooting (filled in as problems come up)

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

Decision D1.1 (DECISIONS.md): **Vulkan is the serving backend.** ROCm stays as a comparison point.

**Verify.** Re-run `tools/backend-compare.ps1`. The numbers should land within a few percent of the table, unless the driver or the build changed.

**Concepts.**

- **pp vs tg:** `pp512` is prompt processing, reading 512 input tokens in one batch. It is compute-bound and drives *time to first token*. `tg128` is token generation, producing 128 tokens one at a time. Each token reads every weight once, so it is memory-bandwidth-bound and drives *how fast text streams*. Chat feels fast when tg is high. Long prompts (documents, RAG) feel fast when pp is high.
- **`-ngl 99`:** offload up to 99 layers (all of them) to the GPU. **`-fa 1`:** flash attention, a fused attention kernel that saves memory and time.
- **Why quantization speeds up generation:** fewer bytes per weight means fewer bytes to read per token. Q4_K_M is 3.2x smaller than BF16 and 2.7x faster at generation here.
