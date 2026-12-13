@echo off
chcp 65001 >nul
setlocal

echo ============================================
echo   Building Scan_Files.exe (PyInstaller)
echo ============================================

if not exist "assets\app_icon.ico" (
    echo [ERROR] Missing assets\app_icon.ico
    exit /b 1
)

set "PY_EXE=python"
if defined SCAN_FILES_PYTHON (
    if exist "%SCAN_FILES_PYTHON%" set "PY_EXE=%SCAN_FILES_PYTHON%"
) else if defined CONDA_PREFIX (
    if exist "%CONDA_PREFIX%\python.exe" set "PY_EXE=%CONDA_PREFIX%\python.exe"
) else if exist ".venv\Scripts\python.exe" (
    set "PY_EXE=.venv\Scripts\python.exe"
) else if exist "venv\Scripts\python.exe" (
    set "PY_EXE=venv\Scripts\python.exe"
)

echo Using Python: %PY_EXE%

set "EXTRA_ARGS="
"%PY_EXE%" -c "import pillow_heif" >nul 2>&1 && set "EXTRA_ARGS=--collect-all pillow_heif"

"%PY_EXE%" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --windowed ^
    --onefile ^
    --paths "." ^
    --name "Scan_Files" ^
    --icon "assets\app_icon.ico" ^
    --add-data "assets\app_icon.ico;assets" ^
    %EXTRA_ARGS% ^
    Scan_Files.pyw

if errorlevel 1 (
    echo [ERROR] Build failed!
    exit /b 1
)

echo.
echo Building console tool Scan_Files_CLI.exe ...
"%PY_EXE%" -m PyInstaller ^
    --noconfirm ^
    --console ^
    --onefile ^
    --paths "." ^
    --name "Scan_Files_CLI" ^
    --icon "assets\app_icon.ico" ^
    --exclude-module tkinter ^
    --exclude-module PIL ^
    Scan_Files_CLI.py

if errorlevel 1 (
    echo [ERROR] CLI build failed!
    exit /b 1
)

echo.
echo [OK] Build succeeded: dist\Scan_Files.exe + dist\Scan_Files_CLI.exe
endlocal
