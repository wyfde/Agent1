@echo off
REM Run with the project's own venv Python (avoids old Python on PATH).
REM Usage: run.cmd

setlocal

set "PYTHON=%~dp0venv\Scripts\python.exe"
if not exist "%PYTHON%" goto no_venv

"%PYTHON%" "%~dp0main.py" %*
exit /b %ERRORLEVEL%

:no_venv
echo [ERROR] venv not found: %PYTHON%
echo Create it first: py -3.10 -m venv venv
exit /b 1
