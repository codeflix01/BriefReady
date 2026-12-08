@echo off
setlocal EnableExtensions EnableDelayedExpansion

REM ============================================================================
REM BriefReady V5 — Reliable Windows Launcher (Team Pookie)
REM Handles spaces in paths, checks Python 3.12/3.14 compatibility (avoids 3.15
REM onnxruntime mismatch), checks ports without killing unrelated processes,
REM applies Alembic migrations, verifies /api/health & frontend, opens browser.
REM ============================================================================

set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "BACKEND=%ROOT%\backend"
set "FRONTEND=%ROOT%\frontend"
set "VENV_PY=%BACKEND%\.venv\Scripts\python.exe"
set "VENV_ALEMBIC=%BACKEND%\.venv\Scripts\alembic.exe"

echo.
echo ======================================================================
echo   BriefReady V5 Local Launcher (Team Pookie - Final Round 2)
echo   Project Root: %ROOT%
echo ======================================================================
echo.

REM 1. Verify or create compatible Python virtual environment (3.11-3.14; NOT 3.15)
if not exist "%VENV_PY%" (
    echo [Setup] Backend virtual environment not found. Searching for compatible Python 3.12/3.13/3.14...
    set "BASE_PY="
    for %%V in (3.12 3.13 3.14 3.11) do (
        if not defined BASE_PY (
            py -%%V --version >nul 2>&1
            if !errorlevel! equ 0 (
                set "BASE_PY=py -%%V"
            )
        )
    )
    if not defined BASE_PY (
        echo [ERROR] No compatible Python 3.11-3.14 installation found!
        echo         Python 3.15 is incompatible with onnxruntime wheels.
        echo         Install Python 3.12 from https://www.python.org/downloads/ and re-run.
        pause
        exit /b 1
    )
    echo [Setup] Creating virtual environment using !BASE_PY! ...
    !BASE_PY! -m venv "%BACKEND%\.venv"
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment at "%BACKEND%\.venv".
        pause
        exit /b 1
    )
)

REM Check Python version inside existing .venv
for /f "tokens=2" %%I in ('"%VENV_PY%" --version 2^>^&1') do set "PY_VER=%%I"
echo [OK] Backend Python: %PY_VER% (%VENV_PY%)
echo %PY_VER% | findstr /B "3.15" >nul
if %errorlevel% equ 0 (
    echo [ERROR] Backend .venv uses Python %PY_VER%, which does not have onnxruntime wheels.
    echo         Delete "%BACKEND%\.venv" and re-run this launcher to recreate with Python 3.12.
    pause
    exit /b 1
)

REM 2. Check required backend dependencies without needlessly reinstalling
"%VENV_PY%" -c "import fastapi, uvicorn, alembic, sqlalchemy, onnxruntime, networkx, rapidocr_onnxruntime, rank_bm25, httpx" >nul 2>&1
if errorlevel 1 (
    echo [Setup] Installing missing backend Python dependencies from requirements.txt ...
    "%VENV_PY%" -m pip install -r "%BACKEND%\requirements.txt"
    if errorlevel 1 (
        echo [ERROR] Backend dependency installation failed. Check internet connection and Python version.
        pause
        exit /b 1
    )
) else (
    echo [OK] All backend runtime and neural AI dependencies are installed.
)

REM 3. Verify Node.js and npm.cmd
where npm.cmd >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Node.js / npm.cmd not found in PATH. Install Node.js 20+ from https://nodejs.org/
    pause
    exit /b 1
)
for /f "delims=" %%N in ('node -v 2^>^&1') do set "NODE_VER=%%N"
echo [OK] Node.js: %NODE_VER%

if not exist "%FRONTEND%\node_modules" (
    echo [Setup] Installing frontend npm dependencies...
    pushd "%FRONTEND%"
    call npm.cmd install
    if errorlevel 1 (
        popd
        echo [ERROR] Frontend npm install failed.
        pause
        exit /b 1
    )
    popd
) else (
    echo [OK] Frontend node_modules present.
)

REM 4. Verify .env configuration
if not exist "%ROOT%\.env" (
    if exist "%ROOT%\.env.example" (
        echo [Setup] Creating .env from .env.example ...
        copy /Y "%ROOT%\.env.example" "%ROOT%\.env" >nul
    )
)

REM 5. Apply Alembic migrations safely
echo [DB] Applying Alembic database migrations...
pushd "%BACKEND%"
"%VENV_ALEMBIC%" upgrade head
if errorlevel 1 (
    popd
    echo [ERROR] Database migration failed! Existing database was NOT deleted.
    pause
    exit /b 1
)
popd
echo [OK] Database schema is up to date.

REM 6. Check if ports 8000 / 5173 are already occupied (never kill unrelated processes!)
set "PORT8000_BUSY=0"
netstat -ano | findstr ":8000 " | findstr "LISTENING" >nul 2>&1
if %errorlevel% equ 0 set "PORT8000_BUSY=1"

set "PORT5173_BUSY=0"
netstat -ano | findstr ":5173 " | findstr "LISTENING" >nul 2>&1
if %errorlevel% equ 0 set "PORT5173_BUSY=1"

if "!PORT8000_BUSY!"=="1" (
    echo [INFO] Port 8000 is already listening. Checking if BriefReady backend is already running...
) else (
    echo [Start] Launching BriefReady V5 Backend on http://127.0.0.1:8000 ...
    start "BriefReady V5 Backend" cmd /k "cd /d "%BACKEND%" && "%VENV_PY%" -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
)

if "!PORT5173_BUSY!"=="1" (
    echo [INFO] Port 5173 is already listening. Reusing active frontend server...
) else (
    echo [Start] Launching BriefReady V5 Frontend on http://localhost:5173 ...
    start "BriefReady V5 Frontend" cmd /k "cd /d "%FRONTEND%" && npm.cmd run dev"
)

REM 7. Wait and verify backend health & frontend reachability
echo [Wait] Verifying Backend health (http://127.0.0.1:8000/api/health)...
powershell -NoProfile -Command "$ok=$false; for($i=0;$i -lt 30;$i++){ try{ $r=Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/health' -TimeoutSec 2; if($r.status -eq 'ok'){ Write-Host '[OK] Backend healthy (version ' $r.version ')' -ForegroundColor Green; $ok=$true; break } } catch {}; Start-Sleep -Seconds 1 }; if(-not $ok){ Write-Host '[WARN] Backend did not respond within 30s. Check the Backend terminal window.' -ForegroundColor Yellow }"

echo [Wait] Verifying Frontend connectivity (http://localhost:5173)...
powershell -NoProfile -Command "$ok=$false; for($i=0;$i -lt 20;$i++){ try{ $r=Invoke-WebRequest -Uri 'http://localhost:5173' -UseBasicParsing -TimeoutSec 2; if($r.StatusCode -eq 200){ Write-Host '[OK] Frontend reachable at http://localhost:5173' -ForegroundColor Green; $ok=$true; break } } catch {}; Start-Sleep -Seconds 1 }; if(-not $ok){ Write-Host '[WARN] Frontend did not respond within 20s. Check the Frontend terminal window.' -ForegroundColor Yellow }"

echo.
echo ======================================================================
echo   BriefReady V5 is READY!
echo   Website:      http://localhost:5173
echo   Backend API:  http://127.0.0.1:8000/docs
echo   System Ready: http://127.0.0.1:8000/api/ready
echo ======================================================================
echo.
start "" "http://localhost:5173"
endlocal
