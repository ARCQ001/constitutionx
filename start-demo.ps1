# Start the ConstitutionX demo on this laptop and connect the POCO phone over USB.
#
#   powershell -ExecutionPolicy Bypass -File .\start-demo.ps1
#
# Starts, each in its own window, whatever is not already running: WSL with a keepalive that
# never expires (Redis is a systemd service inside it and stops when WSL idles out), the local
# Chroma vector store on 127.0.0.1:8001 and the demo backend on 127.0.0.1:8000
# (backend/.env.demo; database constitutionx_demo, Redis db 1). Running it again is safe: a
# healthy service is left alone. Never runs a migration and never resets data or quotas. Then
# checks readiness (naming any dependency that is down) and forwards port 8000 to the POCO
# (serial below) with adb reverse. Close the windows to stop.
# The phone reaches the laptop only over USB: keep the cable connected while presenting.
# Live Gemini answers (AI Teacher, Scenario analysis, Role Play written decisions) also need
# internet on the laptop.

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

Write-Host '1/5 WSL (Redis)'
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

Write-Host '2/5 Chroma on 127.0.0.1:8001'
if (Test-Listening 8001) {
    Write-Host '   already listening'
} else {
    Start-Process -WindowStyle Minimized -WorkingDirectory $Backend $Chroma `
        -ArgumentList 'run', '--path', 'data/chroma', '--host', '127.0.0.1', '--port', '8001'
}

Write-Host '3/5 Demo backend on 127.0.0.1:8000 (no migration)'
if (Test-Listening 8000) {
    Write-Host '   already listening: left as it is (close its window to restart it)'
} else {
    Start-Process -WorkingDirectory $Backend $Python -ArgumentList '-I', 'scripts\run_with_demo_env.py', `
        $Python, '-m', 'uvicorn', 'app.main:create_app', '--factory', '--host', '127.0.0.1', '--port', '8000'
}

Write-Host '4/5 Waiting for the backend to be ready'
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

Write-Host "5/5 POCO ($PocoSerial): adb reverse tcp:8000"
$devices = & $Adb devices
if ($devices -match "$PocoSerial\s+device") {
    & $Adb -s $PocoSerial reverse tcp:8000 tcp:8000 | Out-Null
    & $Adb -s $PocoSerial reverse --list
    Write-Host '   phone connected: open ConstitutionX on the POCO'
} else {
    Write-Host '   POCO not connected or not authorised: connect USB, allow debugging, run this again' -ForegroundColor Yellow
}
