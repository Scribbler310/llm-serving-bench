# Map every Ollama model to the GGUF blob file(s) it uses, then read each blob's metadata.
# Read-only. Usage (from repo root): powershell -ExecutionPolicy Bypass -File tools/ollama-blobs.ps1
$root = "$env:USERPROFILE\.ollama\models"
$rows = @()
# Models pulled from the registry: their manifest lists the blob digests.
Get-ChildItem "$root\manifests" -Recurse -File | ForEach-Object {
    $name = $_.FullName.Replace("$root\manifests\registry.ollama.ai\library\", '').Replace('\', ':')
    $j = Get-Content $_.FullName -Raw | ConvertFrom-Json
    foreach ($l in $j.layers) {
        if ($l.mediaType -match 'model$|projector$') {
            $rows += [pscustomobject]@{ Model = $name; Kind = $l.mediaType.Split('.')[-1]; Blob = "$root\blobs\" + $l.digest.Replace(':', '-') }
        }
    }
}
# Models created locally from a Modelfile: 'ollama show --modelfile' prints the blob path on FROM lines.
$known = $rows.Model | Sort-Object -Unique
foreach ($m in (ollama list | Select-Object -Skip 1 | ForEach-Object { ($_ -split '\s+')[0] })) {
    if ($known -contains $m) { continue }
    (ollama show $m --modelfile) | Select-String '^FROM (.+)$' | ForEach-Object {
        $rows += [pscustomobject]@{ Model = $m; Kind = 'from'; Blob = $_.Matches[0].Groups[1].Value.Trim() }
    }
}
$rows | Format-Table -AutoSize
python -I "$PSScriptRoot\gguf_meta.py" @($rows.Blob | Sort-Object -Unique)
