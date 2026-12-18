@echo off
setlocal EnableExtensions

REM ==============================================================================
REM Vpad Windows Uninstaller
REM Removes the Windows Startup shortcut and optionally removes .venv.
REM Preserves .env and local transcription database by default.
REM ==============================================================================

if /I not "%OS%"=="Windows_NT" (
    echo [ERROR] This script is for Windows only.
    exit /b 1
)

set "PROJECT_DIR=%~dp0"
if "%PROJECT_DIR:~-1%"=="\" set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"

set "STARTUP_LNK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Vpad.lnk"
if exist "%STARTUP_LNK%" (
    del /F /Q "%STARTUP_LNK%"
    echo [OK] Removed Windows Startup shortcut: "%STARTUP_LNK%"
) else (
    echo [INFO] No Windows Startup shortcut found.
)

if exist "%PROJECT_DIR%\.venv" (
    set /p "REMOVE_VENV=Remove virtual environment (.venv)? [y/N]: "
    if /I "%REMOVE_VENV%"=="y" (
        rmdir /S /Q "%PROJECT_DIR%\.venv"
        echo [OK] Removed ".venv".
    ) else (
        echo [INFO] Kept ".venv".
    )
)

echo.
echo [DONE] Vpad startup disabled. Your ".env" and local database were preserved.
echo To remove local data manually, delete: "%LOCALAPPDATA%\Vpad"
endlocal
