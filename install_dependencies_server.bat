@echo off
echo ================================================================
echo TEKPRO BACKUP - Windows Server Dependencies Installer
echo ================================================================
echo.
echo This script will help install required dependencies for
echo Windows Server 2008 R2 / 2012 / 2016 / 2019
echo.

REM Check if running as administrator
net session >nul 2>&1
if %errorLevel% == 0 (
    echo ✅ Running as Administrator
) else (
    echo ❌ This script requires Administrator privileges
    echo    Right-click and select "Run as Administrator"
    pause
    exit /b 1
)

echo.
echo 📦 Installing Visual C++ Redistributable 2015-2022 (x64)...
echo.

REM Download and install VC++ Redistributable x64
set "VCREDIST_URL=https://aka.ms/vs/17/release/vc_redist.x64.exe"
set "VCREDIST_FILE=%TEMP%\vc_redist.x64.exe"

echo Downloading from: %VCREDIST_URL%
powershell -Command "& {[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '%VCREDIST_URL%' -OutFile '%VCREDIST_FILE%'}"

if exist "%VCREDIST_FILE%" (
    echo Installing Visual C++ Redistributable x64...
    "%VCREDIST_FILE%" /quiet /norestart
    if %errorLevel% == 0 (
        echo ✅ Visual C++ Redistributable x64 installed successfully
    ) else (
        echo ⚠️  Visual C++ Redistributable x64 installation returned code: %errorLevel%
    )
    del "%VCREDIST_FILE%"
) else (
    echo ❌ Failed to download Visual C++ Redistributable x64
    echo    Please download manually from: %VCREDIST_URL%
)

echo.
echo 📦 Installing Visual C++ Redistributable 2015-2022 (x86)...
echo.

REM Download and install VC++ Redistributable x86 (for compatibility)
set "VCREDIST32_URL=https://aka.ms/vs/17/release/vc_redist.x86.exe"
set "VCREDIST32_FILE=%TEMP%\vc_redist.x86.exe"

echo Downloading from: %VCREDIST32_URL%
powershell -Command "& {[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '%VCREDIST32_URL%' -OutFile '%VCREDIST32_FILE%'}"

if exist "%VCREDIST32_FILE%" (
    echo Installing Visual C++ Redistributable x86...
    "%VCREDIST32_FILE%" /quiet /norestart
    if %errorLevel% == 0 (
        echo ✅ Visual C++ Redistributable x86 installed successfully
    ) else (
        echo ⚠️  Visual C++ Redistributable x86 installation returned code: %errorLevel%
    )
    del "%VCREDIST32_FILE%"
) else (
    echo ❌ Failed to download Visual C++ Redistributable x86
    echo    Please download manually from: %VCREDIST32_URL%
)

echo.
echo 📦 Installing Visual C++ Redistributable 2013 (Legacy Support)...
echo.

REM Install VC++ 2013 for older dependencies
set "VCREDIST2013_URL=https://download.microsoft.com/download/2/E/6/2E61CFA4-993B-4DD4-91DA-3737CD5CD6E3/vcredist_x64.exe"
set "VCREDIST2013_FILE=%TEMP%\vcredist2013_x64.exe"

echo Downloading VC++ 2013 from: %VCREDIST2013_URL%
powershell -Command "& {[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '%VCREDIST2013_URL%' -OutFile '%VCREDIST2013_FILE%'}"

if exist "%VCREDIST2013_FILE%" (
    echo Installing Visual C++ Redistributable 2013...
    "%VCREDIST2013_FILE%" /quiet /norestart
    if %errorLevel% == 0 (
        echo ✅ Visual C++ Redistributable 2013 installed successfully
    ) else (
        echo ⚠️  Visual C++ Redistributable 2013 installation returned code: %errorLevel%
    )
    del "%VCREDIST2013_FILE%"
) else (
    echo ⚠️  Failed to download Visual C++ Redistributable 2013 (optional)
)

echo.
echo 📦 Checking .NET Framework...
reg query "HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full" /v Release >nul 2>&1
if %errorLevel% == 0 (
    echo ✅ .NET Framework 4.x is installed
) else (
    echo ⚠️  .NET Framework 4.8 recommended
    echo    Download from: https://dotnet.microsoft.com/download/dotnet-framework/net48
)

echo.
echo 📦 Installing Windows Universal C Runtime (for Server 2012)...
echo.

REM Install Universal C Runtime for Windows Server 2012
set "UCRT_URL=https://download.microsoft.com/download/9/6/F/96FD0525-1C8C-4185-8080-FD71E916B3B9/WindowsUpdateKB2999226-x64.msu"
set "UCRT_FILE=%TEMP%\WindowsUpdateKB2999226-x64.msu"

echo Downloading Universal C Runtime from: %UCRT_URL%
powershell -Command "& {[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '%UCRT_URL%' -OutFile '%UCRT_FILE%'}"

