# Perplexity of every quant on the WikiText-2 raw test set (ROCm build, full GPU offload).
# Usage (repo root): powershell -ExecutionPolicy Bypass -File tools/perplexity.ps1
param([string[]]$Quants = @('BF16', 'F16', 'Q8_0', 'Q6_K', 'Q5_K_M', 'Q4_K_M', 'IQ4_XS', 'Q3_K_M'), [int]$Ctx = 512)
$repo = Split-Path $PSScriptRoot -Parent; Set-Location $repo
. "$PSScriptRoot/rocm-env.ps1"
$out = 'results/quality'; New-Item -ItemType Directory -Force $out, results/raw | Out-Null
$rows = @()
foreach ($q in $Quants) {
    $log = "results/raw/ppl-$q.log"
    $t = Measure-Command {
        & vendor/rocm/llama-perplexity.exe -m "models/gguf/qwen3-4b-instruct-2507-$q.gguf" -f data/wikitext-2-raw/wiki.test.raw -dev ROCm0 -ngl 99 -fa on -c $Ctx 2>&1 | Out-File -Encoding utf8 $log
    }
    $m = Select-String -Path $log -Pattern 'Final estimate: PPL = ([\d.]+) \+/- ([\d.]+)' | Select-Object -Last 1
    $ppl = if ($m) { [double]$m.Matches[0].Groups[1].Value } else { [double]::NaN }
    $err = if ($m) { [double]$m.Matches[0].Groups[2].Value } else { [double]::NaN }
    $rows += [pscustomobject]@{ quant = $q; ctx = $Ctx; ppl = $ppl; ppl_err = $err; seconds = [math]::Round($t.TotalSeconds) }
    Write-Host ("{0,-7} PPL {1:N4} +/- {2:N4}  ({3:N0} s)" -f $q, $ppl, $err, $t.TotalSeconds)
}
$rows | Export-Csv -NoTypeInformation -Encoding utf8 "$out/perplexity.csv"
