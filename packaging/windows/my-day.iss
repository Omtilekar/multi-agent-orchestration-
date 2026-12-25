; The setup file for Windows. Built by build.ps1. Installs for one user, so it needs no administrator.
#define Name "My day"

[Setup]
; Never change the AppId: a newer setup finds the older app by it.
AppId={{6E0B7C1A-52E4-4B57-9D0E-2B0B0F6C9A41}
AppName={#Name}
AppVersion={#Version}
AppPublisher=Om Tilekar
DefaultDirName={localappdata}\Programs\{#Name}
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19045
OutputBaseFilename=My-day-setup
SetupIconFile={#App}\my-day.ico
UninstallDisplayIcon={app}\my-day.ico
UninstallDisplayName={#Name}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no

[Messages]
WelcomeLabel2=This installs [name] for you. It shows your mail, Slack, GitHub and AI news on one page.%n%nEverything it reads stays on this PC. It cannot send, change or delete anything.

[Tasks]
Name: icon; Description: "Put an icon on the desktop"
Name: login; Description: "Open {#Name} when Windows starts"; Flags: unchecked

[InstallDelete]
; Files of an older version. Never the folders data, secrets and logs, which are the user's.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\src"

[Files]
Source: "{#App}\python\*"; DestDir: "{app}\python"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#App}\src\*"; DestDir: "{app}\src"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#App}\tests\*"; DestDir: "{app}\tests"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#App}\my-day.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#App}\settings.env"; DestDir: "{app}"; DestName: ".env"; Flags: onlyifdoesntexist uninsneveruninstall

[Icons]
Name: "{autoprograms}\{#Name}"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m harness.start"; WorkingDir: "{app}"; IconFilename: "{app}\my-day.ico"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m harness.start"; WorkingDir: "{app}"; IconFilename: "{app}\my-day.ico"; Tasks: icon

[Registry]
; The same value as in src/harness/core/windows_start.py. An update without this box ticked leaves it alone.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#Name}"; ValueData: """{app}\python\pythonw.exe"" -m harness.start --at-login"; Tasks: login
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "{#Name}"; Flags: uninsdeletevalue

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-m harness.start"; WorkingDir: "{app}"; Description: "Open {#Name} now"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; Python writes these while the app runs.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\src"

[Code]
procedure CloseApp;
var
  Code: Integer;
begin
  if FileExists(ExpandConstant('{app}\python\pythonw.exe')) then
  begin
    Exec(ExpandConstant('{app}\python\pythonw.exe'), '-m harness.start --quit', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code);
    Exec(ExpandConstant('{app}\python\pythonw.exe'), '-m harness.start --quit --fake', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code);
    Sleep(3000);
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  CloseApp;
  Result := '';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Code: Integer;
begin
  if Step <> usUninstall then
    Exit;
  CloseApp;
  if UninstallSilent then
    Exit;
  if MsgBox('Also delete your sign-ins and everything that {#Name} has saved on this PC?' + #13#10#13#10 +
    'Choose No if you want to install it again.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
  begin
    Exec(ExpandConstant('{app}\python\pythonw.exe'), '-m harness.start --forget', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code);
    DelTree(ExpandConstant('{app}\data'), True, True, True);
    DelTree(ExpandConstant('{app}\secrets'), True, True, True);
    DelTree(ExpandConstant('{app}\logs'), True, True, True);
    DeleteFile(ExpandConstant('{app}\.env'));
  end;
end;
