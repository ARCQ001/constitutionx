# One-time Windows Firewall setup for ConstitutionX same-Wi-Fi (LAN) mode. Run as administrator:
#
#   powershell -ExecutionPolicy Bypass -File .\lan-firewall.ps1          # add or refresh the rules
#   powershell -ExecutionPolicy Bypass -File .\lan-firewall.ps1 -Remove  # remove them
#   ... -DisablePythonPublicRules   # also disable old "allow python.exe on Public networks" rules
#   powershell -ExecutionPolicy Bypass -File .\lan-firewall.ps1 -Status  # report only (no admin)
#
# Adds two inbound allow rules, and nothing else: TCP 8000 (the ConstitutionX API, which needs a
# signed-in account for everything but health checks) and TCP 8002 (the local media server,
# which serves only signed, expiring video URLs). Both are limited to the Private network
# profile and to devices on the local subnet. The firewall stays on; no router port is
# forwarded; PostgreSQL (1986), Redis (inside WSL) and Chroma (8001, bound to 127.0.0.1) are
# never opened.
#
# An older rule named "ConstitutionX backend (dev)" (TCP 8000, every profile, any address) is
# broader than this design; it is disabled (not deleted) when present. Restore it with:
#   Enable-NetFirewallRule -DisplayName 'ConstitutionX backend (dev)'
param([switch]$Remove, [switch]$DisablePythonPublicRules, [switch]$Status)

$ErrorActionPreference = 'Stop'
$legacyName = 'ConstitutionX backend (dev)'

function Show-Status {
    Write-Host 'Network profile(s):'
    Get-NetConnectionProfile | ForEach-Object { Write-Host "  $($_.Name) [$($_.InterfaceAlias)] = $($_.NetworkCategory)" }
    Write-Host 'ConstitutionX rules:'
    Get-NetFirewallRule -DisplayName 'ConstitutionX*' -ErrorAction SilentlyContinue | ForEach-Object {
        $port = ($_ | Get-NetFirewallPortFilter).LocalPort
        $remote = ($_ | Get-NetFirewallAddressFilter).RemoteAddress -join ','
        Write-Host "  $($_.DisplayName): enabled=$($_.Enabled) profile=$($_.Profile) port=$port remote=$remote"
    }
    $py = @(Get-NetFirewallApplicationFilter | Where-Object { $_.Program -match '[\\/]python\.exe$' } |
        Get-NetFirewallRule | Where-Object { $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' -and $_.Enabled -eq 'True' -and $_.Profile -match 'Public|Any' })
    Write-Host "python.exe inbound allow rules on Public networks: $($py.Count)"
}

if ($Status) { Show-Status; exit 0 }
$admin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $admin) {
    Write-Host 'Run this from an administrator PowerShell (right-click PowerShell > Run as administrator).' -ForegroundColor Yellow
    exit 1
}

$rules = @(
    @{ Name = 'ConstitutionX LAN API (8000)'; Port = 8000 },
    @{ Name = 'ConstitutionX LAN media (8002)'; Port = 8002 }
)
foreach ($r in $rules) {
    Get-NetFirewallRule -DisplayName $r.Name -ErrorAction SilentlyContinue | Remove-NetFirewallRule
    if (-not $Remove) {
        New-NetFirewallRule -DisplayName $r.Name -Direction Inbound -Action Allow -Protocol TCP `
            -LocalPort $r.Port -Profile Private -RemoteAddress LocalSubnet | Out-Null
        Write-Host "added: $($r.Name) - TCP $($r.Port), Private network, local subnet only"
    } else {
        Write-Host "removed: $($r.Name)"
    }
}

$legacy = Get-NetFirewallRule -DisplayName $legacyName -ErrorAction SilentlyContinue
if ($legacy -and -not $Remove -and $legacy.Enabled -eq 'True') {
    $legacy | Disable-NetFirewallRule
    Write-Host "disabled the older rule '$legacyName' (TCP 8000 on every network). Restore: Enable-NetFirewallRule -DisplayName '$legacyName'"
}

# Windows may have created program rules allowing python.exe on ANY port on Public networks
# (from an earlier "Allow access" prompt). They make a listening ConstitutionX service reachable
# on public Wi-Fi too. Disabling them is optional and affects every Python program; it is done
# only when asked, and can be undone in Windows Defender Firewall > Inbound Rules.
$broad = @(Get-NetFirewallApplicationFilter | Where-Object { $_.Program -match '[\\/]python\.exe$' } |
    Get-NetFirewallRule | Where-Object { $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' -and $_.Enabled -eq 'True' -and $_.Profile -match 'Public|Any' })
if ($broad.Count) {
    if ($DisablePythonPublicRules) {
        $broad | Disable-NetFirewallRule
        Write-Host "disabled $($broad.Count) python.exe inbound rule(s) for Public networks"
    } else {
        Write-Host "note: $($broad.Count) python.exe inbound rule(s) allow any port on Public networks; run with -DisablePythonPublicRules to disable them" -ForegroundColor Yellow
    }
}
Show-Status
