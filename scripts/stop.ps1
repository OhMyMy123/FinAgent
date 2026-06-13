# FinAgent one-click stop (Windows): release ports 8080 / 8000 / 8888
# Usage: .\scripts\stop.ps1

$ErrorActionPreference = "SilentlyContinue"
$RunDir = Join-Path $PSScriptRoot "run"

$Targets = @(
    @{ Name = "Java Tool"; Port = 8080; PidName = "java-tools" },
    @{ Name = "Backend"; Port = 8000; PidName = "backend" },
    @{ Name = "Frontend"; Port = 8888; PidName = "frontend" }
)

function Stop-PortListener([int]$Port) {
    $pids = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue |
        Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($procId in $pids) {
        Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
    }
    return @($pids)
}

function Stop-FromPidFile([string]$Name) {
    $pidFile = Join-Path $RunDir "$Name.pid"
    if (-not (Test-Path $pidFile)) { return @() }
    $raw = Get-Content $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($raw -match '^\d+$') {
        $procId = [int]$raw
        Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
        return @($procId)
    }
    return @()
}

Write-Host "========================================" -ForegroundColor Cyan
Write-Host " FinAgent Stop" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

foreach ($t in $Targets) {
    $fromFile = Stop-FromPidFile -Name $t.PidName
    $fromPort = Stop-PortListener -Port $t.Port
    $all = @($fromFile + $fromPort | Select-Object -Unique)
    if ($all.Count -gt 0) {
        Write-Host ("Stopped " + $t.Name + " on port " + $t.Port + " (PID: " + ($all -join ', ') + ")") -ForegroundColor Green
    } else {
        Write-Host ("Skip " + $t.Name + " (port " + $t.Port + " not listening)") -ForegroundColor DarkYellow
    }
}

Get-ChildItem -Path $RunDir -Filter "*.pid" -ErrorAction SilentlyContinue | Remove-Item -Force

Write-Host ""
Write-Host "Done." -ForegroundColor Green
Write-Host ""
