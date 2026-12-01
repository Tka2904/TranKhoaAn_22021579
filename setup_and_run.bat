@echo off
setlocal
set "PYTHONUTF8=1"
cd /d "%~dp0" || exit /b 1

if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -c "import tkinter, cv2, PIL, ultralytics" >nul 2>&1
  if not errorlevel 1 goto launch
  goto install
)
if exist "%~dp0..\DoKichThuoc_YOLO\.venv\Scripts\python.exe" (
  "%~dp0..\DoKichThuoc_YOLO\.venv\Scripts\python.exe" -c "import tkinter, cv2, PIL, ultralytics" >nul 2>&1
  if not errorlevel 1 goto launch
)

set "APP_BASE_PYTHON="
set "APP_PYTHON_VERSION="
set "BUNDLED_PY=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if exist "%BUNDLED_PY%" call :probe "%BUNDLED_PY%"
if not defined APP_BASE_PYTHON (
  where py.exe >nul 2>&1
  if not errorlevel 1 for %%V in (3.12 3.11 3.10) do call :probe py.exe -%%V
)
if not defined APP_BASE_PYTHON for /f "delims=" %%P in ('where python.exe 2^>nul ^| findstr /vi "WindowsApps"') do call :probe "%%P"
if not defined APP_BASE_PYTHON (
  echo Chua tim thay Python 3.10, 3.11 hoac 3.12 co Tkinter.
  echo Hay cai Python cho Windows, sau do mo lai setup_and_run.bat.
  pause
  exit /b 1
)

echo Dang tao moi truong Python...
"%APP_BASE_PYTHON%" %APP_PYTHON_VERSION% -m venv .venv
if errorlevel 1 goto setup_error

:install
echo Dang cai dat thu vien...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto setup_error

:launch
call "%~dp0run.bat"
exit /b %errorlevel%

:setup_error
echo Khong cai dat duoc. Kiem tra thong bao o tren.
pause
exit /b 1

:probe
if defined APP_BASE_PYTHON exit /b 0
"%~1" %~2 -c "import sys, tkinter, venv; raise SystemExit(not (3, 10) <= sys.version_info[:2] <= (3, 12))" >nul 2>&1
if errorlevel 1 exit /b 0
set "APP_BASE_PYTHON=%~1"
set "APP_PYTHON_VERSION=%~2"
exit /b 0
