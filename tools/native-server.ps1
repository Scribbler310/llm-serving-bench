# Long-running native Windows llama-server for Phase 4 (second upstream, DECISIONS D3.2).
# Same model and flags as the GPU pod (deploy/k8s/llama-server.yaml), bound to 127.0.0.1:8090.
# Usage (repo root): powershell -ExecutionPolicy Bypass -File tools/native-server.ps1 [-Quant Q4_K_M] [-Port 8090] [-Extra '--kv-unified']
param([string]$Quant = 'Q4_K_M', [int]$Port = 8090, [string[]]$Extra = @())
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent; Set-Location $repo
if ((ollama ps | Measure-Object -Line).Lines -gt 1) { throw "Ollama has a model loaded; stop it first (ollama stop <model>)." }
. "$PSScriptRoot/rocm-env.ps1"
$model = "models/gguf/qwen3-4b-instruct-2507-$Quant.gguf"
& vendor/rocm/llama-server.exe -m $model -dev ROCm0 -ngl 99 -fa on -c 32768 -np 16 --metrics --host 127.0.0.1 --port $Port @Extra
