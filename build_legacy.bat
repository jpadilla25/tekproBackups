@echo off
setlocal EnableExtensions EnableDelayedExpansion

REM Build legacy version (Windows 7 SP1 / Server 2008 R2 SP1)
REM Requires: Python 3.8.10 x64 installed, separate venv venv38, PyInstaller 4.10

IF NOT EXIST venv38 (
  echo [INFO] Creating venv38 with Python 3.8 - ensure Python 3.8 is installed
  py -3.8 -m venv venv38 || exit /b 1
)

call venv38\Scripts\activate

REM Ensure correct pip and tools for py38
pip install --upgrade pip==21.3.1
pip install -r requirements-py38.txt || exit /b 1
pip install pyinstaller==4.10 || exit /b 1

REM Separate output dirs to avoid collisions
if not exist dist_legacy mkdir dist_legacy
if not exist build_legacy mkdir build_legacy

python -m PyInstaller --clean tekpro_backup_legacy.spec --distpath dist_legacy --workpath build_legacy || exit /b 1

REM Legacy installer
set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
IF NOT EXIST installer_legacy.iss GOTO no_installer
echo [INFO] Building installer (legacy)...
IF EXIST "%ISCC%" (
  CALL "%ISCC%" "%cd%\installer_legacy.iss"
) ELSE (
  echo [WARN] Inno Setup not found at "%ISCC%". Skipping installer build.
)
GOTO after_installer
:no_installer
echo [WARN] installer_legacy.iss not found. Skipping installer build.
:after_installer

echo [DONE] Legacy build finished. Output in .\dist_legacy and installer in .\Output
exit /b 0
