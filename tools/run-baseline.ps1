# Baseline sweep for one backend + quant. Each concurrency level runs on a FRESHLY STARTED
# llama-server, because a server that has served a higher concurrency spreads later requests
# across many slots and runs slower (see GUIDE step 1.5 and DECISIONS D1.3).
# Usage (repo root): powershell -ExecutionPolicy Bypass -File tools/run-baseline.ps1 -Backend rocm -Quant BF16
param(
    [ValidateSet('vulkan', 'rocm')][string]$Backend = 'rocm',
    [string]$Quant = 'BF16',
    [int[]]$Levels = @(1, 4, 8, 16),
    [int]$Slots = 16,
    [int]$CtxPerSlot = 2048,
    [int]$Port = 8080,
    [string]$OutDir = 'results/baseline',
    [string[]]$Extra = @(),          # extra llama-server flags, e.g. -Extra '--kv-unified'
    [string]$Label = '',
    [string]$ModelPath = ''          # any GGUF, opened read-only (e.g. an Ollama blob); overrides -Quant's file
)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent; Set-Location $repo
if ((ollama ps | Measure-Object -Line).Lines -gt 1) { throw "Ollama has a model loaded; stop it first (ollama stop <model>)." }
$model = if ($ModelPath) { $ModelPath } else { "models/gguf/qwen3-4b-instruct-2507-$Quant.gguf" }
if (-not (Test-Path $model)) { throw "model not found: $model" }
$dev = if ($Backend -eq 'rocm') { 'ROCm0' } else { 'Vulkan0' }
if ($Backend -eq 'rocm') { . "$PSScriptRoot/rocm-env.ps1" }
$ctx = $Slots * $CtxPerSlot
$flags = @('-m', $model, '-dev', $dev, '-ngl', '99', '-fa', 'on', '-c', "$ctx", '-np', "$Slots", '--metrics', '--host', '127.0.0.1', '--port', "$Port") + $Extra
$label = if ($Label) { $Label } else { "$Backend-$($Quant.ToLower())" }
$dest = Join-Path $OutDir $label
if (Test-Path $dest) { Remove-Item -Recurse -Force $dest }
New-Item -ItemType Directory -Force results/raw, $dest | Out-Null
$cmd = "vendor/$Backend/llama-server.exe " + ($flags -join ' ')
foreach ($c in $Levels) {
    $log = "results/raw/server-$label-c$c.log"
    $p = Start-Process -FilePath "vendor/$Backend/llama-server.exe" -ArgumentList $flags -PassThru -NoNewWindow -RedirectStandardError $log -RedirectStandardOutput "$log.out"
    try {
        $ready = $false
        for ($i = 0; $i -lt 120; $i++) {
            try { if ((Invoke-RestMethod "http://127.0.0.1:$Port/health" -TimeoutSec 2).status -eq 'ok') { $ready = $true; break } } catch {}
            Start-Sleep 1
        }
        if (-not $ready) { throw "server did not become healthy; see $log" }
        $vram = (Get-Counter '\GPU Adapter Memory(*)\Dedicated Usage').CounterSamples | Sort-Object CookedValue -Descending | Select-Object -First 1
        "c=$c {0:N2}" -f ($vram.CookedValue / 1e9) | Out-File -Append -Encoding ascii "$dest/vram_gb.txt"
        & .venv/Scripts/python.exe -I bench/loadgen.py --url "http://127.0.0.1:$Port" --label $label --out $OutDir --concurrency $c --warmup 2 --append --server-flags $cmd
    }
    finally {
        Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
        Start-Sleep 2
    }
}
