# arcq - one command to run ConstitutionX on the POCO over Wi-Fi (wireless debugging).
#
#   arcq run <ip:pairPort> <pairCode> [connectPort]   pair + connect + start backend + run app
#   arcq run                                          reuse the phone already connected
#   arcq connect <ip:pairPort> <pairCode> [connectPort]  only pair + connect
#   arcq stop | arcq status | arcq devices
#
# Phone: Settings > Developer options > Wireless debugging > "Pair device with pairing code".
# That screen shows "IP address & Port" (ip:pairPort) and a 6-digit code. The connect port is the
# one on the main Wireless debugging screen; arcq finds it by itself, pass it only if that fails.
# Data-preserving: never uninstalls or clears the app.
param(
    [Parameter(Position = 0)][string]$Cmd = 'help',
    [Parameter(Position = 1)][string]$PairAddr,
    [Parameter(Position = 2)][string]$Code,
    [Parameter(Position = 3)][string]$ConnectPort
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Adb = Join-Path $env:LOCALAPPDATA 'Android\sdk\platform-tools\adb.exe'
$Mobile = Join-Path $Root 'mobile'

function Say($m, $c = 'Cyan') { Write-Host "[arcq] $m" -ForegroundColor $c }

function Get-WifiDevice {
    # first "ip:port  device" line from adb devices
    $line = & $Adb devices | Where-Object { $_ -match '^(\d+\.\d+\.\d+\.\d+:\d+)\s+device$' } | Select-Object -First 1
    if ($line -and $line -match '^(\S+)') { return $Matches[1] }
    return $null
}

function Connect-Phone {
    if (-not $PairAddr -or -not $Code) {
        $d = Get-WifiDevice
        if ($d) { Say "Already connected: $d" Green; return $d }
        throw "No phone connected. Use: arcq run <ip:pairPort> <pairCode>"
    }
    $ip = ($PairAddr -split ':')[0]
    Say "Pairing with $PairAddr ..."
    $out = & $Adb pair $PairAddr $Code 2>&1 | Out-String
    Write-Host $out.Trim()
    if ($out -notmatch 'Successfully paired') { throw "Pairing failed - check the code/port (the code expires when the dialog closes)." }

    if (-not $ConnectPort) {
        Say "Finding connect port ..."
        for ($i = 0; $i -lt 10 -and -not $ConnectPort; $i++) {
            $svc = & $Adb mdns services 2>$null | Where-Object { $_ -match '_adb-tls-connect' -and $_ -match [regex]::Escape($ip) }
            if ($svc -and ($svc | Select-Object -First 1) -match "$([regex]::Escape($ip)):(\d+)") { $ConnectPort = $Matches[1] }
            else { Start-Sleep -Seconds 1 }
        }
        if (-not $ConnectPort) { $ConnectPort = Read-Host "[arcq] Connect port (main Wireless debugging screen, after ':')" }
    }
    $target = "${ip}:$ConnectPort"
    Say "Connecting to $target ..."
    $c = & $Adb connect $target 2>&1 | Out-String
    Write-Host $c.Trim()
    if ($c -notmatch 'connected to') { throw "Connect failed for $target" }
    return $target
}

switch ($Cmd.ToLower()) {
    'run' {
        $dev = Connect-Phone
        Say "Starting backend services (start-demo.ps1) ..."
        & powershell -ExecutionPolicy Bypass -File (Join-Path $Root 'start-demo.ps1')
        Say "Forwarding port 8000 to the phone (adb reverse) ..."
        & $Adb -s $dev reverse tcp:8000 tcp:8000 | Out-Null
        & $Adb -s $dev reverse tcp:8002 tcp:8002 | Out-Null
        Say "Launching app on $dev (flutter run) - press q to quit, r to hot reload" Green
        Push-Location $Mobile
        try {
            flutter run -d $dev --dart-define=API_BASE_URL=http://127.0.0.1:8000 --dart-define=APP_ENV=development
        } finally { Pop-Location }
    }
    'connect' { Connect-Phone | Out-Null }
    'stop'    { & powershell -ExecutionPolicy Bypass -File (Join-Path $Root 'stop-demo.ps1') }
    'status'  { & powershell -ExecutionPolicy Bypass -File (Join-Path $Root 'health-demo.ps1'); & $Adb devices }
    'devices' { & $Adb devices -l }
    default {
        Write-Host @"
arcq - ConstitutionX one-command runner

  arcq run <ip:pairPort> <code> [connectPort]   pair, connect, start backend, run app
  arcq run                                      phone already connected? just run
  arcq connect <ip:pairPort> <code>             only pair + connect
  arcq status | arcq stop | arcq devices

Example:  arcq run 192.168.1.7:37099 482913
"@
    }
}
