#Requires -Version 5.1
[CmdletBinding(SupportsShouldProcess)]
param([switch]$Attach, [switch]$Reload)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$projectRoot = 'D:\NeuroBuild_v3'
$sandboxRoot = Join-Path $projectRoot 'runtime\sandbox'
$vmRoot = Join-Path $sandboxRoot 'vm'
$previousMediaHashes = @{
    (Join-Path $sandboxRoot 'media\neurobuild-bootstrap-a492de19d3958b61.iso') = '1d072b11e458e7dad1bf5303ae93dc5cf02a76a7470a1d13335aa2a1261edf0a'
    (Join-Path $sandboxRoot 'media\neurobuild-bootstrap-d1f97ad78417e5c0.iso') = '5b04c0e6f9e740ce4239c1bf64b78b6480bb607e7f1c0f14765412951cb88eb0'
}
$isoPath = Join-Path $sandboxRoot 'media\neurobuild-bootstrap-ede645d0bc1db35f.iso'
$isoHash = '6296c9fb26b8e118535451ed67936768756af2258b23d0aeeb0f2bc2061cd40f'
$expectedVhd = Join-Path $vmRoot 'NeuroBuild-Sandbox.vhdx'

function Assert-RegularPath([string]$Path) {
    $current = [IO.Path]::GetFullPath($Path)
    while ($current -and $current -ne [IO.Path]::GetPathRoot($current)) {
        if ((Test-Path -LiteralPath $current) -and
            ((Get-Item -LiteralPath $current -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Unexpected reparse point: $current"
        }
        $current = Split-Path -Parent $current
    }
}

if ((Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) -ine $projectRoot) {
    throw 'Use the project copy of this script.'
}
Import-Module Hyper-V
$vm = Get-VM -Name NeuroBuild-Sandbox
Assert-RegularPath (Join-Path $sandboxRoot 'vm-id.txt')
$expectedId = [guid]([IO.File]::ReadAllText((Join-Path $sandboxRoot 'vm-id.txt')).Trim())
if ($vm.Id -ne $expectedId -or $vm.Notes -cne 'NeuroBuild_v3 Phase 1 offline sandbox' -or
    $vm.Generation -ne 2 -or $vm.State -ne 'Running' -or $vm.ProcessorCount -ne 4 -or
    $vm.MemoryStartup -ne 8GB -or $vm.DynamicMemoryEnabled -or
    $vm.AutomaticCheckpointsEnabled -or $vm.CheckpointType -ne 'Disabled') {
    throw 'VM identity, running state or resource settings differ from the Phase 1 definition.'
}
foreach ($path in $vm.ConfigurationLocation, $vm.SnapshotFileLocation, $vm.SmartPagingFilePath) {
    $fullPath = [IO.Path]::GetFullPath($path).TrimEnd('\')
    if ($fullPath -ine $vmRoot -and !$fullPath.StartsWith($vmRoot + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw "VM files must stay within $vmRoot."
    }
    Assert-RegularPath $fullPath
}
$network = @(Get-VMNetworkAdapter -VM $vm)
$gpu = @(Get-VMGpuPartitionAdapter -VMName $vm.Name)
$devices = @(Get-VMAssignableDevice -VMName $vm.Name)
$copyId = 'Microsoft:{0}\6C09BB55-D683-4DA0-8931-C9BF705F6480' -f $vm.Id
$copy = @(Get-VMIntegrationService -VM $vm | Where-Object { $_.Id -ieq $copyId })
if ($network.Count -or $gpu.Count -or $devices.Count -or $copy.Count -ne 1 -or $copy[0].Enabled) {
    throw 'The VM must have no NIC, GPU, assigned device or guest file copy service.'
}
$disks = @(Get-VMHardDiskDrive -VM $vm)
if ($disks.Count -ne 1 -or $disks[0].Path -ine $expectedVhd) { throw 'Unexpected attached disk.' }
Assert-RegularPath $expectedVhd
$vhd = Get-VHD -Path $expectedVhd
if ($vhd.VhdFormat -ne 'VHDX' -or $vhd.VhdType -ne 'Dynamic' -or $vhd.Size -ne 40GB) {
    throw 'Expected the dedicated dynamic 40 GiB VHDX.'
}
$firmware = Get-VMFirmware -VM $vm
$template = $firmware.PSObject.Properties['SecureBootTemplate']
$templateId = $firmware.PSObject.Properties['SecureBootTemplateId']
if ($firmware.SecureBoot -ne 'On' -or
    (($null -eq $template -or $template.Value -ine 'MicrosoftUEFICertificateAuthority') -and
     ($null -eq $templateId -or $templateId.Value -ine '272e7447-90a4-4563-a4b9-8e4ab00526ce'))) {
    throw 'Expected Linux UEFI CA Secure Boot.'
}
$key = 'HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Virtualization\GuestCommunicationServices\00009e3d-facb-11e6-bd58-64006a7986d3'
if ((Get-Item -LiteralPath $key).GetValue('ElementName') -cne 'NeuroBuild Sandbox VSOCK 40509') {
    throw 'The previously registered Hyper-V socket service is missing or different.'
}
$dvd = @(Get-VMDvdDrive -VM $vm)
if ($dvd.Count -ne 1 -or ($dvd[0].Path -and $dvd[0].Path -ine $isoPath -and !$previousMediaHashes.ContainsKey($dvd[0].Path))) {
    throw 'Expected one empty drive or a known NeuroBuild Bootstrap DVD. Inspect attached media first.'
}
if ($dvd[0].Path -and $previousMediaHashes.ContainsKey($dvd[0].Path)) {
    Assert-RegularPath $dvd[0].Path
    if ((Get-FileHash -LiteralPath $dvd[0].Path -Algorithm SHA256).Hash -ine $previousMediaHashes[$dvd[0].Path]) {
        throw 'Previously attached Bootstrap DVD checksum mismatch.'
    }
}
Assert-RegularPath $isoPath
if ((Get-FileHash -LiteralPath $isoPath -Algorithm SHA256).Hash -ine $isoHash) {
    throw 'Bootstrap ISO checksum mismatch.'
}
$ejected = $false
if ($Reload -and $dvd[0].Path -and $PSCmdlet.ShouldProcess($vm.Name, 'Eject the unmounted Bootstrap DVD and verify the drive is empty')) {
    Set-VMDvdDrive -VMDvdDrive $dvd[0] -Path $null
    $dvd = @(Get-VMDvdDrive -VM $vm)
    if ($dvd.Count -ne 1 -or $dvd[0].Path) {
        throw 'The Bootstrap DVD drive was not empty after ejection. Check the guest mount before retrying.'
    }
    $ejected = $true
}
if (($Attach -or $Reload) -and $dvd[0].Path -ine $isoPath -and $PSCmdlet.ShouldProcess($vm.Name, 'Attach the verified offline Bootstrap DVD')) {
    Set-VMDvdDrive -VMDvdDrive $dvd[0] -Path $isoPath
}
$actualDvdPath = (Get-VMDvdDrive -VM $vm).Path
if (($Attach -or $Reload) -and !$WhatIfPreference -and $actualDvdPath -ine $isoPath) {
    throw 'Hyper-V did not report the requested Bootstrap DVD after attachment.'
}
$report = [ordered]@{
    observed_utc = [DateTime]::UtcNow.ToString('o')
    vm_id = $vm.Id.ToString('D')
    name = $vm.Name
    state = $vm.State.ToString()
    generation = $vm.Generation
    vcpu = $vm.ProcessorCount
    memory_startup_bytes = $vm.MemoryStartup
    dynamic_memory = $vm.DynamicMemoryEnabled
    vhd_path = $vhd.Path
    vhd_capacity_bytes = $vhd.Size
    vhd_type = $vhd.VhdType.ToString()
    nic_count = $network.Count
    gpu_count = $gpu.Count
    assigned_device_count = $devices.Count
    guest_file_copy_enabled = $copy[0].Enabled
    secure_boot = $firmware.SecureBoot.ToString()
    socket_registration_verified = $true
    dvd_path = $actualDvdPath
    media_ejected_and_verified_empty = $ejected
    bootstrap_sha256 = $isoHash
}
$evidenceDir = Join-Path $sandboxRoot 'preflight'
Assert-RegularPath $evidenceDir
if (!(Test-Path -LiteralPath $evidenceDir)) { New-Item -ItemType Directory -Path $evidenceDir | Out-Null }
$reportPath = Join-Path $evidenceDir ('vm-audit-' + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ') + '-' + [guid]::NewGuid().ToString('N') + '.json')
$json = $report | ConvertTo-Json -Depth 4
[IO.File]::WriteAllText($reportPath, $json, [Text.UTF8Encoding]::new($false))
$json
Write-Output "VM settings verified. Evidence: $reportPath"
