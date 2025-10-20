#define MyAppName "Tekpro Backup"
#define MyAppVersion "1.0"
#define MyAppPublisher "Tekpro"
#define MyAppURL "https://tekpro.com"
#define MyAppExeName "TekproBackup.exe"

[Setup]
; OJO: AppId debe ir con doble llave de cierre }}
; New AppId (per-user install lineage). Changing this avoids uninstalling old machine-wide installs
AppId={{7A6E3A2E-6C09-4E78-9B0D-0FF2A0C71F25}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
; Install under the user's profile to avoid UAC prompts
DefaultDirName={localappdata}\TekproBackup
DefaultGroupName={#MyAppName}
OutputBaseFilename=TekproBackup-Setup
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
; Show warning if user selects a directory that may require elevation
DirExistsWarning=auto
; Close the running app and restart it after install when possible
CloseApplications=yes
; Don't auto-restart closed apps; app handles its own restart
RestartApplications=no
; Don't reuse previous install dir
UsePreviousAppDir=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "startup"; Description: "Run on Windows startup"; GroupDescription: "Windows Startup:"

[Files]
; ONEDIR: copy the contents of the PyInstaller folder directly into {app}
Source: "dist\TekproBackup\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; Añadimos WorkingDir="{app}" para que al lanzar desde accesos directos use la carpeta de instalación
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon; WorkingDir: "{app}"

[Run]
; Lanzar app al finalizar SOLO si no es modo silencioso (evita doble lanzamiento en updates)
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait skipifsilent; WorkingDir: "{app}"

[Registry]
; Arranque único vía HKCU\Run. No hay WorkingDir en este caso → la app debe resolver rutas de assets en base a {app}.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; \
ValueName: "{#MyAppName}"; \
ValueData: """{app}\{#MyAppExeName}"" --minimized"; \
Tasks: startup; Flags: uninsdeletevalue

[InstallDelete]
; Limpia accesos directos de versiones previas en carpeta Startup
Type: files; Name: "{userstartup}\{#MyAppName}.lnk"
