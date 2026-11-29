@echo off
setlocal
set PYTHONUTF8=1
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Chua cai dat. Hay chay setup_and_run.bat truoc.
  pause
  exit /b 1
)
if not exist "models\target_surface.pt" (
  echo Khong tim thay mo hinh models\target_surface.pt.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" app.py
if errorlevel 1 pause
