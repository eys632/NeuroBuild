#Requires -Version 5.1
[CmdletBinding(SupportsShouldProcess)]
param(
    [switch]$RegisterTransport,
    [switch]$BootInstaller
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest

$projectRoot = 'D:\NeuroBuild_v3'
$scriptProjectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
if ($scriptProjectRoot -ine $projectRoot) {
    throw "Run the project copy of this script under $projectRoot."
}

$vmName = 'NeuroBuild-Sandbox'
$vmNote = 'NeuroBuild_v3 Phase 1 offline sandbox'
$sandboxRoot = Join-Path $projectRoot 'runtime\sandbox'
$vmRoot = Join-Path $sandboxRoot 'vm'
$vhdPath = Join-Path $vmRoot 'NeuroBuild-Sandbox.vhdx'
$isoPath = Join-Path $sandboxRoot 'media\ubuntu-24.04.5-live-server-amd64.iso'
$isoHash = '97f3d7ffb032c3eb3b23d2c8be9cc76e60c2c1f2c0146ba5ba9fe01cafae0fd8'
$secureBootTemplate = 'MicrosoftUEFICertificateAuthority'
$secureBootTemplateId = '272e7447-90a4-4563-a4b9-8e4ab00526ce'
$guestCopyServiceId = '6C09BB55-D683-4DA0-8931-C9BF705F6480'
$transportId = '00009e3d-facb-11e6-bd58-64006a7986d3'
$transportName = 'NeuroBuild Sandbox VSOCK 40509'

function Assert-RegularProjectPath([string]$Path) {
    $current = [IO.Path]::GetFullPath($Path)
    while ($current -and $current -ne [IO.Path]::GetPathRoot($current)) {
        if (Test-Path -LiteralPath $current) {
            $item = Get-Item -LiteralPath $current -Force
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
                throw "Resolve this reparse point before provisioning: $current"
            }
        }
        $current = Split-Path -Parent $current
    }
}

function Assert-VerifiedIso {
    Assert-RegularProjectPath $isoPath
    if (!(Test-Path -LiteralPath $isoPath -PathType Leaf)) {
        throw "The approved Ubuntu installer must be placed at $isoPath."
    }
    if ((Get-FileHash -LiteralPath $isoPath -Algorithm SHA256).Hash -ine $isoHash) {
        throw "Ubuntu installer SHA-256 does not match the pinned Canonical release file: $isoPath"
    }
}

function Get-GuestCopyService($Vm) {
    $id = 'Microsoft:{0}\{1}' -f $Vm.Id, $guestCopyServiceId
    $service = @(Get-VMIntegrationService -VM $Vm | Where-Object { $_.Id -ieq $id })
    if ($service.Count -ne 1) {
        throw "The guest file copy integration service could not be identified on $vmName."
    }
    $service[0]
}

