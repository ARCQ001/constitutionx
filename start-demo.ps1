# Start the ConstitutionX demo on this laptop.
#
#   powershell -ExecutionPolicy Bypass -File .\start-demo.ps1         # USB mode (adb reverse)
#   powershell -ExecutionPolicy Bypass -File .\start-demo.ps1 -Lan    # same-Wi-Fi mode, no USB
#
# Starts, each in its own window, whatever is not already running: WSL with a keepalive that
# never expires (Redis is a systemd service inside it and stops when WSL idles out), the local
# Chroma vector store (127.0.0.1:8001, always private), the demo backend (port 8000), the local
# media server for video (port 8002) and the background worker (video transcoding, documents).
# backend/.env.demo; database constitutionx_demo, Redis db 1. Running it again is safe: a
# healthy service is left alone. Never runs a migration and never resets data or quotas.
#
# USB mode: the backend and media server listen on 127.0.0.1 only and port 8000 is forwarded
# to the POCO with adb reverse (video from the media server is not forwarded in this mode).
# -Lan: the backend and media server also listen on the laptop's Wi-Fi address, signed video
# URLs name that address, and the phone uses "Server address" in the app (shown below). Only
# ports 8000 and 8002 are opened, by the firewall rules from lan-firewall.ps1 (Private network,
# local subnet only); PostgreSQL, Redis and Chroma stay private to the laptop.
# Live Gemini answers (AI Teacher, Scenario analysis, Role Play written decisions) need internet
# on the laptop. Stop everything with stop-demo.ps1; check with health-demo.ps1.
param([switch]$Lan)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $Root 'backend'
$Python = Join-Path $Backend '.venv\Scripts\python.exe'
$Chroma = Join-Path $Backend '.venv\Scripts\chroma.exe'
$Adb = Join-Path $env:LOCALAPPDATA 'Android\sdk\platform-tools\adb.exe'
$Distro = 'Ubuntu-24.04'
$PocoSerial = '49MVGYPN5PVSSK8P'
$Ready = 'http://127.0.0.1:8000/api/v1/health/ready'

function Test-Listening([int]$Port) {
    [bool](Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue)
}

function Get-ListenAddresses([int]$Port) {
    @(Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty LocalAddress -Unique)
}

function Test-ServiceProcess([string]$Pattern) {
    [bool](Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
        Where-Object { $_.CommandLine -match $Pattern })
}

function Get-LanAddress {
    # the adapter that has a default gateway and is up: the Wi-Fi (or Ethernet) the phone shares
    $cfg = Get-NetIPConfiguration | Where-Object {
        $_.IPv4DefaultGateway -and $_.NetAdapter.Status -eq 'Up' -and $_.IPv4Address
    } | Select-Object -First 1
    if (-not $cfg) { return $null }
    $netProfile = Get-NetConnectionProfile -InterfaceIndex $cfg.InterfaceIndex -ErrorAction SilentlyContinue
    return @{
        ip = @($cfg.IPv4Address)[0].IPAddress
        alias = $cfg.InterfaceAlias
        network = if ($netProfile) { $netProfile.Name } else { '?' }
        category = if ($netProfile) { [string]$netProfile.NetworkCategory } else { '?' }
    }
}

function Get-Readiness {
    try {
        $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 $Ready
        return @{ ok = ($r.StatusCode -eq 200); body = $r.Content }
    } catch {
        $body = $null
        if ($_.Exception.Response) {
            try {
                $reader = New-Object IO.StreamReader($_.Exception.Response.GetResponseStream())
                $body = $reader.ReadToEnd()
            } catch { }
        }
        return @{ ok = $false; body = $body }
    }
}

$BindHost = '127.0.0.1'
$LanInfo = $null
if ($Lan) {
    $LanInfo = Get-LanAddress
    if (-not $LanInfo) {
        Write-Host 'No connected Wi-Fi/Ethernet network with a gateway: connect to Wi-Fi and run again.' -ForegroundColor Red
        exit 1
    }
    $BindHost = '0.0.0.0'
    $env:CX_LAN_MEDIA_BASE_URL = "http://$($LanInfo.ip):8002"
    Write-Host "Wi-Fi mode: $($LanInfo.alias) on '$($LanInfo.network)' ($($LanInfo.category)), laptop address $($LanInfo.ip)"
    if ($LanInfo.category -ne 'Private') {
        Write-Host "   this network is '$($LanInfo.category)': the firewall rules allow Private networks only." -ForegroundColor Yellow
        Write-Host '   Settings > Network & internet > Wi-Fi > this network > Network profile type: Private (only on a network you trust).' -ForegroundColor Yellow
    }
    $rules = Get-NetFirewallRule -DisplayName 'ConstitutionX LAN *' -ErrorAction SilentlyContinue
    if (@($rules).Count -lt 2) {
        Write-Host '   firewall rules missing: run once, as administrator: powershell -ExecutionPolicy Bypass -File .\lan-firewall.ps1' -ForegroundColor Yellow
    }
}

Write-Host '1/7 WSL (Redis)'
$keepalive = Get-CimInstance Win32_Process -Filter "Name='wsl.exe'" |
    Where-Object { $_.CommandLine -match [regex]::Escape($Distro) -and $_.CommandLine -match 'sleep infinity' }
