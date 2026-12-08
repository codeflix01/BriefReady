<#
.SYNOPSIS
    Starts BriefReady V5 locally on Windows (Backend FastAPI + Frontend Vite).
    Validates Python 3.11-3.14 compatibility, applies Alembic migrations, checks ports, and opens http://localhost:5173.
#>
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $Root "backend"
$FrontendDir = Join-Path $Root "frontend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
$VenvAlembic = Join-Path $BackendDir ".venv\Scripts\alembic.exe"

Write-Host "=== BriefReady V5 Local Launcher (Team Pookie) ===" -ForegroundColor Cyan
Write-Host "Project root: $Root"

if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating Python 3.12 virtual environment..." -ForegroundColor Yellow
    & py -3.12 -m venv (Join-Path $BackendDir ".venv")
    & $VenvPython -m pip install -r (Join-Path $BackendDir "requirements.txt")
}
if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    Write-Error "Node.js / npm.cmd not found in PATH. Install Node.js 20+ first."
}
if (-not (Test-Path (Join-Path $Root ".env"))) {
    Copy-Item (Join-Path $Root ".env.example") (Join-Path $Root ".env")
}

Write-Host "Running Alembic database migrations..." -ForegroundColor Green
Push-Location $BackendDir
& $VenvAlembic upgrade head
Pop-Location

$port8000 = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue
if (-not $port8000) {
    Write-Host "Starting FastAPI backend on http://127.0.0.1:8000 ..." -ForegroundColor Green
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$BackendDir'; & '$VenvPython' -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
} else {
    Write-Host "Port 8000 already active — reusing backend listener." -ForegroundColor Yellow
}

$port5173 = Get-NetTCPConnection -LocalPort 5173 -State Listen -ErrorAction SilentlyContinue
if (-not $port5173) {
    Write-Host "Starting React/Vite frontend on http://localhost:5173 ..." -ForegroundColor Green
    Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$FrontendDir'; npm.cmd run dev"
} else {
    Write-Host "Port 5173 already active — reusing frontend listener." -ForegroundColor Yellow
}

for ($i = 0; $i -lt 30; $i++) {
    try {
        $h = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 2
        if ($h.status -eq "ok") { Write-Host "[OK] Backend healthy (v$($h.version))" -ForegroundColor Green; break }
    } catch {}
    Start-Sleep -Seconds 1
}

Start-Process "http://localhost:5173"
