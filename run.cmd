@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || goto failed
)
".venv\Scripts\python.exe" -c "from lupa.lua51 import LuaRuntime; import lupa; assert lupa.__version__=='2.8'" 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt || goto failed
)
".venv\Scripts\python.exe" -m poegraph.build --ensure || goto failed
".venv\Scripts\python.exe" -m poegraph.server --open || goto failed
exit /b 0
:failed
echo Could not start Build Atlas. See README.md.
pause
exit /b 1
