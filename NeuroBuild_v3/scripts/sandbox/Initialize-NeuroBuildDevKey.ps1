#Requires -Version 5.1
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$dir = Join-Path $root 'runtime\sandbox\dev-ssh\identity'
$parent = Split-Path -Parent $dir
foreach ($path in @($root, (Join-Path $root 'runtime'), (Join-Path $root 'runtime\sandbox'), $parent, $dir)) {
    if ((Test-Path -LiteralPath $path) -and ((Get-Item -Force -LiteralPath $path).Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Unexpected reparse point: $path"
    }
}
[IO.Directory]::CreateDirectory($parent) | Out-Null
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User
if (!(Test-Path -LiteralPath $dir)) {
    $acl = New-Object Security.AccessControl.DirectorySecurity
    $acl.SetOwner($sid)
    $acl.SetAccessRuleProtection($true,$false)
    $rule = [Security.AccessControl.FileSystemAccessRule]::new($sid,'FullControl','ContainerInherit,ObjectInherit','None','Allow')
    $acl.AddAccessRule($rule)
    [IO.Directory]::CreateDirectory($dir,$acl) | Out-Null
}
function Test-OwnerOnly($path) {
    $item = Get-Item -Force -LiteralPath $path
    $acl = Get-Acl -LiteralPath $path
    if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $acl.GetOwner([Security.Principal.SecurityIdentifier]) -ne $sid) {
        throw "Unexpected owner or reparse point: $path"
    }
    foreach ($ace in $acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])) {
        if ($ace.AccessControlType -eq 'Allow' -and $ace.IdentityReference -ne $sid -and $ace.IdentityReference.Value -notin @('S-1-5-18','S-1-5-32-544')) {
            # Windows ssh-keygen grants Everyone read/execute on the PUBLIC half.
            # It is also shipped on the DVD. Never accept write rights or apply
            # this exception to the private identity, trust file or directory.
            $publicRights = [Security.AccessControl.FileSystemRights]'ReadAndExecute, Synchronize'
            if ($item.FullName -eq (Join-Path $dir 'id_ed25519.pub') -and
                !($ace.FileSystemRights -band (-bnot $publicRights))) { continue }
            throw "Unexpected access to development identity: $path"
        }
    }
}
Test-OwnerOnly $dir
if (!(Get-Acl $dir).AreAccessRulesProtected) { throw 'Development identity directory must have a protected ACL.' }
foreach ($entry in Get-ChildItem -LiteralPath $dir -Force) { Test-OwnerOnly $entry.FullName }
& (Join-Path $root '.venv\Scripts\python.exe') -B (Join-Path $PSScriptRoot 'dev_ssh.py') keygen
if ($LASTEXITCODE) { throw 'Dev SSH key generation or verification failed.' }
Test-OwnerOnly (Join-Path $dir 'id_ed25519')
Test-OwnerOnly (Join-Path $dir 'id_ed25519.pub')