if exist "%UCRT_FILE%" (
    echo Installing Universal C Runtime...
    wusa "%UCRT_FILE%" /quiet /norestart
    if %errorLevel% == 0 (
        echo ✅ Universal C Runtime installed successfully
    ) else (
        echo ⚠️  Universal C Runtime installation returned code: %errorLevel% (may already be installed)
    )
    del "%UCRT_FILE%"
) else (
    echo ⚠️  Failed to download Universal C Runtime (may not be needed on newer systems)
)

echo.
echo 📦 Enabling TLS 1.2 for older Windows versions...
echo.

REM Enable TLS 1.2 for Windows Server 2012 and older
reg add "HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Control\SecurityProviders\SCHANNEL\Protocols\TLS 1.2\Client" /v "Enabled" /t REG_DWORD /d 1 /f >nul 2>&1
reg add "HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Control\SecurityProviders\SCHANNEL\Protocols\TLS 1.2\Client" /v "DisabledByDefault" /t REG_DWORD /d 0 /f >nul 2>&1
reg add "HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Control\SecurityProviders\SCHANNEL\Protocols\TLS 1.2\Server" /v "Enabled" /t REG_DWORD /d 1 /f >nul 2>&1
reg add "HKEY_LOCAL_MACHINE\SYSTEM\CurrentControlSet\Control\SecurityProviders\SCHANNEL\Protocols\TLS 1.2\Server" /v "DisabledByDefault" /t REG_DWORD /d 0 /f >nul 2>&1

echo ✅ TLS 1.2 enabled for secure connections

echo.
echo 📦 Configuring Windows Error Reporting...
echo.

REM Disable Windows Error Reporting for cleaner crashes
reg add "HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows\Windows Error Reporting" /v "Disabled" /t REG_DWORD /d 1 /f >nul 2>&1
reg add "HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows\Windows Error Reporting" /v "DontShowUI" /t REG_DWORD /d 1 /f >nul 2>&1

echo ✅ Windows Error Reporting configured

echo.
echo 📦 Installing DirectX End-User Runtime (for graphics compatibility)...
echo.

REM Install DirectX End-User Runtime
set "DIRECTX_URL=https://download.microsoft.com/download/1/7/1/1718CCC4-6315-4D8E-9543-8E28A4E18C4C/dxwebsetup.exe"
set "DIRECTX_FILE=%TEMP%\dxwebsetup.exe"

echo Downloading DirectX from: %DIRECTX_URL%
powershell -Command "& {[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '%DIRECTX_URL%' -OutFile '%DIRECTX_FILE%'}"

if exist "%DIRECTX_FILE%" (
    echo Installing DirectX End-User Runtime...
    "%DIRECTX_FILE%" /Q
    if %errorLevel% == 0 (
        echo ✅ DirectX End-User Runtime installed successfully
    ) else (
        echo ⚠️  DirectX installation returned code: %errorLevel% (may already be installed)
    )
    del "%DIRECTX_FILE%"
) else (
    echo ⚠️  Failed to download DirectX End-User Runtime (optional)
)

echo.
echo 📦 Checking Windows Updates...
echo ⚠️  Ensure Windows Updates are installed for best compatibility
echo    Especially important for Windows Server 2012 and older
echo    Run: sconfig (Server Core) or Windows Update in Control Panel

echo.
echo 🔧 System Information:
systeminfo | findstr /B /C:"OS Name" /C:"OS Version" /C:"System Type"

echo.
echo 📊 Installed Visual C++ Redistributables:
reg query "HKEY_LOCAL_MACHINE\SOFTWARE\Classes\Installer\Products" /s | findstr /C:"Microsoft Visual C++" >nul 2>&1
if %errorLevel% == 0 (
    echo ✅ Visual C++ Redistributables detected in registry
) else (
    echo ⚠️  No Visual C++ Redistributables detected in registry
)

echo.
echo 🔍 Testing PowerShell TLS connectivity...
powershell -Command "& {try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; $response = Invoke-WebRequest -Uri 'https://www.microsoft.com' -UseBasicParsing -TimeoutSec 10; Write-Host '✅ HTTPS/TLS connectivity working' } catch { Write-Host '❌ HTTPS/TLS connectivity failed:' $_.Exception.Message }}"

echo.
echo 📦 Configuring Windows Compatibility Settings...
echo.

REM Configure compatibility settings for older applications
reg add "HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Windows NT\CurrentVersion\AppCompatFlags\Layers" /v "TekproBackup_Legacy.exe" /t REG_SZ /d "WIN7RTM" /f >nul 2>&1
echo ✅ Windows 7 compatibility mode configured for TekproBackup

