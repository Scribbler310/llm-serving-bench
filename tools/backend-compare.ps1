# Compare llama.cpp Vulkan vs ROCm backends with llama-bench on the same GGUFs and flags.
# Usage (repo root): powershell -ExecutionPolicy Bypass -File tools/backend-compare.ps1 [-Reps 5]
param([int]$Reps = 5)
$repo = Split-Path $PSScriptRoot -Parent; Set-Location $repo
$out = 'results/backend'; New-Item -ItemType Directory -Force $out | Out-Null
$models = Get-ChildItem models/gguf/qwen3-4b-instruct-2507-*.gguf | Where-Object Name -match 'BF16|Q4_K_M'
# Same flags for both: all layers on GPU, flash attention on, 512-token prompt, 128 generated tokens.
$common = @('-ngl', '99', '-fa', '1', '-p', '512', '-n', '128', '-r', "$Reps", '-o', 'json')
foreach ($m in $models) {
    $q = ($m.BaseName -split '-')[-1]
    Write-Host "== Vulkan $q"; & vendor/vulkan/llama-bench.exe -m $m.FullName -dev Vulkan0 @common | Out-File -Encoding utf8 "$out/vulkan-$q.json"
    Write-Host "== ROCm $q"
    $old = $env:PATH; . "$PSScriptRoot/rocm-env.ps1"
    & vendor/rocm/llama-bench.exe -m $m.FullName -dev ROCm0 @common | Out-File -Encoding utf8 "$out/rocm-$q.json"
    $env:PATH = $old
}
