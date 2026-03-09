; Inno Setup script for Where Was I?
; Download Inno Setup free from: https://jrsoftware.org/isinfo.php

#define AppName        "Where Was I?"
#define AppNameSafe    "Where Was I"
#define AppExeName     "WhereWasI.exe"
#define AppVersion     "0.1.0"
#define AppPublisher   ""
#define AppURL         ""

[Setup]
AppId={{E7A3F2B1-9C4D-4E6F-A1B2-3C4D5E6F7A8B}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisherURL={#AppURL}
AppSupportURL={#AppURL}
AppUpdatesURL={#AppURL}
DefaultDirName={autopf}\WhereWasI
DefaultGroupName={#AppNameSafe}
AllowNoIcons=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=dist
OutputBaseFilename=WhereWasI-Setup
SetupIconFile=assets\where_was_i.ico
Compression=lzma
SolidCompression=yes
WizardStyle=modern
WindowVisible=no
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon";  Description: "{cm:CreateDesktopIcon}";       GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "startupentry"; Description: "Start automatically with Windows"; GroupDescription: "Startup:"; Flags: checkedonce

[Files]
Source: "dist\{#AppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppNameSafe}";           Filename: "{app}\{#AppExeName}"
Name: "{group}\Uninstall {#AppNameSafe}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppNameSafe}";     Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; \
    ValueType: string; ValueName: "WhereWasI"; \
    ValueData: """{app}\{#AppExeName}"""; \
    Flags: uninsdeletevalue; Tasks: startupentry

[Run]
Filename: "{app}\{#AppExeName}"; \
    Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; \
    Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "taskkill.exe"; Parameters: "/f /im {#AppExeName}"; Flags: skipifdoesntexist runhidden; RunOnceId: "KillApp"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
