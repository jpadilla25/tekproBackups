@echo off
setlocal EnableExtensions EnableDelayedExpansion

REM Build ultra-compatible version for Windows Server 2012
REM Requires: Python 3.8.10 x64 installed

echo [INFO] Building Windows Server 2012 compatible version...

IF NOT EXIST venv_server2012 (
  echo [INFO] Creating venv_server2012 with Python 3.8
  py -3.8 -m venv venv_server2012 || exit /b 1
)

call venv_server2012\Scripts\activate

REM Use older pip for compatibility
pip install --upgrade pip==21.3.1

REM Install compatible packages
pip install -r requirements-server2012.txt || exit /b 1

REM Use older PyInstaller for better compatibility
pip install pyinstaller==4.10 || exit /b 1

REM Create output directories
if not exist dist_server2012 mkdir dist_server2012
if not exist build_server2012 mkdir build_server2012

echo [INFO] Building executable with PyInstaller...
python -m PyInstaller --clean tekpro_backup_server2012.spec --distpath dist_server2012 --workpath build_server2012 || exit /b 1

echo [INFO] Creating portable version...
REM Copy assets to make it fully portable
if not exist dist_server2012\assets mkdir dist_server2012\assets
copy assets\*.* dist_server2012\assets\ >nul 2>&1

echo [DONE] Server 2012 build finished. Output in .\dist_server2012
echo [INFO] Test the executable: .\dist_server2012\TekproBackup_Server2012.exe
exit /b 0
