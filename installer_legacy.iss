#define MyAppName "Tekpro Backup (Legacy)"
#define MyAppVersion "1.0"
#define MyAppPublisher "Tekpro"
#define MyAppURL "https://tekpro.com"
#define MyAppExeName "TekproBackup_Legacy.exe"

[Setup]
; AppId must be unique if you want both modern and legacy to coexist
AppId={{B2A6C1E4-7F23-4CF1-9C77-2F0B5B3C9A7D}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
; Install under the user's profile to avoid UAC prompts
DefaultDirName={localappdata}\TekproBackupLegacy
DefaultGroupName={#MyAppName}
OutputBaseFilename=TekproBackup-Setup-legacy
Compression=lzma
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\{#MyAppExeName}
SetupIconFile=assets\icon.ico
; Smart privilege handling: try without elevation first, elevate if needed
PrivilegesRequired=lowest
; Allow elevation via dialog and command line when needed
PrivilegesRequiredOverridesAllowed=dialog commandline
; Allow user to choose installation directory
DisableDirPage=no
; Close the running app and restart it after install when possible
CloseApplications=yes
RestartApplications=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "startup"; Description: "Run on Windows startup"; GroupDescription: "Windows Startup:"

[Files]
Source: "dist_legacy\*.*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "assets\*.*"; DestDir: "{app}\assets"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; WorkingDir: "{app}"

[Run]
; Launch app always, even when installer runs silently
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait; WorkingDir: "{app}"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; \
ValueName: "{#MyAppName}"; \
ValueData: """{app}\{#MyAppExeName}"" --minimized"; \
Tasks: startup; Flags: uninsdeletevalue

[InstallDelete]
Type: files; Name: "{userstartup}\{#MyAppName}.lnk"
