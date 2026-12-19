# Dot-source this before running the ROCm llama.cpp build:  . .\tools\rocm-env.ps1
# The official win-rocm zip bundles ggml-hip.dll plus the HIP runtime, but not hipBLAS/rocBLAS.
# Those come from AMD's ROCm Python wheels installed in .venv-rocm (see GUIDE step 1.1).
$repo = Split-Path $PSScriptRoot -Parent
$sp = Join-Path $repo '.venv-rocm\Lib\site-packages'
$env:PATH = "$sp\_rocm_sdk_libraries\bin;$sp\_rocm_sdk_core\bin;$env:PATH"
Write-Host "ROCm libraries added to PATH for this session."
