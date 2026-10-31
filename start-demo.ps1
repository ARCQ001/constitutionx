# Start the ConstitutionX demo on this laptop and connect the POCO phone over USB.
#
#   powershell -ExecutionPolicy Bypass -File .\start-demo.ps1
#
# Starts, each in its own window: WSL (keeps Redis running), the local Chroma vector store on
# 127.0.0.1:8001 and the demo backend on 127.0.0.1:8000 (backend/.env.demo; database
# constitutionx_demo, Redis db 1). Never runs a migration. Then forwards port 8000 to the POCO
# (serial below) with adb reverse and checks readiness. Close the windows to stop.
# The phone reaches the laptop only over USB: keep the cable connected while presenting.
# Live Gemini answers (AI Teacher, Scenario analysis) also need internet on the laptop.

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$Backend = Join-Path $Root 'backend'
$Python = Join-Path $Backend '.venv\Scripts\python.exe'
$Chroma = Join-Path $Backend '.venv\Scripts\chroma.exe'
$Adb = Join-Path $env:LOCALAPPDATA 'Android\sdk\platform-tools\adb.exe'
$PocoSerial = '49MVGYPN5PVSSK8P'

Write-Host '1/5 WSL (Redis)'
Start-Process -WindowStyle Minimized wsl -ArgumentList '-d', 'Ubuntu-24.04', '-e', 'sleep', '86400'
Start-Sleep -Seconds 4

Write-Host '2/5 Chroma on 127.0.0.1:8001'
Start-Process -WindowStyle Minimized -WorkingDirectory $Backend $Chroma `
    -ArgumentList 'run', '--path', 'data/chroma', '--host', '127.0.0.1', '--port', '8001'

Write-Host '3/5 Demo backend on 127.0.0.1:8000 (no migration)'
Start-Process -WorkingDirectory $Backend $Python -ArgumentList '-I', 'scripts\run_with_demo_env.py', `
    $Python, '-m', 'uvicorn', 'app.main:create_app', '--factory', '--host', '127.0.0.1', '--port', '8000'

Write-Host '4/5 Waiting for the backend to be ready'
$ready = $false
for ($i = 0; $i -lt 60 -and -not $ready; $i++) {
    Start-Sleep -Seconds 2
    try {
        $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 'http://127.0.0.1:8000/api/v1/health/ready'
        $ready = ($r.StatusCode -eq 200)
    } catch { }
}
if ($ready) { Write-Host '   backend ready (database, cache and vector store up)' }
else { Write-Host '   backend NOT ready: check the backend window' -ForegroundColor Red }

Write-Host "5/5 POCO ($PocoSerial): adb reverse tcp:8000"
$devices = & $Adb devices
if ($devices -match "$PocoSerial\s+device") {
    & $Adb -s $PocoSerial reverse tcp:8000 tcp:8000 | Out-Null
    & $Adb -s $PocoSerial reverse --list
    Write-Host '   phone connected: open ConstitutionX on the POCO'
} else {
    Write-Host '   POCO not connected or not authorised: connect USB, allow debugging, run this again' -ForegroundColor Yellow
}
