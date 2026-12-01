@echo off
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0" || exit /b 1

set "APP_PYTHON="
if exist ".venv\Scripts\python.exe" set "APP_PYTHON=%CD%\.venv\Scripts\python.exe"
if not defined APP_PYTHON if exist "%~dp0..\DoKichThuoc_YOLO\.venv\Scripts\python.exe" set "APP_PYTHON=%~dp0..\DoKichThuoc_YOLO\.venv\Scripts\python.exe"
if not defined APP_PYTHON (
  echo Chua co moi truong chay. Hay mo setup_and_run.bat.
  pause
  exit /b 1
)
if not exist "models\target_surface.pt" (
  echo Khong tim thay mo hinh models\target_surface.pt.
  pause
  exit /b 1
)

"%APP_PYTHON%" app.py
set "APP_EXIT=%errorlevel%"
if not "%APP_EXIT%"=="0" pause
exit /b %APP_EXIT%
