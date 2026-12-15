@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -I tools\pob_refresh.py %*
) else (
  py -3.12 -I tools\pob_refresh.py %*
)
set "result=%errorlevel%"
if "%~1"=="" pause
exit /b %result%
