@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title HASHBOT

rem ===========================================================================
rem HASHBOT CLI starter for Windows (run.bat).
rem
rem   run.bat                 start HASHBOT (web app + background worker)
rem   run.bat setup           guided .env configuration wizard
rem   run.bat stop            stop a running HASHBOT
rem   run.bat --port 8502     start on another port
rem
rem Safe to run repeatedly: it reuses .venv when it already works, installs
rem Python packages only when something pinned in requirements.txt is missing
rem (handled by "python -m hashbot.launch"), and never prints secrets.
rem For a double-click experience use START_HASHBOT.bat, which calls this file
rem and keeps the window open at the end so messages stay visible.
rem ===========================================================================

set "VPY=%~dp0.venv\Scripts\python.exe"

if not exist "%VPY%" goto :find_python

"%VPY%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" >nul 2>&1
if not errorlevel 1 goto :run

echo [HASHBOT] The existing .venv uses an old Python version. Recreating it...
rmdir /s /q ".venv" >nul 2>&1

:find_python
echo [HASHBOT] First run: creating the local Python environment (.venv)...
set "SYS_PY="
py -3 --version >nul 2>&1
if not errorlevel 1 set "SYS_PY=py -3"
if defined SYS_PY goto :have_python
python --version >nul 2>&1
if not errorlevel 1 set "SYS_PY=python"
if defined SYS_PY goto :have_python
python3 --version >nul 2>&1
if not errorlevel 1 set "SYS_PY=python3"
if defined SYS_PY goto :have_python

echo.
echo [HASHBOT] ERROR: Python 3.11 or newer was not found.
echo.
echo   Install Python from https://www.python.org/downloads/
echo   IMPORTANT: tick "Add python.exe to PATH" in the installer.
echo   Then close this window and run run.bat again.
exit /b 1

:have_python
%SYS_PY% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 goto :too_old

%SYS_PY% -m venv ".venv"
if errorlevel 1 (
    echo.
    echo [HASHBOT] ERROR: Could not create the virtual environment in ".venv".
    echo   Make sure this folder is writable and that Python includes the venv module.
    exit /b 1
)
if not exist "%VPY%" (
    echo.
    echo [HASHBOT] ERROR: The virtual environment was created but "%VPY%" is missing.
    echo   Delete the .venv folder and run run.bat again.
    exit /b 1
)
goto :run

:too_old
echo.
echo [HASHBOT] ERROR: Python 3.11 or newer is required, but the available Python is older.
%SYS_PY% --version
echo   Install Python 3.11+ from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
exit /b 1

:run
"%VPY%" -m hashbot.launch %*
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" exit /b 0
echo.
echo [HASHBOT] HASHBOT exited with code %RC%. Read the message above for what to do.
echo [HASHBOT] Logs: .hashbot\logs   Help: README.md
exit /b %RC%
