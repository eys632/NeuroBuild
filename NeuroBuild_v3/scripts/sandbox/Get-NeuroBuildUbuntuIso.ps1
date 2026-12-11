[CmdletBinding()]
param(
    [switch]$Download,
    [switch]$VerifyOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$imageName = 'ubuntu-24.04.5-live-server-amd64.iso'
$imageBytes = 4080486400L
$imageHash = '97f3d7ffb032c3eb3b23d2c8be9cc76e60c2c1f2c0146ba5ba9fe01cafae0fd8'
$signingKey = '843938DF228D22F7B3742BC0D94AA3F0EFE21092'
$release = 'https://releases.ubuntu.com/24.04'
$keyName = 'Ubuntu-CD-Image-Key.asc'
$keyUrl = 'https://keyserver.ubuntu.com/pks/lookup?op=get&search=0x' + $signingKey

if ([bool]$Download -eq [bool]$VerifyOnly) {
    throw 'Specify exactly one of -Download (after approval) or -VerifyOnly (no network).'
}

function Assert-LocalDirectory($path, [switch]$Create) {
    if (-not (Test-Path -LiteralPath $path)) {
        if (-not $Create) { throw "Required directory is missing: $path" }
        [void][IO.Directory]::CreateDirectory($path)
    }
    $item = Get-Item -LiteralPath $path -Force
    if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Expected a regular local directory: $path"
    }
}

function Get-LocalFile($path) {
    if (-not (Test-Path -LiteralPath $path)) { return }
    $item = Get-Item -LiteralPath $path -Force
    if ($item.PSIsContainer -or $item.LinkType -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Expected a regular local file: $path"
    }
    return $item
}

function Get-GpgExecutable {
    $gpg = Get-Command gpg.exe -CommandType Application -ErrorAction SilentlyContinue
    if ($gpg) { return $gpg.Source }
    $git = Get-Command git.exe -CommandType Application -ErrorAction SilentlyContinue
    if ($git) {
        $candidate = Join-Path (Split-Path (Split-Path $git.Source)) 'usr\bin\gpg.exe'
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { return $candidate }
    }
    throw 'GnuPG is required to verify the Canonical signature. Git for Windows includes gpg.exe.'
}

function Receive-Metadata($curl, $url, $destination, $scratch) {
    $filename = Split-Path -Leaf $destination
    $temporary = Join-Path $scratch $filename
    & $curl -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' `
        --connect-timeout 20 --max-time 120 --max-filesize 65536 --output $temporary --url $url
    if ($LASTEXITCODE -ne 0) { throw "Download failed for $filename (curl exit $LASTEXITCODE)." }
    return $temporary
}

function Assert-BoundedFile($path, [long]$maximum) {
    $item = Get-LocalFile $path
    if (-not $item -or $item.Length -lt 1 -or $item.Length -gt $maximum) {
        throw "Missing or invalid verification file: $path"
    }
}

