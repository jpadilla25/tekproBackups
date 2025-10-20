@echo off
REM Build script for Tekpro Backup Installer

setlocal enabledelayedexpansion

echo [*] Installing required Python packages...
pip install -r requirements.txt

if errorlevel 1 (
    echo [ERROR] Failed to install Python packages
    pause
    exit /b 1
)

echo [*] Building executable with PyInstaller...
pyinstaller --clean --noconfirm tekpro_backup.spec

if errorlevel 1 (
    echo [ERROR] Failed to build executable
    pause
    exit /b 1
)

echo [*] Looking for Inno Setup...
set "ISCC_PATH="

:: Check common Inno Setup installation paths
for %%i in ("C:\Program Files (x86)\Inno Setup 6\ISCC.exe",
            "C:\Program Files\Inno Setup 6\ISCC.exe") do (
    if exist "%%~i" set "ISCC_PATH=%%~i"
)

if "%ISCC_PATH%"=="" (
    echo [ERROR] Inno Setup not found. Please install it from http://www.jrsoftware.org/isdl.php
    echo [INFO] You can also manually create the installer by running:
    echo        "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss
    pause
    exit /b 1
)

echo [*] Creating installer with Inno Setup...
"%ISCC_PATH%" installer.iss

if errorlevel 1 (
    echo [ERROR] Failed to create installer
    pause
    exit /b 1
)

echo [SUCCESS] Build completed successfully!
echo [INFO] Installer created in: %cd%\Output\
pause

if errorlevel 1 (
    echo Failed to install required packages.
    exit /b 1
)

echo Building executable with PyInstaller...
pyinstaller --clean --noconfirm tekpro_backup.spec

if errorlevel 1 (
    echo Failed to build executable.
    exit /b 1
)

echo Creating installer with Inno Setup...
"C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss

if errorlevel 1 (
    echo Failed to create installer.
    exit /b 1
)

echo Build completed successfully!
echo Installer created in: %cd%\Output\

pause
