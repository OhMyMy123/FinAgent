# FinAgent one-click stop (Windows): release ports 8080 / 8000 / 8888
# Usage: .\scripts\stop.ps1
# 成功停止后会关闭 start.bat 窗口；配合 stop.bat 时自身窗口也会自动关闭。

$ErrorActionPreference = "SilentlyContinue"
$RunDir = Join-Path $PSScriptRoot "run"

$Targets = @(
    @{ Name = "Java Tool"; Port = 8080; PidName = "java-tools" },
    @{ Name = "Backend"; Port = 8000; PidName = "backend" },
    @{ Name = "Frontend"; Port = 8888; PidName = "frontend" }
)

function Test-PortInUse([int]$Port) {
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    return $null -ne $conn
}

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

function Close-StartConsoleWindow {
    $pidFile = Join-Path $RunDir "start-console.pid"
    $targetIds = New-Object 'System.Collections.Generic.HashSet[int]'

    if (Test-Path $pidFile) {
        $raw = Get-Content $pidFile -ErrorAction SilentlyContinue | Select-Object -First 1
        Remove-Item $pidFile -Force -ErrorAction SilentlyContinue
        if ($raw -match '^\d+$') {
            [void]$targetIds.Add([int]$raw)
        }
    }

    # 兜底：按窗口标题查找 start.bat
    Get-Process -Name cmd -ErrorAction SilentlyContinue | ForEach-Object {
        if ($_.MainWindowTitle -like '*FinAgent Start*') {
            [void]$targetIds.Add($_.Id)
        }
    }

    if ($targetIds.Count -eq 0) { return $false }

    # 勿误杀当前 stop 进程及其父 CMD
    $protected = New-Object 'System.Collections.Generic.HashSet[int]'
    [void]$protected.Add($PID)
    try {
        $cur = Get-CimInstance Win32_Process -Filter "ProcessId=$PID" -ErrorAction Stop
        if ($cur.ParentProcessId) { [void]$protected.Add([int]$cur.ParentProcessId) }
    } catch {}

    $closed = $false
    foreach ($targetId in @($targetIds)) {
        if ($targetId -le 0 -or $protected.Contains($targetId)) { continue }
        $proc = Get-Process -Id $targetId -ErrorAction SilentlyContinue
        if (-not $proc) { continue }
        Stop-Process -Id $targetId -Force -ErrorAction SilentlyContinue
        Write-Host ("Closed start.bat window (PID $targetId)") -ForegroundColor Green
        $closed = $true
    }
    return $closed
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

Get-ChildItem -Path $RunDir -Filter "*.pid" -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -ne "start-console.pid" } |
    Remove-Item -Force

Start-Sleep -Milliseconds 400

$stillUp = @()
foreach ($t in $Targets) {
    if (Test-PortInUse $t.Port) {
        $stillUp += "$($t.Name):$($t.Port)"
    }
}

Write-Host ""
if ($stillUp.Count -gt 0) {
    Write-Host ("Stop incomplete; still listening: " + ($stillUp -join ", ")) -ForegroundColor Red
    Write-Host ""
    exit 1
}

Write-Host "Done. All target ports are free." -ForegroundColor Green
Close-StartConsoleWindow | Out-Null
Write-Host "Closing stop window..." -ForegroundColor DarkGray
Start-Sleep -Seconds 1
Write-Host ""
exit 0
