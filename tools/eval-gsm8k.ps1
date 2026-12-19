# GSM8K task score for one or more quants: start llama-server (ROCm), run lm-evaluation-harness
# against its OpenAI-compatible chat endpoint, stop the server.
# Usage (repo root): powershell -ExecutionPolicy Bypass -File tools/eval-gsm8k.ps1 -Quants Q4_K_M -Limit 0   (0 = full 1,319-question test set)
param([string[]]$Quants = @('Q4_K_M'), [int]$Limit = 0, [int]$Port = 8080, [string]$OutDir = 'results/quality/gsm8k')
$ErrorActionPreference = 'Continue'   # lm_eval logs warnings to stderr; 'Stop' would abort on them in PowerShell 5.1
$repo = Split-Path $PSScriptRoot -Parent; Set-Location $repo
. "$PSScriptRoot/rocm-env.ps1"
$env:PYTHONUTF8 = '1'   # lm_eval prints Unicode (e.g. arrows); the Windows console code page cannot encode it
New-Item -ItemType Directory -Force $OutDir, results/raw | Out-Null
foreach ($q in $Quants) {
    $flags = @('-m', "models/gguf/qwen3-4b-instruct-2507-$q.gguf", '-dev', 'ROCm0', '-ngl', '99', '-fa', 'on',
               '-c', '65536', '-np', '16', '--host', '127.0.0.1', '--port', "$Port")
    $p = Start-Process vendor/rocm/llama-server.exe -ArgumentList $flags -PassThru -NoNewWindow `
        -RedirectStandardError "results/raw/server-gsm8k-$q.log" -RedirectStandardOutput "results/raw/server-gsm8k-$q.out"
    try {
        for ($i = 0; $i -lt 120; $i++) { try { if ((Invoke-RestMethod "http://127.0.0.1:$Port/health" -TimeoutSec 2).status -eq 'ok') { break } } catch {}; Start-Sleep 1 }
        $lim = if ($Limit -gt 0) { @('--limit', "$Limit") } else { @() }
        $t = Measure-Command {
            & .venv-eval/Scripts/lm_eval.exe --model local-chat-completions `
                --model_args "model=qwen3-4b-$q,base_url=http://127.0.0.1:$Port/v1/chat/completions,num_concurrent=16,max_retries=3,tokenized_requests=False" `
                --tasks gsm8k --num_fewshot 5 --apply_chat_template --fewshot_as_multiturn `
                --gen_kwargs "temperature=0,max_gen_toks=512" @lim --seed 1234 `
                --output_path "$OutDir/$q" 2>&1 | Out-File -Encoding utf8 "results/raw/lm_eval-$q.log"
        }
        Write-Host ("{0,-7} done in {1:N0} s" -f $q, $t.TotalSeconds)
        Select-String -Path "results/raw/lm_eval-$q.log" -Pattern '\|gsm8k|exact_match' | ForEach-Object { Write-Host $_.Line }
    }
    finally { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue; Start-Sleep 2 }
}
