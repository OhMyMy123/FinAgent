# FinAgent one-click start (Windows): Java Tool + Python backend + frontend
# Usage:
#   .\scripts\start.ps1
#   .\scripts\start.ps1 -SkipJava

param(
    [switch]$SkipJava
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$RunDir = Join-Path $PSScriptRoot "run"
$LogDir = Join-Path $RunDir "logs"

$JavaPort = 8080
$BackendPort = 8000
$FrontendPort = 8888

function Test-PortInUse([int]$Port) {
    $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    return $null -ne $conn
}

function Wait-HttpReady([string]$Url, [int]$TimeoutSec = 120) {
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        try {
            $resp = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ($resp.StatusCode -eq 200) { return $true }
        } catch {
            Start-Sleep -Seconds 2
        }
    }
    return $false
}

function Wait-PortReady([int]$Port, [int]$TimeoutSec = 90) {
    $deadline = (Get-Date).AddSeconds($TimeoutSec)
    while ((Get-Date) -lt $deadline) {
        if (Test-PortInUse $Port) { return $true }
        Start-Sleep -Seconds 1
    }
    return $false
}

function Start-LoggedProcess(
    [string]$Name,
    [string]$FilePath,
    [string[]]$ArgumentList,
    [string]$WorkingDirectory
) {
    $stdout = Join-Path $LogDir "$Name.out.log"
    $stderr = Join-Path $LogDir "$Name.err.log"
    $pidFile = Join-Path $RunDir "$Name.pid"

    $proc = Start-Process `
        -FilePath $FilePath `
        -ArgumentList $ArgumentList `
        -WorkingDirectory $WorkingDirectory `
        -WindowStyle Hidden `
        -RedirectStandardOutput $stdout `
        -RedirectStandardError $stderr `
        -PassThru

    $proc.Id | Out-File -FilePath $pidFile -Encoding ascii -Force
    return $proc
}

function Test-PythonUsable([string]$PythonExe) {
    if (-not (Test-Path $PythonExe) -and $PythonExe -ne "python") {
        return $false
    }
    try {
        $ver = & $PythonExe -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
        if (-not $ver) { return $false }
        $parts = $ver.Trim().Split(".")
        $major = [int]$parts[0]
        $minor = [int]$parts[1]
        # FinAgent needs 3.10+
        if ($major -lt 3 -or ($major -eq 3 -and $minor -lt 10)) { return $false }
        & $PythonExe -c "import uvicorn, fastapi" 2>$null
        if ($LASTEXITCODE -ne 0) { return $false }
        return $true
    } catch {
        return $false
    }
}

function Resolve-PythonExe {
    $candidates = @(
        (Join-Path $Root "backend\venv\Scripts\python.exe"),
        (Join-Path $Root "backend\.venv\Scripts\python.exe"),
        "python"
    )
    # Prefer working Anaconda base if on PATH via `where`
    $wherePy = & where.exe python 2>$null
    if ($wherePy) {
        foreach ($line in @($wherePy)) {
            if ($line -and (Test-Path $line)) {
                $candidates = @($line) + $candidates
            }
        }
    }
    $anaconda = "D:\Programwork\anaconda\python.exe"
    if (Test-Path $anaconda) {
        $candidates = @($anaconda) + $candidates
    }

    $seen = @{}
    foreach ($py in $candidates) {
        if (-not $py) { continue }
        $key = $py.ToLowerInvariant()
        if ($seen.ContainsKey($key)) { continue }
        $seen[$key] = $true
        if (Test-PythonUsable $py) {
            Write-Host "      Using Python: $py" -ForegroundColor DarkGray
            return $py
        }
    }
    throw "No usable Python 3.10+ with fastapi/uvicorn found. Install deps: python -m pip install -r backend\requirements.txt"
}

function Resolve-NpmCmd {
    $cmd = Get-Command npm.cmd -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $cmd = Get-Command npm -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    throw "npm not found. Install Node.js and add it to PATH."
}

function Resolve-MvnCmd {
    $cmd = Get-Command mvn -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    throw "mvn not found. Install Maven and JDK 17+ for Java Tool."
}

Write-Host "========================================" -ForegroundColor Cyan
Write-Host " FinAgent Start" -ForegroundColor Cyan
Write-Host " Root: $Root" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan

New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

# 若由 start.bat 双击启动，记录其 CMD 窗口 PID，供 stop.bat 成功后关闭
function Save-StartConsolePid {
    try {
        $me = Get-CimInstance Win32_Process -Filter "ProcessId=$PID" -ErrorAction Stop
        $parentId = [int]$me.ParentProcessId
        if ($parentId -le 0) { return }
        $parent = Get-CimInstance Win32_Process -Filter "ProcessId=$parentId" -ErrorAction Stop
        if (-not $parent -or $parent.Name -ne "cmd.exe") { return }
        $cmdLine = [string]$parent.CommandLine
        if ($cmdLine -notmatch 'start\.bat' -and $cmdLine -notmatch 'start\.ps1') { return }
        $pidFile = Join-Path $RunDir "start-console.pid"
        $parentId.ToString() | Out-File -FilePath $pidFile -Encoding ascii -Force
    } catch {
        # ignore — 直接跑 start.ps1 时不写 PID
    }
}
Save-StartConsolePid

foreach ($p in @(
    @{ Name = "Java Tool"; Port = $JavaPort; Skip = $SkipJava },
    @{ Name = "Backend"; Port = $BackendPort; Skip = $false },
    @{ Name = "Frontend"; Port = $FrontendPort; Skip = $false }
)) {
    if ($p.Skip) { continue }
    if (Test-PortInUse $p.Port) {
        Write-Host ("Port " + $p.Port + " is already in use by " + $p.Name + ". Run .\scripts\stop.ps1 first.") -ForegroundColor Red
        exit 1
    }
}

if (-not $SkipJava) {
    Write-Host "(1/3) Starting Java Tool on port $JavaPort ..." -ForegroundColor Yellow
    $mvn = Resolve-MvnCmd
    Start-LoggedProcess -Name "java-tools" `
        -FilePath $mvn `
        -ArgumentList @("spring-boot:run", "-q") `
        -WorkingDirectory (Join-Path $Root "java-tools") | Out-Null

    if (-not (Wait-HttpReady "http://127.0.0.1:$JavaPort/api/health" 180)) {
        Write-Host ("Java Tool failed to start. See " + $LogDir + "\java-tools.err.log") -ForegroundColor Red
        exit 1
    }
    Write-Host "      Java Tool ready: http://127.0.0.1:$JavaPort/api/health" -ForegroundColor Green
} else {
    Write-Host "(1/3) Skip Java Tool (-SkipJava)" -ForegroundColor DarkYellow
}