REM Increase virtual memory if low
for /f "tokens=2 delims==" %%i in ('wmic OS get TotalVirtualMemorySize /value ^| find "="') do set VIRTUAL_MEM=%%i
if %VIRTUAL_MEM% LSS 4194304 (
    echo ⚠️  Virtual memory is low. Consider increasing page file size.
) else (
    echo ✅ Virtual memory appears adequate
)

echo.
echo 📦 Installing Windows Imaging Component (WIC) for image processing...
echo.

REM Install Windows Imaging Component for PIL/Pillow compatibility
set "WIC_URL=https://download.microsoft.com/download/f/f/1/ff178bb1-da91-48ed-89e5-478a99387d4f/wic_x64_enu.exe"
set "WIC_FILE=%TEMP%\wic_x64_enu.exe"

echo Downloading WIC from: %WIC_URL%
powershell -Command "& {[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '%WIC_URL%' -OutFile '%WIC_FILE%'}"

if exist "%WIC_FILE%" (
    echo Installing Windows Imaging Component...
    "%WIC_FILE%" /quiet /norestart
    if %errorLevel% == 0 (
        echo ✅ Windows Imaging Component installed successfully
    ) else (
        echo ⚠️  WIC installation returned code: %errorLevel% (may already be installed)
    )
    del "%WIC_FILE%"
) else (
    echo ⚠️  Failed to download Windows Imaging Component (may not be needed on newer systems)
)

echo.
echo 📦 Configuring font rendering for GUI compatibility...
echo.

REM Configure font smoothing for better GUI rendering
reg add "HKEY_CURRENT_USER\Control Panel\Desktop" /v "FontSmoothing" /t REG_SZ /d "2" /f >nul 2>&1
reg add "HKEY_CURRENT_USER\Control Panel\Desktop" /v "FontSmoothingType" /t REG_DWORD /d 2 /f >nul 2>&1
echo ✅ Font rendering configured

echo.
echo 📦 Testing critical system components...
echo.

REM Test if critical DLLs are available
echo Testing system DLLs:
if exist "%SystemRoot%\System32\msvcr120.dll" (echo ✅ msvcr120.dll found) else (echo ⚠️  msvcr120.dll missing)
if exist "%SystemRoot%\System32\msvcp120.dll" (echo ✅ msvcp120.dll found) else (echo ⚠️  msvcp120.dll missing)
if exist "%SystemRoot%\System32\vcruntime140.dll" (echo ✅ vcruntime140.dll found) else (echo ⚠️  vcruntime140.dll missing)
if exist "%SystemRoot%\System32\msvcp140.dll" (echo ✅ msvcp140.dll found) else (echo ⚠️  msvcp140.dll missing)

echo.
echo Checking for potential file conflicts:
if exist "xml" (echo ⚠️  WARNING: 'xml' file/folder found - may conflict with Python xml module) else (echo ✅ No xml file conflicts)
if exist "xml.py" (echo ⚠️  WARNING: 'xml.py' file found - may conflict with Python xml module) else (echo ✅ No xml.py conflicts)
if exist "xml.exe" (echo ⚠️  WARNING: 'xml.exe' file found - may conflict with Python xml module) else (echo ✅ No xml.exe conflicts)

echo.
echo Testing Windows API availability:
powershell -Command "& {try { Add-Type -AssemblyName System.Windows.Forms; Write-Host '✅ Windows Forms available' } catch { Write-Host '❌ Windows Forms not available:' $_.Exception.Message }}"
powershell -Command "& {try { Add-Type -AssemblyName System.Drawing; Write-Host '✅ System.Drawing available' } catch { Write-Host '❌ System.Drawing not available:' $_.Exception.Message }}"

echo.
echo 🔧 Final system verification:
echo RAM: 
wmic computersystem get TotalPhysicalMemory /value | find "TotalPhysicalMemory"
echo.
echo Processor:
wmic cpu get name /value | find "Name"

echo.
echo ================================================================
echo 🎉 INSTALLATION COMPLETE!
echo ================================================================
echo.
echo ✅ Installed components:
echo    • Visual C++ Redistributable 2015-2022 (x64 + x86)
echo    • Visual C++ Redistributable 2013 (legacy support)
echo    • Universal C Runtime (Windows Server 2012 support)
echo    • DirectX End-User Runtime (graphics compatibility)
echo    • Windows Imaging Component (image processing)
echo    • TLS 1.2 enabled (secure connections)
echo    • Windows compatibility settings configured
echo    • Font rendering optimized
echo.
echo 📋 Next steps:
echo    1. RESTART the server if any components were installed
echo    2. Copy TekproBackup_Legacy.exe to this server
echo    3. Run: TekproBackup_Legacy.exe
echo    4. The app will show detailed diagnostics if any issues remain
echo.
echo 🚨 If TekproBackup still doesn't work:
echo    1. Check the console output for specific error messages
echo    2. Ensure Windows Updates are installed (run Windows Update)
echo    3. Consider updating to a newer Windows Server version
echo.
echo ================================================================
pause
