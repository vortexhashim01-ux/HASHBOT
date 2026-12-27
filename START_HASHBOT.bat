@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title HASHBOT

rem ===========================================================================
rem HASHBOT one-click starter for Windows - just double-click this file.
rem
rem It calls run.bat, which:
rem   * checks Python 3.11+ and creates .venv on first use,
rem   * installs Python dependencies only when something is missing,
rem   * checks/creates .env and asks a couple of setup questions if needed,
rem   * starts the web app AND the background worker together,
rem   * waits for the app, prints the local URL and opens your browser,
rem   * stops both processes cleanly when you press Ctrl+C.
rem
rem The window stays open at the end so success or error messages are visible.
rem Extra arguments are passed through, e.g.:  START_HASHBOT.bat --port 8502
rem ===========================================================================

call "%~dp0run.bat" %*
set "RC=%ERRORLEVEL%"
echo.
if "%RC%"=="0" (
    echo [HASHBOT] HASHBOT stopped.
) else (
    echo [HASHBOT] HASHBOT stopped with an error ^(code %RC%^). Read the message above.
)
echo.
if not defined HASHBOT_NO_PAUSE pause
exit /b %RC%
