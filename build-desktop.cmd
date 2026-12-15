@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || goto failed
)
".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt pyinstaller==6.22.3 || goto failed
".venv\Scripts\python.exe" -m poegraph.build --ensure || goto failed
".venv\Scripts\python.exe" -u -m tools.package_desktop || goto failed
echo Ready: dist\BuildAtlas-Windows-x64.zip
exit /b 0
:failed
echo Could not package Build Atlas. See README.md.
pause
exit /b 1