Write-Host "(2/3) Starting Python backend on port $BackendPort ..." -ForegroundColor Yellow
$python = Resolve-PythonExe

# 不强制 MOCK_AGENT：由 backend/.env 决定（OPENAI_API_KEY 有值且未设 MOCK_AGENT=true → LLM）
$oldJavaUrl = $env:JAVA_TOOL_BASE_URL
try {
    if (-not $SkipJava) {
        $env:JAVA_TOOL_BASE_URL = "http://127.0.0.1:$JavaPort"
    } else {
        Remove-Item Env:JAVA_TOOL_BASE_URL -ErrorAction SilentlyContinue
    }

    Remove-Item Env:MOCK_AGENT -ErrorAction SilentlyContinue
    if (-not $env:OPENAI_API_KEY) {
        Remove-Item Env:OPENAI_API_KEY -ErrorAction SilentlyContinue
    }

    Start-LoggedProcess -Name "backend" `
        -FilePath $python `
        -ArgumentList @("-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$BackendPort") `
        -WorkingDirectory (Join-Path $Root "backend") | Out-Null
} finally {
    if ($null -eq $oldJavaUrl) { Remove-Item Env:JAVA_TOOL_BASE_URL -ErrorAction SilentlyContinue } else { $env:JAVA_TOOL_BASE_URL = $oldJavaUrl }
}

if (-not (Wait-HttpReady "http://127.0.0.1:$BackendPort/api/health" 90)) {
    Write-Host ("Backend failed to start. See " + $LogDir + "\backend.err.log") -ForegroundColor Red
    if (Test-Path (Join-Path $LogDir "backend.err.log")) {
        Write-Host "----- backend.err.log (tail) -----" -ForegroundColor DarkYellow
        Get-Content (Join-Path $LogDir "backend.err.log") -Tail 30
    }
    exit 1
}
$health = Invoke-RestMethod "http://127.0.0.1:$BackendPort/api/health"
$modeLabel = if ($health.agent_mode -eq "llm") { "LLM" } else { "Mock" }
Write-Host "      Backend ready: http://127.0.0.1:$BackendPort/api/health ($modeLabel)" -ForegroundColor Green

Write-Host "(3/3) Starting frontend on port $FrontendPort ..." -ForegroundColor Yellow
$npm = Resolve-NpmCmd
Start-LoggedProcess -Name "frontend" `
    -FilePath $npm `
    -ArgumentList @("run", "dev") `
    -WorkingDirectory (Join-Path $Root "frontend") | Out-Null

if (-not (Wait-PortReady $FrontendPort 90)) {
    Write-Host ("Frontend failed to start. See " + $LogDir + "\frontend.err.log") -ForegroundColor Red
    exit 1
}
Write-Host "      Frontend ready: http://127.0.0.1:$FrontendPort" -ForegroundColor Green

Write-Host ""
Write-Host "All services started." -ForegroundColor Green
Write-Host "  Frontend: http://127.0.0.1:$FrontendPort"
Write-Host "  Backend:  http://127.0.0.1:$BackendPort/docs"
if (-not $SkipJava) {
    Write-Host "  Java:     http://127.0.0.1:$JavaPort/api/health"
}
Write-Host "  Logs:     $LogDir"
Write-Host "  Stop:     .\scripts\stop.ps1"
Write-Host ""
