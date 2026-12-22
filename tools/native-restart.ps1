# Restart the native llama-server (tools/native-server.ps1) with extra flags and wait until healthy.
# Stops only llama-server processes listening on the given port.
# Usage: powershell -ExecutionPolicy Bypass -File tools/native-restart.ps1 [-Port 8090] [-Extra '--kv-unified']
param([int]$Port = 8090, [string[]]$Extra = @())
$repo = Split-Path $PSScriptRoot -Parent
$conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
foreach ($c in $conn) { Stop-Process -Id $c.OwningProcess -Force -ErrorAction SilentlyContinue }
Start-Sleep 3
$args = @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', "$repo\tools\native-server.ps1", '-Port', "$Port")
if ($Extra.Count) { $args += '-Extra'; $args += ($Extra -join ',') }
$tag = if ($Extra.Count) { ($Extra -join '') -replace '[^a-z0-9]', '' } else { 'default' }
Start-Process powershell -ArgumentList $args -WindowStyle Hidden -RedirectStandardError "$repo\results\raw\native-server-$tag.log" -RedirectStandardOutput "$repo\results\raw\native-server-$tag.out"
for ($i = 0; $i -lt 120; $i++) {
    try { if ((Invoke-RestMethod "http://127.0.0.1:$Port/health" -TimeoutSec 2).status -eq 'ok') { "healthy after $i s ($tag)"; exit 0 } } catch {}
    Start-Sleep 1
}
throw "native server did not become healthy"
