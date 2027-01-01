; Inno Setup script: builds BeatFoundry-Setup.exe from the PyInstaller output.
#define AppName "Beat Foundry"
#define AppVersion "1.5.0"
[Setup]
AppId={{6E0B7C1E-5B0E-4D6B-9D3F-BEA7F0D2C101}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Beat Foundry
DefaultDirName={autopf}\Beat Foundry
DefaultGroupName=Beat Foundry
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=BeatFoundry-Setup-{#AppVersion}
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\BeatFoundry.exe
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible
WizardStyle=modern
ChangesAssociations=yes
PrivilegesRequiredOverridesAllowed=dialog

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Files]
Source: "..\dist\BeatFoundry\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Beat Foundry"; Filename: "{app}\BeatFoundry.exe"
Name: "{autodesktop}\Beat Foundry"; Filename: "{app}\BeatFoundry.exe"; Tasks: desktopicon

[Registry]
Root: HKA; Subkey: "Software\Classes\.bfproj"; ValueType: string; ValueData: "BeatFoundry.Project"; Flags: uninsdeletevalue
Root: HKA; Subkey: "Software\Classes\BeatFoundry.Project"; ValueType: string; ValueData: "Beat Foundry Project"; Flags: uninsdeletekey
Root: HKA; Subkey: "Software\Classes\BeatFoundry.Project\DefaultIcon"; ValueType: string; ValueData: "{app}\BeatFoundry.exe,0"
Root: HKA; Subkey: "Software\Classes\BeatFoundry.Project\shell\open\command"; ValueType: string; ValueData: """{app}\BeatFoundry.exe"" ""%1"""

[Run]
Filename: "{app}\BeatFoundry.exe"; Description: "Launch Beat Foundry"; Flags: nowait postinstall skipifsilent
