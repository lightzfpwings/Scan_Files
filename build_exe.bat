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

REM Build both executables from the checked-in spec (GUI: Scan_Files.exe, console: Scan_Files_CLI.exe).
REM Using the spec keeps it unchanged; passing options on the command line would regenerate it.
"%PY_EXE%" -m PyInstaller --noconfirm --clean Scan_Files.spec

if errorlevel 1 (
    echo [ERROR] Build failed!
    exit /b 1
)

echo.
echo [OK] Build succeeded: dist\Scan_Files.exe + dist\Scan_Files_CLI.exe
endlocal
