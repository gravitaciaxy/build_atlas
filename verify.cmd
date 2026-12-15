@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if not exist ".venv\Scripts\python.exe" (
  echo Start run.cmd once to install Python dependencies.
  exit /b 1
)
".venv\Scripts\python.exe" -m poegraph.build --ensure || exit /b 1
".venv\Scripts\python.exe" -u -m poegraph.verify --full --report || exit /b 1
echo Report saved to var\verification.json
exit /b 0
