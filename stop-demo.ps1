# Stop the ConstitutionX demo services started by start-demo.ps1, and nothing else.
#
#   powershell -ExecutionPolicy Bypass -File .\stop-demo.ps1
#
# Stops only processes whose command line names a ConstitutionX service: the backend
# (uvicorn app.main:create_app), the media server (scripts.local_media_server), the worker
# (app.workers.run), Chroma (chroma run --path data/chroma) and the WSL keepalive
# (wsl -d Ubuntu-24.04 -e sleep infinity). Data is untouched: PostgreSQL keeps running as its
# Windows service, Redis keeps its data inside WSL, Chroma's files stay on disk. A worker job
# interrupted here is queued again when the worker next starts.

$patterns = @(
    @{ Name = 'backend (8000)'; Exe = 'python.exe'; Match = 'uvicorn.*app\.main:create_app' },
    @{ Name = 'media server (8002)'; Exe = 'python.exe'; Match = 'scripts\.local_media_server' },
    @{ Name = 'worker'; Exe = 'python.exe'; Match = 'app\.workers\.run' },
    @{ Name = 'Chroma (8001)'; Exe = 'chroma.exe'; Match = 'run --path data/chroma' },
    @{ Name = 'WSL keepalive'; Exe = 'wsl.exe'; Match = 'Ubuntu-24\.04.*sleep infinity' }
)
foreach ($p in $patterns) {
    $procs = @(Get-CimInstance Win32_Process -Filter "Name='$($p.Exe)'" | Where-Object { $_.CommandLine -match $p.Match })
    # run_with_demo_env.py starts the real service as its child: stop the wrapper too
    $wrappers = @(Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
        Where-Object { $_.CommandLine -match 'run_with_demo_env\.py' -and $_.CommandLine -match $p.Match })
    $all = @($procs + $wrappers | Sort-Object ProcessId -Unique)
    if ($all.Count -eq 0) { Write-Host "$($p.Name): not running"; continue }
    foreach ($proc in $all) { Stop-Process -Id $proc.ProcessId -Force -ErrorAction SilentlyContinue }
    Write-Host "$($p.Name): stopped ($($all.Count) process(es))"
}
Write-Host 'PostgreSQL was left running (Windows service). Start again with start-demo.ps1.'
