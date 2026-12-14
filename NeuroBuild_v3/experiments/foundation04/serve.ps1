# Run in a new PowerShell process. No user/system environment changes.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$bin = Join-Path $root '.tools/ollama-v0.40.21/ollama.exe'
$lab = Join-Path $root 'runtime/foundations/04'
if (Get-NetTCPConnection -LocalPort 11504 -State Listen -ErrorAction SilentlyContinue) {throw '11504 in use'}
$service = Join-Path $lab ('service-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $service | Out-Null
$env:USERPROFILE = $service
$env:TMP = $service
$env:TEMP = $service
$env:CUDA_CACHE_PATH = Join-Path $service 'cuda'
$env:OLLAMA_HOST = '127.0.0.1:11504'
$env:OLLAMA_MODELS = Join-Path $root 'runtime/ollama/models'
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_CONTEXT_LENGTH = '16384'
$env:OLLAMA_DEBUG_LOG_REQUESTS = '0'
$p = Start-Process -FilePath $bin -ArgumentList 'serve' -WorkingDirectory $service -WindowStyle Hidden -RedirectStandardOutput (Join-Path $service 'out.log') -RedirectStandardError (Join-Path $service 'err.log') -PassThru
$p.Id | Set-Content (Join-Path $service 'pid.txt')
Write-Output "$service $($p.Id)"
