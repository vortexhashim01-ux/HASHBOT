@echo off
setlocal EnableExtensions
cd /d "%~dp0"

rem Stops a HASHBOT instance that is running in the background (web app + worker).
rem Normal way to stop: press Ctrl+C in the window where start.bat is running.

set "VPY=%~dp0.venv\Scripts\python.exe"
if not exist "%VPY%" (
    echo [HASHBOT] Nothing to stop: .venv was not found in this folder.
    exit /b 0
)

"%VPY%" -m hashbot.launch stop
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
    echo.
    echo [HASHBOT] Could not stop HASHBOT cleanly.
    if not defined HASHBOT_NO_PAUSE pause
)
exit /b %RC%
