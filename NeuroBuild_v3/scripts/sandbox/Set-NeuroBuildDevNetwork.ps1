#Requires -Version 5.1
[CmdletBinding()]
param([ValidateSet('Setup','Inspect','Remove','RefreshMedia')][string]$Mode = 'Inspect')

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$root = 'D:\NeuroBuild_v3'
if ((Split-Path -Parent (Split-Path -Parent $PSScriptRoot)) -ine $root) { throw 'Run the project copy of this script.' }
$sandbox = Join-Path $root 'runtime\sandbox'
$dev = Join-Path $sandbox 'dev-ssh'
$statePath = Join-Path $dev 'network-state.json'
$mediaDir = Join-Path $dev 'media'
$name = 'NeuroBuild-DevSSH'
$alias = "vEthernet ($name)"
$mac = '00155D7A4702'
$hostIP = '192.168.247.1'
$guestIP = '192.168.247.2'
$vmName = 'NeuroBuild-Sandbox'
$slot = 62   # A separate SCSI DVD; do not change the original DVD at its existing location.

function Assert-Path([string]$Path) {
    $candidate = [IO.Path]::GetFullPath($Path)
    while ($candidate -and $candidate -ne [IO.Path]::GetPathRoot($candidate)) {
        if ((Test-Path -LiteralPath $candidate) -and
            ((Get-Item -LiteralPath $candidate -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Reparse point in provisioning path: $candidate"
        }
        $candidate = Split-Path -Parent $candidate
    }
}
function Get-MediaPath([string]$Value) {
    if (![IO.Path]::IsPathRooted($Value)) { $Value = Join-Path $mediaDir $Value }
    $Value = [IO.Path]::GetFullPath($Value)
    if ((Split-Path -Parent $Value) -ine $mediaDir -or [IO.Path]::GetExtension($Value) -ine '.iso') {
        throw 'The developer ISO must be directly inside runtime\sandbox\dev-ssh\media.'
    }
    Assert-Path $Value
    return $Value
}
function Assert-MediaHash([string]$Path,[string]$Hash) {
    if ($Hash -notmatch '^[0-9a-f]{64}$' -or !(Test-Path -LiteralPath $Path -PathType Leaf) -or
        (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -ine $Hash) {
        throw 'Offline SSH ISO checksum or type did not match.'
    }
}
function Get-PreparedMedia {
    $manifestPath = Join-Path $dev 'media.json'
    Assert-Path $manifestPath
    $manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
    $manifest.path = Get-MediaPath $manifest.path
    Assert-MediaHash $manifest.path $manifest.sha256
    if ($manifest.volume -cne 'NB_DEVSSH' -or [IO.Path]::GetFileName($manifest.path) -cnotmatch '^nb-devssh-[0-9a-f]{16}\.iso$' -or
        (Get-Item -LiteralPath $manifest.path).Length -ne $manifest.bytes) { throw 'Unexpected developer media manifest.' }
    return $manifest
}
function Save-State($State) {
    $tmp = Join-Path $dev ('state-' + [guid]::NewGuid().ToString('N') + '.tmp')
    try {
        [IO.File]::WriteAllText($tmp, ($State | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
        if ([IO.File]::Exists($statePath)) { [IO.File]::Replace($tmp, $statePath, [System.Management.Automation.Language.NullString]::Value) }
        else { [IO.File]::Move($tmp, $statePath) }
    } finally { if ([IO.File]::Exists($tmp)) { [IO.File]::Delete($tmp) } }
}
function Write-NetworkAudit([string]$Outcome, $Failure = $null) {
    $entry = [ordered]@{utc=[DateTime]::UtcNow.ToString('o');mode=$Mode;vm=$vmName;stage=$stage;outcome=$Outcome}
    if ($Failure) {
        $command = ''
        if ($Failure.InvocationInfo.MyCommand) { $command = $Failure.InvocationInfo.MyCommand.Name }
        $entry.error_id = $Failure.FullyQualifiedErrorId.Split(',')[0].Substring(0,[Math]::Min(160,$Failure.FullyQualifiedErrorId.Split(',')[0].Length))
        $entry.command = $command
        $entry.line = $Failure.InvocationInfo.ScriptLineNumber
        $detail = $Failure.Exception.Message
        # JSON parser errors can echo input. No command transcripts or private file contents belong in this log.
        if ($command -eq 'ConvertFrom-Json' -or $detail -match '(?i)PRIVATE KEY|password=|token=|secret=') {
            $detail = 'See the error in the local administrator console.'
            $entry.error_id = $Failure.Exception.GetType().Name
        }
        $entry.message = $detail.Substring(0,[Math]::Min(1200,$detail.Length))
    }
    $line = ($entry | ConvertTo-Json -Compress) + [Environment]::NewLine
    [IO.File]::AppendAllText($auditFile,$line,[Text.UTF8Encoding]::new($false))
}
function IPv4-Number([string]$Address) {
    $octets = [Net.IPAddress]::Parse($Address).GetAddressBytes()
    if ($octets.Length -ne 4) { throw 'IPv4 prefix expected.' }
    return ([double]$octets[0]*16777216 + [double]$octets[1]*65536 + [double]$octets[2]*256 + $octets[3])
}
function Overlaps-DevSubnet([string]$Prefix) {
    $fields = $Prefix.Split('/')
    $span = [Math]::Pow(2, 32-[int]$fields[1])
    $start = [Math]::Floor((IPv4-Number $fields[0]) / $span) * $span
    $base = IPv4-Number '192.168.247.0'
    return ($start -le $base+3 -and $start+$span-1 -ge $base)
}
function Assert-NatAndFirewall {
    foreach ($nat in @(Get-NetNat)) {
        if (!$nat.InternalIPInterfaceAddressPrefix -or (Overlaps-DevSubnet $nat.InternalIPInterfaceAddressPrefix)) {
            throw 'An existing NAT may cover the proposed developer subnet.'
        }
    }
    if ((Get-Service MpsSvc).Status -ne 'Running' -or @(Get-NetFirewallProfile -PolicyStore ActiveStore |
        Where-Object { $_.Enabled -ne 'True' -or $_.AllowLocalFirewallRules -eq 'False' }).Count) {
        throw 'Enabled Windows Firewall profiles permitting local rules are required.'
    }
}
function Assert-GuestBaseline {
    $vm = Get-VM -Id $vmId
    if ($vm.Name -cne $vmName -or $vm.Notes -cne 'NeuroBuild_v3 Phase 1 offline sandbox') { throw 'Unexpected sandbox VM identity.' }
    # A changed CPU count or firmware setting must not strand a previously owned developer link.
    if ($Mode -eq 'Remove') { return $vm }
    if ($vm.Generation -ne 2 -or $vm.ProcessorCount -ne 4 -or $vm.MemoryStartup -ne 8GB -or $vm.DynamicMemoryEnabled -or
        $vm.AutomaticCheckpointsEnabled -or $vm.CheckpointType -ne 'Disabled') { throw 'Unexpected sandbox VM identity or settings.' }
    $disks = @(Get-VMHardDiskDrive -VM $vm)
    if ($disks.Count -ne 1 -or $disks[0].Path -ine (Join-Path $sandbox 'vm\NeuroBuild-Sandbox.vhdx')) { throw 'Unexpected VM disk.' }
    $copyId = 'Microsoft:{0}\6C09BB55-D683-4DA0-8931-C9BF705F6480' -f $vm.Id
    $copy = @(Get-VMIntegrationService -VM $vm | Where-Object Id -eq $copyId)
    if ($copy.Count -ne 1 -or $copy[0].Enabled -or @(Get-VMGpuPartitionAdapter -VMName $vmName).Count -or
        @(Get-VMAssignableDevice -VMName $vmName).Count -or (Get-VMFirmware -VM $vm).SecureBoot -ne 'On') {
        throw 'Guest file copy, device assignment or firmware differs from baseline.'
    }
    return $vm
}
function Check-State($State) {
    if ($State.vm_id -ine $vmId.ToString() -or $State.version -ne 1 -or $State.media_hash -notmatch '^[0-9a-f]{64}$') {
        throw 'Unrecognized developer networking state. Inspect it before repair.'
    }
    [void][guid]::ParseExact($State.owner,'D')
    [void](Get-MediaPath $State.media)
    if ($State.phase -eq 'refreshing') {
        [void](Get-MediaPath $State.next_media)
        if (!$State.dvd_id -or $State.next_hash -notmatch '^[0-9a-f]{64}$' -or $State.next_media -ieq $State.media) {
            throw 'Unrecognized pending developer DVD replacement.'
        }
    }
}
function Get-DevSwitch { return @(Get-VMSwitch | Where-Object Name -eq $name) }
function Get-DevNic { return @(Get-VMNetworkAdapter -VM $vm | Where-Object Name -eq $name) }
function Get-DevDvd { Get-VMDvdDrive -VMName $vmName -ControllerNumber 0 -ControllerLocation $slot }
function Assert-DvdOwner($Drive,$State,[switch]$AllowEmpty) {
    if ($State.dvd_id -and $Drive.Id -ne $State.dvd_id) { throw 'The developer DVD device ID changed.' }
    if ($Drive.Path -ieq $State.media -or ($State.phase -eq 'refreshing' -and $Drive.Path -ieq $State.next_media)) { return }
    if (!$Drive.Path -and $State.dvd_id -and ($AllowEmpty -or $State.phase -eq 'refreshing')) { return }
    throw 'The developer DVD is empty or holds unrecognized media.'
}
function Wait-DevDvdPath($State,[string]$ExpectedPath) {
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        $drives = @(Get-DevDvd)
        if ($drives.Count -ne 1) { throw 'Expected the recorded developer DVD in SCSI slot 0:62.' }
        $drive = $drives[0]
        Assert-DvdOwner $drive $State
        if ([string]$drive.Path -ieq $ExpectedPath) { return $drive }
        Start-Sleep -Milliseconds 200
    } while ($timer.Elapsed.TotalSeconds -lt 5)
    if (!$ExpectedPath) { throw 'Ejection not confirmed after five seconds. Unmount the development DVD in Ubuntu and retry RefreshMedia.' }
    throw 'New developer media not observed after five seconds. Retry RefreshMedia.'
}
function Get-RuleName($State) { return ('NeuroBuild.DevSSH.'+$State.owner) }
function Check-SwitchOwner($Switch,$State) {
    if ($Switch.Id -ne [guid]$State.owner -or $Switch.Notes -cne "NeuroBuild developer SSH $($State.owner)" -or
        $Switch.SwitchType -ne 'Internal') { throw 'Switch identity differs from the recorded dedicated Internal switch.' }
}
function Check-NicOwner($Nic,$State) {
    if ($Nic.VMId -ne $vm.Id -or $Nic.MacAddress -ine $mac -or $Nic.DynamicMacAddressEnabled -or
        ($State.nic_id -and $Nic.Id -ne $State.nic_id) -or
        (@($Nic.VirtualSystemIdentifiers | ForEach-Object { ([guid]$_).ToString() }) -notcontains $State.owner)) {
        throw 'Adapter identity differs from the recorded developer adapter.'
    }
}
function Check-HostInterface($Switch) {
    $managementNics = @(Get-VMNetworkAdapter -ManagementOS | Where-Object SwitchId -eq $Switch.Id)
    $eth = Get-NetAdapter -Name $alias
    if ($managementNics.Count -ne 1 -or !$managementNics[0].MacAddress -or
        $managementNics[0].MacAddress -ine ($eth.MacAddress -replace '[-:]','')) { throw 'Cannot identify the dedicated host adapter.' }
    return $eth
}
function Assert-HostLink($Ethernet) {
    $interfaces = @(Get-NetIPInterface -InterfaceIndex $Ethernet.ifIndex)
    $ipv4 = @(Get-NetIPAddress -InterfaceIndex $Ethernet.ifIndex -AddressFamily IPv4)
    if (@($interfaces | Where-Object Forwarding -eq Enabled).Count -or
        !@($interfaces | Where-Object { $_.AddressFamily -eq 'IPv4' -and $_.Dhcp -eq 'Disabled' }).Count -or
        $ipv4.Count -ne 1 -or $ipv4[0].IPAddress -ne $hostIP -or $ipv4[0].PrefixLength -ne 30 -or
        @(Get-NetRoute -InterfaceIndex $Ethernet.ifIndex | Where-Object DestinationPrefix -in '0.0.0.0/0','::/0').Count) {
        throw 'Unexpected addressing or forwarding on the developer interface.'
    }
    if (@(Get-NetAdapterBinding -Name $Ethernet.Name -AllBindings | Where-Object {
        $_.ComponentID -in 'ms_tcpip6','ms_server','ms_msclient','ms_bridge' -and $_.Enabled }).Count) {
        throw 'IPv6, file sharing or bridging is bound to the developer interface.'
    }
    # ICS is independent of NetNat. Reject sharing on this adapter, even when the Default Switch uses ICS.
    $deadline = [DateTime]::UtcNow.AddSeconds(12)
    do {
        $manager = New-Object -ComObject HNetCfg.HNetShare
        foreach ($connection in $manager.EnumEveryConnection) {
            if (!$connection) { continue }
            $props = $manager.NetConnectionProps.Invoke($connection)
            if ([guid]$props.Guid -eq [guid]$Ethernet.InterfaceGuid) {
                if ($manager.INetSharingConfigurationForINetConnection.Invoke($connection).SharingEnabled) {
                    throw 'Internet Connection Sharing is active on the developer interface.'
                }
                return
            }
        }
        Start-Sleep -Milliseconds 400
    } while ([DateTime]::UtcNow -lt $deadline)
    throw 'Internet Connection Sharing did not enumerate the dedicated host adapter. Its sharing state could not be verified.'
}
function Assert-DevTopology($State) {
    $switches = @(Get-DevSwitch)
    $nics = @(Get-VMNetworkAdapter -VM $vm)
    $dvd = @(Get-DevDvd)
    if ($switches.Count -ne 1 -or $nics.Count -ne 1 -or $dvd.Count -ne 1 -or
        $nics[0].SwitchId -ne $switches[0].Id) {
        throw 'Developer switch, adapter or ISO does not match its recorded state.'
    }
    Assert-DvdOwner $dvd[0] $State
    Check-SwitchOwner $switches[0] $State
    Check-NicOwner $nics[0] $State
    if (@(Get-VMNetworkAdapter -All | Where-Object { !$_.IsManagementOs -and $_.SwitchId -eq $switches[0].Id }).Count -ne 1) {
        throw 'Another VM is attached to the developer switch.'
    }
    Assert-NatAndFirewall
    Assert-HostLink (Check-HostInterface $switches[0])
    $rule = Get-NetFirewallRule -Name (Get-RuleName $State) -PolicyStore ActiveStore
    $filter = $rule | Get-NetFirewallInterfaceFilter
    if ($rule.Action -ne 'Block' -or $rule.Direction -ne 'Inbound' -or $rule.Enabled -ne 'True' -or
        (@($filter.InterfaceAlias) -notcontains $alias)) { throw 'The dedicated Windows inbound block is not active.' }
    $acls = @(Get-VMNetworkAdapterExtendedAcl -VMNetworkAdapter $nics[0])
    $permitted = @($acls | Where-Object Action -eq 'Allow')
    if ($acls.Count -ne 5 -or $permitted.Count -ne 1 -or $permitted[0].Direction -ne 'Inbound' -or
        !$permitted[0].Stateful -or [string]$permitted[0].Protocol -notin '6','TCP' -or
        $permitted[0].LocalIPAddress -notin @($guestIP,"$guestIP/32") -or
        $permitted[0].RemoteIPAddress -notin @($hostIP,"$hostIP/32") -or [string]$permitted[0].LocalPort -ne '22' -or
        $permitted[0].Weight -ne 60000) { throw 'The stateful host-to-guest SSH ACL did not verify.' }
    foreach ($direction in 'Inbound','Outbound') {
        foreach ($prefix in '0.0.0.0/0','::/0') {
            if (@($acls | Where-Object { $_.Action -eq 'Deny' -and $_.Direction -eq $direction -and
                $_.Weight -lt 60000 -and $_.LocalIPAddress -eq $prefix -and $_.RemoteIPAddress -in 'ANY','*' -and
                $_.Protocol -in 'ANY','*','256' -and $_.LocalPort -in 'ANY','*','0-65535' -and
                $_.RemotePort -in 'ANY','*','0-65535' }).Count -ne 1) { throw "Missing unrestricted $direction deny for $prefix." }
        }
    }
}
function Update-DevMedia($State) {
    if (!$State -or $State.phase -notin 'ready','refreshing' -or !$State.dvd_id -or $vm.State -ne 'Running') {
        throw 'RefreshMedia requires the running VM and its recorded developer drive.'
    }
    Assert-DevTopology $State
    if ($State.phase -eq 'ready') {
        $manifest = Get-PreparedMedia
        Assert-MediaHash $State.media $State.media_hash
        if ($manifest.path -ieq $State.media) {
            if ($manifest.sha256 -ine $State.media_hash) { throw 'The existing developer ISO changed in place.' }
            return
        }
        $State | Add-Member -NotePropertyName next_media -NotePropertyValue $manifest.path
        $State | Add-Member -NotePropertyName next_hash -NotePropertyValue $manifest.sha256
        $State.phase = 'refreshing'
        Save-State $State
    }
    # Retry the recorded transaction even if a later build changes media.json.
    Assert-MediaHash $State.next_media $State.next_hash
    $dvd = Get-DevDvd
    Assert-DvdOwner $dvd $State
    if ($dvd.Path -ieq $State.media) {
        Assert-MediaHash $State.media $State.media_hash
        Set-VMDvdDrive -VMDvdDrive $dvd -Path $null
        $dvd = Wait-DevDvdPath $State ''
    }
    if (!$dvd.Path) {
        Set-VMDvdDrive -VMDvdDrive $dvd -Path $State.next_media
        $dvd = Wait-DevDvdPath $State $State.next_media
    }
    if ($dvd.Path -ine $State.next_media) { throw 'The verified replacement DVD was not attached.' }
    $State.media = $State.next_media
    $State.media_hash = $State.next_hash
    $State.PSObject.Properties.Remove('next_media')
    $State.PSObject.Properties.Remove('next_hash')
    $State.phase = 'ready'
    Assert-DevTopology $State
    Save-State $State
}
function Remove-OwnedTopology($State) {
    Check-State $State
    $switches = @(Get-DevSwitch)
    $nics = @(Get-DevNic)
    $drives = @(Get-DevDvd)
    if ($nics.Count -gt 1 -or $switches.Count -gt 1 -or $drives.Count -gt 1) { throw 'Ambiguous developer resource identity.' }
    if ($drives.Count) { Assert-DvdOwner $drives[0] $State -AllowEmpty }
    if ($nics.Count) { Check-NicOwner $nics[0] $State; Remove-VMNetworkAdapter -VMNetworkAdapter $nics[0] -Confirm:$false }
    if ($drives.Count) {
        Remove-VMDvdDrive -VMDvdDrive $drives[0] -Confirm:$false
    }
    if ($switches.Count) {
        Check-SwitchOwner $switches[0] $State
        $ports = @(Get-VMNetworkAdapter -All | Where-Object SwitchId -eq $switches[0].Id)
        if (@($ports | Where-Object { !$_.IsManagementOs }).Count -or
            @($ports | Where-Object IsManagementOs).Count -gt 1) {
            throw 'Another VM or host adapter is using this switch. It has been preserved.'
        }
        Remove-VMSwitch -VMSwitch $switches[0] -Force
    }
    $rules = @(Get-NetFirewallRule -PolicyStore PersistentStore | Where-Object Name -eq (Get-RuleName $State))
    foreach ($rule in $rules) {
        if ($rule.Description -cne "NeuroBuild developer SSH $($State.owner)") { throw 'Unexpected firewall rule owner.' }
        Remove-NetFirewallRule -InputObject $rule
    }
    if (@(Get-DevSwitch).Count -or @(Get-DevNic).Count -or @(Get-DevDvd).Count -or
        @(Get-NetFirewallRule -PolicyStore ActiveStore | Where-Object Name -eq (Get-RuleName $State)).Count) {
        throw 'Could not confirm full removal; state retained for retry.'
    }
    Remove-Item -LiteralPath $statePath
}

Assert-Path $statePath
if (!(Test-Path -LiteralPath $dev -PathType Container)) { throw 'Prepare developer media before provisioning.' }
$auditFile = Join-Path $dev ('network-audit-' + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffZ') + '-' + [guid]::NewGuid().ToString('N') + '.jsonl')
$stage = 'privilege and baseline checks'
$lock = $null
try {
    Write-NetworkAudit 'started'
    Write-Host "Developer link audit: $auditFile"
    $principal = [Security.Principal.WindowsPrincipal]::new([Security.Principal.WindowsIdentity]::GetCurrent())
    if (!$principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Run this script in Administrator Windows PowerShell.' }
    Import-Module Hyper-V
    Assert-Path (Join-Path $sandbox 'vm-id.txt')
    $vmId = [guid]([IO.File]::ReadAllText((Join-Path $sandbox 'vm-id.txt')).Trim())
    $vm = Assert-GuestBaseline
    $lockPath = Join-Path $dev 'network.lock'
    Assert-Path $lockPath
    $lock = [IO.File]::Open($lockPath,'OpenOrCreate','ReadWrite','None')
    $state = $null
    if (Test-Path -LiteralPath $statePath) { $state = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json; Check-State $state }
    if ($Mode -eq 'RefreshMedia') {
        $stage = 'replace and verify the recorded developer DVD'
        Update-DevMedia $state
        Write-NetworkAudit "verified developer DVD $($state.media_hash)"
        [pscustomobject]@{Mode='MediaReady'; VM=$vmName; Media=$state.media; SHA256=$state.media_hash}
        return
    }
    if ($Mode -eq 'Remove') {
        $stage = 'remove owned developer resources'
        if ($state) { Remove-OwnedTopology $state }
        elseif (@(Get-DevNic).Count -or @(Get-DevSwitch).Count) { throw 'No recorded owner for existing developer resources.' }
        $remaining = @(Get-VMNetworkAdapter -VM $vm).Count
        if ($remaining) { throw 'The VM still has network adapters. Final isolation has not been restored.' }
        Write-NetworkAudit 'removed; zero VM network adapters verified'
        [pscustomobject]@{Mode='Removed'; VM=$vmName; NetworkAdapters=$remaining}
        return
    }
    if ($state) {
        $stage = 'verify existing developer link'
        if ($state.phase -eq 'refreshing') { throw 'Developer DVD refresh is pending. Retry -Mode RefreshMedia.' }
        if ($state.phase -ne 'ready') { throw 'An interrupted setup was recorded. Run -Mode Remove first.' }
        Assert-DevTopology $state
        Write-NetworkAudit 'ready'
        [pscustomobject]@{Mode='Verified'; VM=$vmName; Switch=$name; HostIPv4=$hostIP; GuestIPv4=$guestIP; Media=$state.media}
        return
    }
    if ($Mode -eq 'Inspect') {
        Write-NetworkAudit 'unconfigured'
        [pscustomobject]@{Mode='Unconfigured'; VM=$vmName; VMState=$vm.State; NetworkAdapters=@(Get-VMNetworkAdapter -VM $vm).Count; SwitchExists=[bool]@(Get-DevSwitch).Count}
        return
    }
    $stage = 'check route, firewall, devices and media conflicts'
    if ($vm.State -ne 'Running' -or @(Get-VMNetworkAdapter -VM $vm).Count -or @(Get-DevSwitch).Count -or
        @(Get-NetAdapter -IncludeHidden | Where-Object Name -eq $alias).Count) {
        throw 'Expected the running unnetworked VM and an unused developer switch name.'
    }
    if (@(Get-VMNetworkAdapter -All | Where-Object MacAddress -eq $mac).Count -or
        @(Get-NetAdapter -IncludeHidden | Where-Object { ($_.MacAddress -replace '[-:]','') -eq $mac }).Count) {
        throw 'The planned MAC address is already assigned.'
    }
    $occupied = @((Get-VMHardDiskDrive -VM $vm); (Get-VMDvdDrive -VM $vm)) | Where-Object {
        $_ -and $_.ControllerNumber -eq 0 -and $_.ControllerLocation -eq $slot }
    if ($occupied) { throw "SCSI slot 0:$slot is not available for the second DVD." }
    $existingDvd = @(Get-VMDvdDrive -VM $vm)
    $permittedDvd = @('neurobuild-bootstrap-0734619235423fb7.iso','neurobuild-bootstrap-a492de19d3958b61.iso',
        'neurobuild-bootstrap-d1f97ad78417e5c0.iso','neurobuild-bootstrap-ede645d0bc1db35f.iso') | ForEach-Object { Join-Path (Join-Path $sandbox 'media') $_ }
    if ($existingDvd.Count -ne 1 -or ($existingDvd[0].Path -and $existingDvd[0].Path -notin $permittedDvd)) {
        throw 'Expected the single original bootstrap DVD drive with empty or known media.'
    }
    if (@(Get-NetRoute -AddressFamily IPv4 | Where-Object {
        $_.DestinationPrefix -ne '0.0.0.0/0' -and (Overlaps-DevSubnet $_.DestinationPrefix) }).Count) {
        throw 'The dedicated /30 subnet overlaps an existing route.'
    }
    Assert-NatAndFirewall
    $manifest = Get-PreparedMedia
    $iso = $manifest.path
    $state = [pscustomobject]@{version=1;owner=[guid]::NewGuid().ToString('D');vm_id=$vmId.ToString();phase='creating';
        media=$iso;media_hash=$manifest.sha256;nic_id='';dvd_id=''}
    Save-State $state
    try {
        $stage = 'create dedicated internal switch'
        $tag = "NeuroBuild developer SSH $($state.owner)"
        $switch = New-VMSwitch -Name $name -Id $state.owner -SwitchType Internal -Notes $tag
        Check-SwitchOwner $switch $state
        $waitUntil = [DateTime]::UtcNow.AddSeconds(20)
        while (!@(Get-NetAdapter -IncludeHidden | Where-Object Name -eq $alias).Count -and [DateTime]::UtcNow -lt $waitUntil) {
            Start-Sleep -Milliseconds 250
        }
        $stage = 'configure dedicated host interface'
        $eth = Check-HostInterface $switch
        $bindings = Get-NetAdapterBinding -Name $alias -AllBindings
        if (@($bindings | Where-Object { $_.ComponentID -eq 'ms_bridge' -and $_.Enabled }).Count) { throw 'Dedicated interface is bridged.' }
        $unneeded = @($bindings | Where-Object { $_.ComponentID -in 'ms_tcpip6','ms_server','ms_msclient' -and $_.Enabled } | ForEach-Object ComponentID)
        if ($unneeded.Count) {
            Disable-NetAdapterBinding -Name $alias -ComponentID $unneeded -Confirm:$false
        }
        Set-NetIPInterface -InterfaceIndex $eth.ifIndex -AddressFamily IPv4 -Dhcp Disabled -Forwarding Disabled -WeakHostSend Disabled -WeakHostReceive Disabled
        New-NetIPAddress -InterfaceIndex $eth.ifIndex -IPAddress $hostIP -PrefixLength 30 | Out-Null
        New-NetFirewallRule -Name (Get-RuleName $state) -DisplayName 'NeuroBuild developer link: block inbound connections' -Description $tag -Direction Inbound -Action Block -Profile Any -InterfaceAlias $alias | Out-Null
        $stage = 'verify host addressing and ICS'
        Assert-HostLink $eth
        $stage = 'attach temporary second DVD'
        $dvd = Add-VMDvdDrive -VM $vm -ControllerNumber 0 -ControllerLocation $slot -Path $iso -Passthru
        $state.dvd_id = $dvd.Id.ToString()
        Save-State $state
        $stage = 'create disconnected guest adapter and apply ACLs'
        $nic = Add-VMNetworkAdapter -VM $vm -Name $name -StaticMacAddress $mac -VirtualSystemIdentifiers @([guid]$state.owner) -Passthru
        $state.nic_id = $nic.Id.ToString()
        Save-State $state
        Set-VMNetworkAdapter -VMNetworkAdapter $nic -DhcpGuard On -RouterGuard On -MacAddressSpoofing Off -AllowTeaming Off
        Add-VMNetworkAdapterExtendedAcl -VMNetworkAdapter $nic -Action Allow -Direction Inbound -LocalIPAddress "$guestIP/32" -RemoteIPAddress "$hostIP/32" -LocalPort 22 -Protocol TCP -Weight 60000 -Stateful $true -IdleSessionTimeout 3600
        $weight = 2000
        foreach ($direction in 'Inbound','Outbound') {
            foreach ($prefix in '0.0.0.0/0','::/0') {
                Add-VMNetworkAdapterExtendedAcl -VMNetworkAdapter $nic -Action Deny -Direction $direction -LocalIPAddress $prefix -Weight $weight
                $weight--
            }
        }
        $stage = 'connect and verify the protected developer link'
        Connect-VMNetworkAdapter -VMNetworkAdapter $nic -VMSwitch $switch
        Assert-DevTopology $state
        $state.phase = 'ready'
        Save-State $state
        Write-NetworkAudit 'ready'
        [pscustomobject]@{Mode='Ready';VM=$vmName;Switch=$name;HostIPv4=$hostIP;GuestIPv4=$guestIP;Media=$iso}
    } catch {
        $failure = $_
        $failedStage = $stage
        $stage = 'rollback after setup failure'
        try {
            Remove-OwnedTopology $state
            Write-NetworkAudit 'rollback completed'
        } catch {
            Write-NetworkAudit 'rollback requires inspection' $_
            Write-Warning "Rollback requires inspection: $($_.Exception.Message)"
        }
        $stage = $failedStage
        throw $failure
    }
} catch {
    Write-NetworkAudit 'failed' $_
    throw
} finally { if ($lock) { $lock.Dispose() } }
