# Check every ConstitutionX demo service and print one line each (changes nothing).
#
#   powershell -ExecutionPolicy Bypass -File .\health-demo.ps1

function Port([int]$p) {
    $c = @(Get-NetTCPConnection -State Listen -LocalPort $p -ErrorAction SilentlyContinue | Select-Object -ExpandProperty LocalAddress -Unique)
    if ($c.Count) { "listening on $($c -join ', ')" } else { 'NOT listening' }
}
function Proc([string]$exe, [string]$match) {
    [bool](Get-CimInstance Win32_Process -Filter "Name='$exe'" | Where-Object { $_.CommandLine -match $match })
}

$pg = Get-Service -Name 'postgresql*' -ErrorAction SilentlyContinue | Select-Object -First 1
Write-Host ("PostgreSQL (1986)    : {0} | {1}" -f $(if ($pg) { $pg.Status } else { 'service not found' }), (Port 1986))
$redis = (& wsl -d Ubuntu-24.04 -e systemctl is-active redis-server 2>$null | Out-String).Trim()
Write-Host ("Redis (WSL)          : {0}; keepalive {1}" -f $(if ($redis) { $redis } else { 'WSL not running' }), $(if (Proc 'wsl.exe' 'sleep infinity') { 'running' } else { 'NOT running' }))
Write-Host ("Chroma (8001)        : {0}" -f (Port 8001))
Write-Host ("Backend (8000)       : {0}" -f (Port 8000))
Write-Host ("Media server (8002)  : {0}" -f (Port 8002))
Write-Host ("Worker               : {0}" -f $(if (Proc 'python.exe' 'app\.workers\.run') { 'running' } else { 'NOT running' }))
try {
    $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 'http://127.0.0.1:8000/api/v1/health/ready'
    $checks = ($r.Content | ConvertFrom-Json).data.checks | ForEach-Object { "$($_.name) $($_.status)" }
    Write-Host "Readiness            : ready ($($checks -join ', '))"
} catch {
    Write-Host 'Readiness            : NOT ready (see the backend window, or run start-demo.ps1)' -ForegroundColor Yellow
}
$cfg = Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' } | Select-Object -First 1
if ($cfg) {
    $ip = @($cfg.IPv4Address)[0].IPAddress
    $cat = (Get-NetConnectionProfile -InterfaceIndex $cfg.InterfaceIndex -ErrorAction SilentlyContinue).NetworkCategory
    Write-Host "Wi-Fi address        : http://${ip}:8000 ($($cfg.InterfaceAlias), network profile $cat)"
    try {
        Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "http://${ip}:8000/api/v1/health/live" | Out-Null
        Write-Host '   reachable on that address (Wi-Fi mode is on)'
    } catch { Write-Host '   not reachable on that address (USB mode, or start-demo.ps1 -Lan not running)' }
}
$fw = @(Get-NetFirewallRule -DisplayName 'ConstitutionX LAN *' -ErrorAction SilentlyContinue)
Write-Host "Firewall rules       : $($fw.Count) of 2 (lan-firewall.ps1)"
