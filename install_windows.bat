@echo off
setlocal EnableExtensions EnableDelayedExpansion

REM ==============================================================================
REM Vpad Windows Installer
REM Creates a project-local .venv, installs Vpad, verifies the build, and
REM optionally configures automatic startup via the Windows Startup folder.
REM ==============================================================================

if /I not "%OS%"=="Windows_NT" (
    echo [ERROR] This installer is for Windows only.
    exit /b 1
)

set "PROJECT_DIR=%~dp0"
if "%PROJECT_DIR:~-1%"=="\" set "PROJECT_DIR=%PROJECT_DIR:~0,-1%"
cd /d "%PROJECT_DIR%" || (
    echo [ERROR] Could not enter project directory: "%PROJECT_DIR%"
    exit /b 1
)

echo.
echo ========================================================
echo   Vpad Desktop Installer (Windows)
echo ========================================================
echo Project directory: "%PROJECT_DIR%"
echo.

REM 1. Check Git
where git >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Git was not found in PATH.
    echo Install Git for Windows from: https://git-scm.com/download/win
    exit /b 1
)

REM 2. Locate a supported Python (3.10 - 3.13)
set "PY_CMD="
for %%V in (3.13 3.12 3.11 3.10) do (
    if not defined PY_CMD (
        py -%%V -c "import sys; assert (3,10) <= sys.version_info[:2] < (3,14)" >nul 2>&1
        if not errorlevel 1 set "PY_CMD=py -%%V"
    )
)

if not defined PY_CMD (
    where python >nul 2>&1
    if not errorlevel 1 (
        python -c "import sys; assert (3,10) <= sys.version_info[:2] < (3,14)" >nul 2>&1
        if not errorlevel 1 set "PY_CMD=python"
    )
)

if not defined PY_CMD (
    echo [ERROR] Supported Python ^(3.10 - 3.13^) was not found.
    echo Please install Python 3.13 ^(recommended^) from: https://www.python.org/downloads/windows/
    echo During setup, check "Add python.exe to PATH".
    exit /b 1
)

for /f "delims=" %%I in ('%PY_CMD% -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')"') do set "PY_VER=%%I"
echo [OK] Using Python %PY_VER% ^(%PY_CMD%^)

REM 3. Create .venv if missing
if not exist "%PROJECT_DIR%\.venv\Scripts\python.exe" (
    echo Creating virtual environment in ".venv"...
    %PY_CMD% -m venv "%PROJECT_DIR%\.venv"
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        exit /b 1
    )
) else (
    echo [OK] Reusing existing ".venv" virtual environment.
)

set "VENV_PY=%PROJECT_DIR%\.venv\Scripts\python.exe"
set "VENV_PYW=%PROJECT_DIR%\.venv\Scripts\pythonw.exe"
set "VENV_VPAD=%PROJECT_DIR%\.venv\Scripts\vpad.exe"

REM 4. Upgrade pip, setuptools, wheel and install editable package
echo Upgrading pip, setuptools, and wheel...
"%VENV_PY%" -m pip install --upgrade pip setuptools wheel
if errorlevel 1 (
    echo [ERROR] Failed to upgrade pip/setuptools/wheel.
    exit /b 1
)

echo Installing Vpad and dependencies...
"%VENV_PY%" -m pip install -e "%PROJECT_DIR%"
if errorlevel 1 (
    echo [ERROR] Failed to install Vpad dependencies.
    exit /b 1
)

REM 5. Syntax & CLI verification
echo Running syntax check ^(compileall^)...
"%VENV_PY%" -m compileall -q "%PROJECT_DIR%\apps"
if errorlevel 1 (
    echo [ERROR] Python syntax check failed.
    exit /b 1
)

echo Verifying vpad CLI...
"%VENV_VPAD%" --help >nul 2>&1
if errorlevel 1 (
    echo [ERROR] "vpad --help" failed inside .venv.
    exit /b 1
)

echo Verifying core imports...
"%VENV_PY%" -c "import sounddevice, numpy, pynput, pyperclip, faster_whisper, tkinter; print('[OK] All core modules imported successfully.')"
if errorlevel 1 (
    echo [ERROR] One or more required Python packages failed to import.
    exit /b 1
)

REM 6. Create .env from .env.example if absent (never overwrite)
if not exist "%PROJECT_DIR%\.env" (
    if exist "%PROJECT_DIR%\.env.example" (
        copy /Y "%PROJECT_DIR%\.env.example" "%PROJECT_DIR%\.env" >nul
        echo [OK] Created ".env" from ".env.example".
    )
) else (
    echo [OK] Existing ".env" preserved.
)

REM 7. Optional Windows Startup shortcut
echo.
set /p "ADD_STARTUP=Enable Vpad automatic startup when Windows starts? [y/N]: "
if /I "%ADD_STARTUP%"=="y" (
    set "STARTUP_LNK=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Vpad.lnk"
    powershell -NoProfile -ExecutionPolicy Bypass -Command ^
        "$ws = New-Object -ComObject WScript.Shell; " ^
        "$sc = $ws.CreateShortcut('%STARTUP_LNK%'); " ^
        "$sc.TargetPath = '%VENV_PYW%'; " ^
        "$sc.Arguments = '-m apps.desktop.main'; " ^
        "$sc.WorkingDirectory = '%PROJECT_DIR%'; " ^
        "$sc.Description = 'Vpad Local Voice Dictation'; " ^
        "$sc.Save()"
    if errorlevel 1 (
        echo [WARNING] Could not create Startup shortcut automatically.
        echo You can create it manually via Win+R -^> shell:startup
    ) else (
        echo [OK] Startup shortcut created at: "%STARTUP_LNK%"
    )
)

echo.
echo ========================================================
echo   Vpad installation complete!
echo ========================================================
echo.
echo Launch Vpad in terminal ^(for logs ^& first-run model download^):
echo   .venv\Scripts\python.exe -m apps.desktop.main
echo.
echo Or launch silently in the background:
echo   start "" ".venv\Scripts\pythonw.exe" -m apps.desktop.main
echo.
echo Default hotkey    : Ctrl + Space ^(Esc cancels^)
echo Prompt Mode hotkey: F9 ^(converts rough speech to structured prompt^)
echo Multi-language tip: Set VPAD_MODEL=base ^(or small^) in .env for 99+ languages
echo List microphones  : .venv\Scripts\vpad.exe --list-devices
echo.
endlocal
