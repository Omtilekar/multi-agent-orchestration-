; The setup file for Windows. Built by build.ps1. Installs for one user, so it needs no administrator.
#define Name "My day"

[Setup]
; Never change the AppId: a newer setup finds the older app by it.
AppId={{6E0B7C1A-52E4-4B57-9D0E-2B0B0F6C9A41}
AppName={#Name}
AppVersion={#Version}
AppPublisher=Om Tilekar
DefaultDirName={localappdata}\Programs\{#Name}
DisableWelcomePage=no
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
WelcomeLabel2=This installs [name] for you. It shows your mail, Slack, GitHub and AI news on one page.%n%nYour mail, messages and calendar are read only on this PC. It never changes or deletes anything, and sends a reply only if you say yes to it.

[Tasks]
Name: icon; Description: "Put an icon on the desktop"
Name: login; Description: "Open {#Name} when Windows starts"; Flags: unchecked; Check: IsFirstInstall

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
Name: "{autoprograms}\{#Name}"; Filename: "{app}\python\pythonw.exe"; Parameters: "-I -m harness.start"; WorkingDir: "{app}"; IconFilename: "{app}\my-day.ico"
Name: "{autodesktop}\{#Name}"; Filename: "{app}\python\pythonw.exe"; Parameters: "-I -m harness.start"; WorkingDir: "{app}"; IconFilename: "{app}\my-day.ico"; Tasks: icon

[Registry]
; The same value as in src/harness/core/windows_start.py. Only at the first install: later the choice is made in the app.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "{#Name}"; ValueData: """{app}\python\pythonw.exe"" -I -m harness.start --at-login"; Tasks: login
; An earlier "off" in the settings of Windows would win.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"; ValueType: none; ValueName: "{#Name}"; Flags: deletevalue; Tasks: login
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: none; ValueName: "{#Name}"; Flags: uninsdeletevalue
; The app makes this one for its pop-ups.
Root: HKCU; Subkey: "Software\Classes\AppUserModelId\LocalHarness.MyDay"; ValueType: none; Flags: dontcreatekey uninsdeletekey

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-I -m harness.start"; WorkingDir: "{app}"; Description: "Open {#Name} now"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; Python writes these while the app runs.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\src"

[Code]
var
  FirstInstall: Boolean;

function InitializeSetup: Boolean;
begin
  FirstInstall := not RegKeyExists(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6E0B7C1A-52E4-4B57-9D0E-2B0B0F6C9A41}_is1');
  Result := True;
end;

function IsFirstInstall: Boolean;
begin
  Result := FirstInstall;
end;

function Run(Arguments: String): Boolean;
var
  Code: Integer;
begin
  Result := Exec(ExpandConstant('{app}\python\pythonw.exe'), '-I -m harness.start ' + Arguments,
    ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
end;

{ False if the app still runs. Its files could then not be replaced or deleted. }
function CloseApp: Boolean;
begin
  Result := True;
  if FileExists(ExpandConstant('{app}\python\pythonw.exe')) then
    Result := Run('--quit') and Run('--quit --fake');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not CloseApp then
    Result := '{#Name} is still running. Close it with the Quit button on its Profile page, or restart the PC. Then try again.';
end;

function InitializeUninstall: Boolean;
begin
  Result := CloseApp;
  if not Result then
    SuppressibleMsgBox('{#Name} is still running. Close it with the Quit button on its Profile page, or restart the PC. Then try again.',
      mbError, MB_OK, IDOK);
end;

function DeleteFolder(Name: String): Boolean;
begin
  Name := ExpandConstant('{app}\') + Name;
  if DirExists(Name) then
    DelTree(Name, True, True, True);
  Result := not DirExists(Name);
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Deleted: Boolean;
begin
  if (Step <> usUninstall) or UninstallSilent then
    Exit;
  if MsgBox('Also delete your sign-ins and everything that {#Name} has saved on this PC?' + #13#10#13#10 +
    'Choose No if you want to install it again.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) <> IDYES then
    Exit;
  if not Run('--forget') then
    MsgBox('Some access may still be open. End it yourself:' + #13#10#13#10 +
      'Google: myaccount.google.com/connections' + #13#10 +
      'Slack: slack.com/apps/manage' + #13#10 +
      'GitHub: github.com/settings/personal-access-tokens' + #13#10 +
      'Outside AI, if you connected one: the page of that company where you got the key', mbInformation, MB_OK);
  Deleted := DeleteFolder('data');
  Deleted := DeleteFolder('secrets') and Deleted;
  Deleted := DeleteFolder('logs') and Deleted;
  DeleteFile(ExpandConstant('{app}\.env'));
  if not Deleted then
    MsgBox('Some saved data could not be deleted. Delete this folder yourself:' + #13#10#13#10 + ExpandConstant('{app}'), mbError, MB_OK);
end;