function Assert-OfflineVm($Vm) {
    if ($Vm.Notes -cne $vmNote -or $Vm.Generation -ne 2 -or
        $Vm.ProcessorCount -ne 4 -or $Vm.MemoryStartup -ne 8GB -or $Vm.DynamicMemoryEnabled -or
        $Vm.AutomaticStartAction -ne 'Nothing' -or $Vm.AutomaticCheckpointsEnabled -or
        $Vm.CheckpointType -ne 'Disabled') {
        throw "The existing $vmName identity or settings differ from the Phase 1 definition."
    }

    $directoryPrefix = $vmRoot.TrimEnd('\') + '\'
    foreach ($path in $Vm.ConfigurationLocation, $Vm.SnapshotFileLocation, $Vm.SmartPagingFilePath) {
        $fullPath = [IO.Path]::GetFullPath($path).TrimEnd('\')
        if ($fullPath -ine $vmRoot -and
            !$fullPath.StartsWith($directoryPrefix, [StringComparison]::OrdinalIgnoreCase)) {
            throw "$vmName stores VM state outside $vmRoot."
        }
        Assert-RegularProjectPath $fullPath
    }

    if (@(Get-VMNetworkAdapter -VM $Vm).Count -gt 0 -or
        @(Get-VMGpuPartitionAdapter -VMName $Vm.Name).Count -gt 0 -or
        @(Get-VMAssignableDevice -VMName $Vm.Name).Count -gt 0 -or
        (Get-GuestCopyService $Vm).Enabled) {
        throw "$vmName has a network adapter, assigned device, or enabled guest file copy."
    }

    $attachedDisks = @(Get-VMHardDiskDrive -VM $Vm)
    if ($attachedDisks.Count -ne 1 -or $attachedDisks[0].Path -ine $vhdPath) {
        throw "$vmName must have only its project VHDX attached."
    }
    Assert-RegularProjectPath $vhdPath
    $vhd = Get-VHD -Path $vhdPath
    if ($vhd.VhdFormat -ne 'VHDX' -or $vhd.VhdType -ne 'Dynamic' -or $vhd.Size -ne 40GB) {
        throw "Expected a dynamic 40 GiB VHDX at $vhdPath."
    }

    $dvdDrives = @(Get-VMDvdDrive -VM $Vm)
    if ($dvdDrives.Count -gt 1 -or
        ($dvdDrives.Count -eq 1 -and $dvdDrives[0].Path -and $dvdDrives[0].Path -ine $isoPath)) {
        throw "$vmName has an unexpected DVD or installer image attached."
    }
    if ($dvdDrives.Count -eq 1 -and $dvdDrives[0].Path) {
        Assert-VerifiedIso
    }

    $firmware = Get-VMFirmware -VM $Vm
    $templateName = $firmware.PSObject.Properties['SecureBootTemplate']
    $templateId = $firmware.PSObject.Properties['SecureBootTemplateId']
    if ($firmware.SecureBoot -ne 'On' -or
        (($null -eq $templateName -or $templateName.Value -ine $secureBootTemplate) -and
         ($null -eq $templateId -or $templateId.Value -ine $secureBootTemplateId))) {
        throw "Secure Boot with the Linux UEFI CA template is required for $vmName."
    }
}

function Register-SandboxTransport($Vm) {
    $idPath = Join-Path $sandboxRoot 'vm-id.txt'
    Assert-RegularProjectPath $idPath
    $id = $Vm.Id.ToString('D')
    if ((Test-Path -LiteralPath $idPath) -and
        (![IO.File]::Exists($idPath) -or ([IO.File]::ReadAllText($idPath)).Trim() -ine $id)) {
        throw "The configured VM ID in $idPath differs from the verified VM."
    }
    $root = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Virtualization\GuestCommunicationServices'
    if (!(Test-Path -LiteralPath $root)) {
        throw 'The Hyper-V guest communication service registry is unavailable.'
    }
    $entry = Join-Path $root $transportId
    if (Test-Path -LiteralPath $entry) {
        if ((Get-Item -LiteralPath $entry).GetValue('ElementName') -cne $transportName) {
            throw 'The sandbox service GUID is already registered to a different application.'
        }
    } else {
        $key = New-Item -Path $root -Name $transportId
        $key.SetValue('ElementName', $transportName, [Microsoft.Win32.RegistryValueKind]::String)
    }
    if (Test-Path -LiteralPath $idPath) { return }
    $stream = [IO.File]::Open($idPath, [IO.FileMode]::CreateNew, [IO.FileAccess]::Write)
    try {
        $bytes = [Text.Encoding]::ASCII.GetBytes($id + [Environment]::NewLine)
        $stream.Write($bytes, 0, $bytes.Length)
    } finally { $stream.Dispose() }
}

if (![Environment]::Is64BitProcess -or $PSVersionTable.PSEdition -ne 'Desktop') {
    throw 'Use 64-bit Windows PowerShell 5.1 for Hyper-V provisioning.'
}
$vmms = Get-Service -Name vmms -ErrorAction SilentlyContinue
if (!$vmms -or $vmms.Status -ne 'Running' -or !(Get-Module -ListAvailable -Name Hyper-V)) {
    throw 'The Hyper-V VM management service and Windows PowerShell module must be ready before provisioning.'
}

$principal = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (!$WhatIfPreference -and !$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Run this script in an administrator Windows PowerShell session after approving VM creation.'
}

Import-Module Hyper-V
$requiredChecks = 'Get-VMGpuPartitionAdapter', 'Get-VMAssignableDevice', 'Get-VMFirmware', 'Get-VHD'
Get-Command -Module Hyper-V -Name $requiredChecks | Out-Null
Assert-RegularProjectPath $vmRoot

$existingVm = @(Get-VM | Where-Object { $_.Name -ieq $vmName })
if ($existingVm.Count -gt 1) {
    throw "Resolve the duplicate $vmName VM names before provisioning."
}
if ($existingVm.Count -eq 1) {
    $vm = $existingVm[0]
    Assert-OfflineVm $vm
}
else {
    if (Test-Path -LiteralPath $vmRoot) {
        throw "$vmRoot exists without a registered $vmName VM. Inspect it before creating the VM."
    }
    Assert-VerifiedIso
    if (!$PSCmdlet.ShouldProcess($vmName, 'Create the offline Phase 1 virtual machine')) {
        return
    }

    # Reserve the dedicated folder without reusing an existing or interrupted build.
    New-Item -Path $vmRoot -ItemType Directory | Out-Null
    $vm = New-VM -Name $vmName -Path $vmRoot -Generation 2 -MemoryStartupBytes 8GB `
        -NewVHDPath $vhdPath -NewVHDSizeBytes 40GB

    Get-VMNetworkAdapter -VM $vm | Remove-VMNetworkAdapter
    Set-VM -VM $vm -ProcessorCount 4 -StaticMemory -MemoryStartupBytes 8GB `
        -AutomaticStartAction Nothing -AutomaticCheckpointsEnabled $false -CheckpointType Disabled `
        -SnapshotFileLocation $vmRoot -SmartPagingFilePath $vmRoot -Notes $vmNote

    $guestCopy = Get-GuestCopyService $vm
    if ($guestCopy.Enabled) {
        Disable-VMIntegrationService -VMIntegrationService $guestCopy
    }

    $dvd = Get-VMDvdDrive -VM $vm
    if ($dvd) {
        $dvd = Set-VMDvdDrive -VMDvdDrive $dvd -Path $isoPath -Passthru
    }
    else {
        $dvd = Add-VMDvdDrive -VM $vm -Path $isoPath -Passthru
    }
    Set-VMFirmware -VM $vm -EnableSecureBoot On -SecureBootTemplate $secureBootTemplate -FirstBootDevice $dvd

    $vm = Get-VM -Id $vm.Id
    Assert-OfflineVm $vm
}

if ($RegisterTransport -and $PSCmdlet.ShouldProcess($vmName, 'Register the single NeuroBuild Hyper-V socket service')) {
    Register-SandboxTransport $vm
}

if ($BootInstaller -and $vm.State -eq 'Off') {
    if (@(Get-VMDvdDrive -VM $vm | Where-Object Path -EQ $isoPath).Count -ne 1) {
        throw 'Attach the verified Ubuntu installation image before booting the installer.'
    }
    if ($PSCmdlet.ShouldProcess($vmName, 'Start the offline Ubuntu installer')) {
        Start-VM -VM $vm
        $vm = Get-VM -Id $vm.Id
    }
}

[pscustomobject]@{
    Name = $vm.Name
    VMId = $vm.Id
    State = $vm.State
    ConfigurationLocation = $vm.ConfigurationLocation
    VhdPath = $vhdPath
    InstallationMediaPath = $isoPath
}
