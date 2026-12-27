; Inno Setup script. Run build.bat first, then compile this in Inno Setup.
[Setup]
AppName=ReClaude
AppVersion=1.4.0
AppPublisher=Reyny Mark Mabeza
DefaultDirName={localappdata}\ReClaude
DefaultGroupName=ReClaude
PrivilegesRequired=lowest
OutputBaseFilename=ReClaude-Setup
OutputDir=dist
Compression=lzma2
SolidCompression=yes
SetupIconFile=reclaude.ico
UninstallDisplayIcon={app}\ReClaude.exe

[Files]
Source: "dist\ReClaude.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\ReClaude"; Filename: "{app}\ReClaude.exe"
Name: "{userdesktop}\ReClaude"; Filename: "{app}\ReClaude.exe"

[Run]
Filename: "{app}\ReClaude.exe"; Description: "Launch ReClaude"; Flags: nowait postinstall skipifsilent
