#Requires -Version 5.1
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$dev = Join-Path $root 'runtime\sandbox\dev-ssh'
$media = Join-Path $dev 'media'
$python = Join-Path $root '.venv\Scripts\python.exe'
& (Join-Path $PSScriptRoot 'Initialize-NeuroBuildDevKey.ps1')
& $python -B (Join-Path $PSScriptRoot 'stage_dev_packages.py')
if ($LASTEXITCODE) { throw 'Could not verify and stage the offline Ubuntu packages.' }
& $python -B (Join-Path $PSScriptRoot 'prepare_guest_media.py') --stage
if ($LASTEXITCODE) { throw 'Could not verify the BIM bootstrap files.' }
foreach ($dir in @($dev, $media)) {
    if ((Test-Path -LiteralPath $dir) -and ((Get-Item -Force -LiteralPath $dir).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Unexpected reparse point: $dir"
    }
}
[IO.Directory]::CreateDirectory($media) | Out-Null
$build = Join-Path $dev ('build-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $build -ErrorAction Stop | Out-Null
try {
    & $python -B (Join-Path $PSScriptRoot 'stage_dev_dvd.py') $build
    if ($LASTEXITCODE) { throw 'Dev DVD staging failed.' }
    $iso = & (Join-Path $PSScriptRoot 'Write-NeuroBuildUdf.ps1') -Stage $build -Media $media -Prefix 'nb-devssh' -VolumeLabel 'NB_DEVSSH'
    $record = [ordered]@{path=$iso.Path; sha256=$iso.SHA256; bytes=$iso.Bytes; volume='NB_DEVSSH'}
    $metadata = Join-Path $dev 'media.json'
    $tmp = Join-Path $build 'media.json'
    [IO.File]::WriteAllText($tmp,($record | ConvertTo-Json),[Text.UTF8Encoding]::new($false))
    if ([IO.File]::Exists($metadata)) {
        if ((Get-Item -LiteralPath $metadata -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected manifest link.' }
        [IO.File]::Replace($tmp,$metadata,[System.Management.Automation.Language.NullString]::Value)
    } else { [IO.File]::Move($tmp,$metadata) }
    [pscustomobject]$record
} finally {
    $item = Get-Item -LiteralPath $build -Force
    if ($item.Parent.FullName -eq $dev -and $item.Name -match '^build-[0-9a-f]{32}$' -and
        !($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        Remove-Item -LiteralPath $item.FullName -Recurse -Force
    }
}
