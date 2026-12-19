# Phase 2 speed sweep: llama-bench (pp512, tg128) plus the concurrency harness for every quant,
# on the ROCm build (the serving backend, DECISIONS D1.2).
# Usage (repo root): powershell -ExecutionPolicy Bypass -File tools/quant-speed.ps1
param(
    [string[]]$Quants = @('BF16', 'F16', 'Q8_0', 'Q6_K', 'Q5_K_M', 'Q4_K_M', 'IQ4_XS', 'Q3_K_M'),
    [int]$Reps = 5,
    [switch]$SkipConcurrency
)
$ErrorActionPreference = 'Continue'
$repo = Split-Path $PSScriptRoot -Parent; Set-Location $repo
$out = 'results/quant/llama-bench'; New-Item -ItemType Directory -Force $out | Out-Null
foreach ($q in $Quants) {
    $old = $env:PATH; . "$PSScriptRoot/rocm-env.ps1" | Out-Null
    Write-Host "== llama-bench $q"
    & vendor/rocm/llama-bench.exe -m "models/gguf/qwen3-4b-instruct-2507-$q.gguf" -dev ROCm0 -ngl 99 -fa 1 -p 512 -n 128 -r $Reps -o json 2>$null |
        Out-File -Encoding utf8 "$out/rocm-$q.json"
    $env:PATH = $old
    if (-not $SkipConcurrency) {
        Write-Host "== concurrency $q"
        & powershell -NoProfile -ExecutionPolicy Bypass -File "$PSScriptRoot/run-baseline.ps1" -Backend rocm -Quant $q -OutDir results/quant/concurrency 2>&1 |
            Select-String 'c=' | ForEach-Object { Write-Host $_.Line }
    }
}
