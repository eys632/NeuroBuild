# Run via a separate powershell.exe -NoProfile -File, never dot-source.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '../..')).Path
$bin = Join-Path $root '.tools/ollama-v0.40.21/ollama.exe'
$models = Join-Path $root 'runtime/ollama/models'
if (-not (Test-Path -LiteralPath $bin -PathType Leaf) -or
    -not (Test-Path -LiteralPath $models -PathType Container)) { throw 'Local Ollama or model store unavailable' }
if ([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners().Port -contains 11506) {
    throw 'Port 11506 in use'
}
$lab = Join-Path $root 'runtime/foundations/08/transport'
$service = Join-Path $lab ('service-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $service | Out-Null
$env:USERPROFILE = $service
$env:HOME = $service
$env:TEMP = $service
$env:TMP = $service
$env:CUDA_CACHE_PATH = Join-Path $service 'cuda'
$env:OLLAMA_HOST = '127.0.0.1:11506'
$env:OLLAMA_MODELS = $models
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_CONTEXT_LENGTH = '16384'
$env:OLLAMA_DEBUG_LOG_REQUESTS = '0'
$p = Start-Process -FilePath $bin -ArgumentList 'serve' -WorkingDirectory $service -WindowStyle Hidden -RedirectStandardOutput (Join-Path $service 'out.log') -RedirectStandardError (Join-Path $service 'err.log') -PassThru
$p.Id | Set-Content -LiteralPath (Join-Path $service 'pid.txt')
Write-Output "$service $($p.Id)"
