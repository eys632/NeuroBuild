#Requires -Version 5.1
[CmdletBinding()]
param()

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$media = Join-Path $project 'runtime\sandbox\media'
$stage = Join-Path $media 'guest-bootstrap'
$python = Join-Path $project '.venv\Scripts\python.exe'

& $python -B (Join-Path $PSScriptRoot 'prepare_guest_media.py') --stage
if ($LASTEXITCODE) { throw 'Guest media staging failed. The bootstrap ISO was not published.' }

& (Join-Path $PSScriptRoot 'Write-NeuroBuildUdf.ps1') -Stage $stage -Media $media `
    -Prefix 'neurobuild-bootstrap' -VolumeLabel 'NEUROBUILD_BOOTSTRAP'
