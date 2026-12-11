#Requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Stage,
    [Parameter(Mandatory)][string]$Media,
    [Parameter(Mandatory)][string]$Prefix,
    [Parameter(Mandatory)][string]$VolumeLabel
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$stageId = [System.Security.Cryptography.SHA256]::Create()
try {
    $hashLines = @(Get-ChildItem -LiteralPath $stage -File -Recurse | Sort-Object FullName |
        ForEach-Object {
            $_.FullName.Substring($stage.Length + 1) + ' ' +
                (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
        })
    $bytes = [Text.Encoding]::UTF8.GetBytes(($hashLines -join [char]10))
    $identifier = [BitConverter]::ToString($stageId.ComputeHash($bytes)).Replace('-', '').Substring(0, 16).ToLowerInvariant()
} finally { $stageId.Dispose() }

$output = Join-Path $media "$Prefix-$identifier.iso"
if (Test-Path -LiteralPath $output) {
    $existing = Get-Item -LiteralPath $output -Force
    if ($existing.PSIsContainer -or ($existing.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Expected a regular ISO at $output"
    }
    [pscustomobject]@{ Path = $existing.FullName; Bytes = $existing.Length; SHA256 = (Get-FileHash -LiteralPath $output).Hash }
    return
}

# UDF preserves complete wheel names. Stream the Windows IMAPI image directly to disk.
if (!('NeuroBuildIsoStream' -as [type])) {
Add-Type -TypeDefinition @'
using System;
using System.IO;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
public static class NeuroBuildIsoStream {
    public static void Save(object result, string path) {
        var input = (IStream)result;
        var buffer = new byte[65536];
        IntPtr countPointer = Marshal.AllocHGlobal(sizeof(int));
        try {
            using (var output = new FileStream(path, FileMode.CreateNew, FileAccess.Write)) {
                while (true) {
                    Marshal.WriteInt32(countPointer, 0);
                    input.Read(buffer, buffer.Length, countPointer);
                    int count = Marshal.ReadInt32(countPointer);
                    if (count < 0 || count > buffer.Length || output.Position + count > 128L * 1024 * 1024) {
                        throw new IOException("Unexpected bootstrap ISO length.");
                    }
                    if (count == 0) break;
                    output.Write(buffer, 0, count);
                }
                if (output.Length == 0 || output.Length % 2048 != 0) {
                    throw new IOException("Invalid bootstrap ISO sector length.");
                }
            }
        } finally { Marshal.FreeHGlobal(countPointer); }
    }
}
'@
}

$image = New-Object -ComObject IMAPI2FS.MsftFileSystemImage
$tree = $null
$result = $null
$stream = $null
$partial = $output + '.' + [Guid]::NewGuid().ToString('N') + '.part'
try {
    $image.FileSystemsToCreate = 4
    $image.VolumeName = $VolumeLabel
    $tree = $image.Root
    $tree.AddTree($stage, $false)
    $result = $image.CreateResultImage()
    $stream = $result.ImageStream
    [NeuroBuildIsoStream]::Save($stream, $partial)
    [IO.File]::Move($partial, $output)
} finally {
    foreach ($obj in @($stream, $result, $tree, $image)) {
        if ($null -ne $obj -and [Runtime.InteropServices.Marshal]::IsComObject($obj)) {
            [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($obj)
        }
    }
    if ([IO.File]::Exists($partial)) { [IO.File]::Delete($partial) }
}
[pscustomobject]@{ Path = $output; Bytes = (Get-Item -LiteralPath $output).Length; SHA256 = (Get-FileHash -LiteralPath $output).Hash }