function Confirm-SignedChecksum($gpg, $gpgHome, $keyFile, $signature, $sums) {
    Assert-BoundedFile $keyFile 65536
    Assert-BoundedFile $signature 65536
    Assert-BoundedFile $sums 65536
    # Git for Windows GnuPG uses an MSYS path for its home directory.
    $common = @('--no-options', '--batch', '--no-autostart', '--no-auto-key-retrieve', '--homedir', '.')
    Push-Location -LiteralPath $gpgHome
    try {
        & $gpg @common --import $keyFile
        if ($LASTEXITCODE -ne 0) { throw 'Could not import the Canonical public signing key.' }
        $status = @(& $gpg @common --status-fd 1 --verify $signature $sums)
        $gpgExit = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    $valid = @($status | Where-Object {
        $parts = $_ -split '\s+'
        $parts.Length -ge 3 -and $parts[0] -eq '[GNUPG:]' -and $parts[1] -eq 'VALIDSIG' -and
            ($parts[2] -eq $signingKey -or $parts[-1] -eq $signingKey)
    })
    if ($gpgExit -ne 0 -or $valid.Count -lt 1) {
        throw 'Canonical checksum signature did not match the pinned signing key.'
    }
    $namePattern = [regex]::Escape($imageName)
    $matchesForImage = @([IO.File]::ReadAllLines($sums) | Where-Object { $_ -match "^[0-9a-fA-F]{64} [ *]$namePattern`$" })
    if ($matchesForImage.Count -ne 1 -or $matchesForImage[0].Substring(0, 64) -ine $imageHash) {
        throw 'Signed checksums do not match the pinned Ubuntu release.'
    }
}

function Confirm-ImageHash($path) {
    $item = Get-LocalFile $path
    if (-not $item -or $item.Length -ne $imageBytes) { throw "Expected an ISO of $imageBytes bytes: $path" }
    $digest = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
    if ($digest -ine $imageHash) { throw "ISO SHA-256 does not match the pinned release: $path" }
}

$projectRoot = (Get-Item -LiteralPath (Join-Path $PSScriptRoot '..\..') -Force).FullName
Assert-LocalDirectory $projectRoot
$runtime = Join-Path $projectRoot 'runtime'
$sandbox = Join-Path $runtime 'sandbox'
$media = Join-Path $sandbox 'media'
$metadata = Join-Path $media 'ubuntu-24.04.5-verification'
$image = Join-Path $media $imageName
$partial = "$image.part"
$marker = "$partial.sha256"
$mutex = [Threading.Mutex]::new($false, 'Local\NeuroBuild-UbuntuIso-24-04-5')
$locked = $false
$scratch = $null
try {
    try { $locked = $mutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $locked = $true }
    if (-not $locked) { throw 'Another NeuroBuild Ubuntu ISO operation is in progress.' }
    Assert-LocalDirectory $runtime -Create:$Download
    Assert-LocalDirectory $sandbox -Create:$Download
    Assert-LocalDirectory $media -Create:$Download

    $existingImage = Get-LocalFile $image
    if ($existingImage -and $existingImage.Length -ne $imageBytes) {
        throw "Existing ISO has the wrong size. It was left in place: $image"
    }
    if ($VerifyOnly -and -not $existingImage) { throw "ISO is missing: $image" }
    $existingPart = Get-LocalFile $partial
    $existingMarker = Get-LocalFile $marker
    if ($Download -and -not $existingImage -and ($existingPart -or $existingMarker)) {
        if (-not $existingMarker -or $existingMarker.Length -ne $imageHash.Length -or
            [IO.File]::ReadAllText($marker) -cne $imageHash) {
            throw "A partial file or marker does not belong to this download. It was left in place: $partial"
        }
        if ($existingPart -and $existingPart.Length -gt $imageBytes) {
            throw "Partial file exceeds the pinned image size. It was left in place: $partial"
        }
    }

    Assert-LocalDirectory $metadata -Create:$Download
    $gpg = Get-GpgExecutable
    $scratch = Join-Path $media ('.verify-' + [guid]::NewGuid().ToString('N'))
    Assert-LocalDirectory $scratch -Create
    $keyring = Join-Path $scratch 'gnupg'
    Assert-LocalDirectory $keyring -Create

    $curl = $null
    if ($Download) { $curl = (Get-Command curl.exe -CommandType Application -ErrorAction Stop).Source }
    $verification = [ordered]@{ 'SHA256SUMS' = "$release/SHA256SUMS"; 'SHA256SUMS.gpg' = "$release/SHA256SUMS.gpg"; $keyName = $keyUrl }
    $files = @{}
    $pending = @{}
    foreach ($name in $verification.Keys) {
        $destination = Join-Path $metadata $name
        $files[$name] = $destination
        if (-not (Get-LocalFile $destination)) {
            if ($VerifyOnly) { throw "Verification metadata is missing: $destination" }
            $files[$name] = Receive-Metadata $curl $verification[$name] $destination $scratch
            $pending[$name] = $destination
        }
    }
    Confirm-SignedChecksum $gpg $keyring $files[$keyName] $files['SHA256SUMS.gpg'] $files['SHA256SUMS']
    foreach ($name in $pending.Keys) { [IO.File]::Move($files[$name], $pending[$name]) }

    if ($existingImage) {
        Confirm-ImageHash $image
    } else {
        if (-not $existingMarker) {
            $stream = [IO.File]::Open($marker, [IO.FileMode]::CreateNew)
            try {
                $bytes = [Text.Encoding]::ASCII.GetBytes($imageHash)
                $stream.Write($bytes, 0, $bytes.Length)
            } finally { $stream.Dispose() }
        }
        if (-not $existingPart -or $existingPart.Length -lt $imageBytes) {
            if (-not $existingPart) {
                $stream = [IO.File]::Open($partial, [IO.FileMode]::CreateNew)
                $stream.Dispose()
            }
            & $curl -q --fail --show-error --location --proto '=https' --proto-redir '=https' `
                --connect-timeout 20 --max-time 5400 --max-filesize $imageBytes --continue-at - `
                --output $partial --url "$release/$imageName"
            if ($LASTEXITCODE -ne 0) { throw "ISO download interrupted (curl exit $LASTEXITCODE). Run -Download again to resume." }
        }
        Confirm-ImageHash $partial
        [IO.File]::Move($partial, $image)
        Remove-Item -LiteralPath $marker -Force
    }

    [pscustomobject]@{ Path = $image; Bytes = $imageBytes; SHA256 = $imageHash; SigningKey = $signingKey }
} finally {
    if ($scratch -and (Test-Path -LiteralPath $scratch)) {
        $item = Get-Item -LiteralPath $scratch -Force
        if ($item.PSIsContainer -and -not ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -and
            (Split-Path -Parent $item.FullName) -eq $media -and $item.Name -match '^\.verify-[0-9a-f]{32}$') {
            Remove-Item -LiteralPath $item.FullName -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    if ($locked) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
