@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title HASHBOT

rem HASHBOT one-command starter for Windows.
rem First run: creates .venv, installs dependencies (only when needed), then
rem hands over to "python -m hashbot.launch", which configures .env, starts
rem the web app + background worker, prints the URL and stops both on Ctrl+C.

set "VPY=%~dp0.venv\Scripts\python.exe"

if exist "%VPY%" goto :check_existing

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
echo   Then close this window and run start.bat again.
goto :fail

:have_python
%SYS_PY% -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 goto :too_old

%SYS_PY% -m venv ".venv"
if errorlevel 1 (
    echo.
    echo [HASHBOT] ERROR: Could not create the virtual environment in ".venv".
    echo   Make sure this folder is writable and that Python includes the venv module.
    goto :fail
)
if not exist "%VPY%" (
    echo.
    echo [HASHBOT] ERROR: The virtual environment was created but "%VPY%" is missing.
    echo   Delete the .venv folder and run start.bat again.
    goto :fail
)
goto :run

:check_existing
"%VPY%" -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 goto :too_old

:run
"%VPY%" -m hashbot.launch %*
set "RC=%ERRORLEVEL%"
if "%RC%"=="0" exit /b 0
echo.
echo [HASHBOT] HASHBOT exited with code %RC%. Read the message above for what to do.
if not defined HASHBOT_NO_PAUSE pause
exit /b %RC%

:too_old
echo.
echo [HASHBOT] ERROR: Python 3.11 or newer is required, but the available Python is older.
if exist "%VPY%" (
    echo   Delete the .venv folder and install Python 3.11+ from https://www.python.org/downloads/
) else (
    %SYS_PY% --version
    echo   Install Python 3.11+ from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
)
goto :fail

:fail
echo.
echo [HASHBOT] Startup failed. Fix the problem above and run start.bat again.
if not defined HASHBOT_NO_PAUSE pause
exit /b 1
