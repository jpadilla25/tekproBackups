@echo off
setlocal EnableExtensions EnableDelayedExpansion

REM Build modern version (Windows 10/11+, Server 2016+)
REM Requires: existing venv (Python 3.13 per your repo), requirements.txt installed

IF NOT EXIST venv ( 
  echo [ERROR] venv not found. Create it first and install requirements.txt
  echo Example:
  echo   py -3.13 -m venv venv
  echo   venv\Scripts\activate && pip install -r requirements.txt
  exit /b 1
)

call venv\Scripts\activate

REM Ensure pyinstaller is present (from requirements.txt)
pip show pyinstaller >NUL 2>&1
IF ERRORLEVEL 1 (
  echo [INFO] Installing PyInstaller from requirements...
  pip install -r requirements.txt || exit /b 1
)

REM Clean output dirs
if not exist dist mkdir dist
if not exist build mkdir build

python -m PyInstaller --clean tekpro_backup.spec --distpath dist --workpath build || exit /b 1

REM Build installer (modern)
set "ISCC=C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
IF NOT EXIST installer.iss GOTO no_installer_modern
echo [INFO] Building installer (modern)...
IF EXIST "%ISCC%" (
  CALL "%ISCC%" "%cd%\installer.iss"
) ELSE (
  echo [WARN] Inno Setup not found at "%ISCC%". Skipping installer build.
)
GOTO after_installer_modern
:no_installer_modern
echo [WARN] installer.iss not found. Skipping installer build.
:after_installer_modern

echo [DONE] Modern build finished. Output in .\dist and installer in .\Output
exit /b 0
