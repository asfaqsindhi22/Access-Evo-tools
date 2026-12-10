; One-click installer for Local Care Assistant. Per-user install: no admin rights needed.
#define AppVersion GetEnv("LCA_VERSION")
#if AppVersion == ""
  #define AppVersion "0.1.7"
#endif

[Setup]
AppId={{6C2E5B0A-4F7D-4C1B-9E3A-2B8D7A51C0F4}
AppName=Local Care Assistant
AppVersion={#AppVersion}
AppPublisher=Local Care Assistant
DefaultDirName={localappdata}\Programs\LocalCareAssistant
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=LocalCareAssistant-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
UninstallDisplayName=Local Care Assistant
CloseApplications=yes

[Files]
Source: "..\build\app\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "launch.vbs"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userdesktop}\Local Care Assistant"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\launch.vbs"""; WorkingDir: "{app}"
Name: "{userprograms}\Local Care Assistant"; Filename: "{sys}\wscript.exe"; Parameters: """{app}\launch.vbs"""; WorkingDir: "{app}"

[Run]
Filename: "{sys}\wscript.exe"; Parameters: """{app}\launch.vbs"""; Description: "Open Local Care Assistant now"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; Temp files made from client data are always removed. Saved reports are kept.
Type: filesandordirs; Name: "{localappdata}\LocalCareAssistant\work"
Type: filesandordirs; Name: "{localappdata}\LocalCareAssistant\browser-profile"
Type: files; Name: "{localappdata}\LocalCareAssistant\instance.json"
Type: filesandordirs; Name: "{localappdata}\LocalCareAssistant\archive"
Type: filesandordirs; Name: "{localappdata}\LocalCareAssistant\clients"
Type: filesandordirs; Name: "{app}"

[Code]
// Stop a running copy (a windowless pythonw from this install) before updating or uninstalling.
procedure StopRunningApp();
var
  Code: Integer;
  Dir: String;
begin
  Dir := ExpandConstant('{localappdata}\Programs\LocalCareAssistant\*');
  Exec('powershell.exe',
    '-NoProfile -Command "Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object { $_.Path -like ''' + Dir + ''' } | Stop-Process -Force"',
    '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopRunningApp();
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  StopRunningApp();
  Result := True;
end;