if ($keepalive) {
    Write-Host '   a WSL keepalive (no expiry) is already running'
} else {
    # 'sleep infinity' keeps the distro (and the Redis service in it) up until this window closes
    Start-Process -WindowStyle Minimized wsl -ArgumentList '-d', $Distro, '-e', 'sleep', 'infinity'
}
$redis = ''
for ($i = 0; $i -lt 15 -and $redis -ne 'active'; $i++) {
    Start-Sleep -Seconds 2
    $redis = (& wsl -d $Distro -e systemctl is-active redis-server 2>$null | Out-String).Trim()
    if ($i -eq 5 -and $redis -ne 'active') {
        Write-Host '   starting the Redis service'
        & wsl -d $Distro -u root -e systemctl start redis-server 2>$null | Out-Null
    }
}
if ($redis -eq 'active') { Write-Host '   Redis service active' }
else { Write-Host "   Redis service is '$redis': the backend will report the cache as down" -ForegroundColor Red }

Write-Host '2/7 Chroma on 127.0.0.1:8001 (private)'
if (Test-Listening 8001) {
    Write-Host '   already listening'
} else {
    Start-Process -WindowStyle Minimized -WorkingDirectory $Backend $Chroma `
        -ArgumentList 'run', '--path', 'data/chroma', '--host', '127.0.0.1', '--port', '8001'
}

Write-Host "3/7 Demo backend on ${BindHost}:8000 (no migration)"
if (Test-Listening 8000) {
    $addresses = Get-ListenAddresses 8000
    if ($Lan -and -not ($addresses -contains '0.0.0.0')) {
        Write-Host "   listening on $($addresses -join ', ') only (USB mode): close the backend window, then run this again with -Lan" -ForegroundColor Yellow
    } elseif (-not $Lan -and ($addresses -contains '0.0.0.0')) {
        Write-Host '   already listening in Wi-Fi mode (also reachable over USB): left as it is'
    } else {
        Write-Host '   already listening: left as it is (close its window to restart it)'
    }
} else {
    Start-Process -WorkingDirectory $Backend $Python -ArgumentList '-I', 'scripts\run_with_demo_env.py', `
        $Python, '-m', 'uvicorn', 'app.main:create_app', '--factory', '--host', $BindHost, '--port', '8000'
}

Write-Host "4/7 Media server on ${BindHost}:8002 (signed video only)"
if (Test-Listening 8002) {
    $addresses = Get-ListenAddresses 8002
    if ($Lan -and -not ($addresses -contains '0.0.0.0')) {
        Write-Host '   listening on 127.0.0.1 only: close the media server window, then run this again with -Lan' -ForegroundColor Yellow
    } else {
        Write-Host '   already listening'
    }
} else {
    Start-Process -WindowStyle Minimized -WorkingDirectory $Backend $Python -ArgumentList '-I', 'scripts\run_with_demo_env.py', `
        $Python, '-m', 'scripts.local_media_server', '--host', $BindHost, '--port', '8002'
}

Write-Host '5/7 Background worker (video transcoding, documents)'
if (Test-ServiceProcess 'app\.workers\.run') {
    Write-Host '   already running'
} else {
    Start-Process -WindowStyle Minimized -WorkingDirectory $Backend $Python -ArgumentList '-I', 'scripts\run_with_demo_env.py', `
        $Python, '-m', 'app.workers.run'
}

Write-Host '6/7 Waiting for the backend to be ready'
$state = @{ ok = $false; body = $null }
for ($i = 0; $i -lt 60 -and -not $state.ok; $i++) {
    Start-Sleep -Seconds 2
    $state = Get-Readiness
}
if ($state.ok) {
    Write-Host '   backend ready (database, cache and vector store up)'
} else {
    Write-Host '   backend NOT ready' -ForegroundColor Red
    if ($state.body) {
        try {
            $parsed = $state.body | ConvertFrom-Json
            $checks = if ($parsed.data.checks) { $parsed.data.checks } else { $parsed.error.details }
            foreach ($c in $checks) {
                $name = if ($c.name) { $c.name } else { $c.field }
                $status = if ($c.status) { $c.status } else { $c.issue }
                Write-Host "   - $name : $status"
            }
        } catch { Write-Host "   $($state.body)" }
    } else {
        Write-Host '   no answer on port 8000: check the backend window'
    }
}

if ($Lan) {
    Write-Host '7/7 Same-Wi-Fi check'
    try {
        $live = Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 "http://$($LanInfo.ip):8000/api/v1/health/live"
        Write-Host "   the API answers at http://$($LanInfo.ip):8000 ($($live.StatusCode))"
    } catch {
        Write-Host "   the API does not answer at http://$($LanInfo.ip):8000 yet: check the backend window" -ForegroundColor Yellow
    }
    Write-Host ''
    Write-Host '   ==============================================================' -ForegroundColor Green
    Write-Host "   Phone server address:  http://$($LanInfo.ip):8000" -ForegroundColor Green
    Write-Host '   In the app: Sign in screen (or Profile) > Server > Change > Save,' -ForegroundColor Green
    Write-Host '   then close the app completely and open it again.' -ForegroundColor Green
    Write-Host '   ==============================================================' -ForegroundColor Green
    Write-Host '   Phone and laptop must be on the same Wi-Fi. Guest or public Wi-Fi often blocks'
    Write-Host '   devices from reaching each other (client isolation): use a home network or hotspot.'
} else {
    Write-Host "7/7 POCO ($PocoSerial): adb reverse tcp:8000"
    $devices = & $Adb devices
    if ($devices -match "$PocoSerial\s+device") {
        & $Adb -s $PocoSerial reverse tcp:8000 tcp:8000 | Out-Null
        & $Adb -s $PocoSerial reverse --list
        Write-Host '   phone connected: open ConstitutionX on the POCO'
    } else {
        Write-Host '   POCO not connected or not authorised: connect USB, allow debugging, run this again' -ForegroundColor Yellow
        Write-Host '   (or use Wi-Fi mode: .\start-demo.ps1 -Lan)'
    }
}
