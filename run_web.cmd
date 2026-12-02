@echo off
REM Start the web UI with the project's own venv Python.
REM Usage: run_web.cmd   然后打开 http://127.0.0.1:8000

setlocal

set "PYTHON=%~dp0venv\Scripts\python.exe"
if not exist "%PYTHON%" goto no_venv

"%PYTHON%" -m uvicorn web.app:app --reload --port 8000
exit /b %ERRORLEVEL%

:no_venv
echo [ERROR] venv not found: %PYTHON%
echo Create it first: py -3.10 -m venv venv
exit /b 1