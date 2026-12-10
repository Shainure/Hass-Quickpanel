; Inno Setup script for the HASS Quickpanel installer.
;
; Built by packaging/windows/build.ps1, which passes:
;   AppVersion  the version from src/version.py
;   StageDir    the folder with the program ready to copy: src\, assets\
;               and LICENSE, plus python\ (embeddable Python + packages) in
;               the full build only
;   Online      defined for the online setup, which has no python\ folder.
;               It downloads Python and PySide6 (or uses a Python 3.12 the
;               user chooses) after the files are in place.
;
; Install and update rules:
;   - The AppId never changes, so running a newer setup updates the program
;     in place. The same wizard serves a first install and an update.
;   - The program lives in the user's own programs folder. No administrator
;     rights are needed.
;   - Settings, the Home Assistant login and the cache are outside the program
;     folder and are never touched by install or update. Uninstalling asks
;     whether to remove them too (the default is to keep them).

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef AppBuild
  #define AppBuild "dev"
#endif
#ifndef StageDir
  #define StageDir "..\..\build\stage"
#endif
#ifdef Online
  #define Suffix "-Online"
#else
  #define Suffix ""
#endif

#define AppName "HASS Quickpanel"
#define AppPublisher "Shainure"

[Setup]
AppId={{EE527A94-2815-491F-9436-19ABD3988350}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion} ({#AppBuild})
AppPublisher={#AppPublisher}
AppPublisherURL=https://github.com/Shainure/Hass-Quickpanel
AppSupportURL=https://github.com/Shainure/Hass-Quickpanel/issues
AppComments=Home Assistant companion panel and shortcuts
VersionInfoVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\..\dist
OutputBaseFilename=HASS-Quickpanel{#Suffix}-Setup-{#AppVersion}-{#AppBuild}
SetupIconFile={#StageDir}\assets\hass-quickpanel.ico
UninstallDisplayIcon={app}\assets\hass-quickpanel.ico
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UsePreviousAppDir=yes
UsePreviousGroup=yes
CloseApplications=no
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; Flags: unchecked

[Files]
Source: "{#StageDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "stop-app.ps1"; DestDir: "{tmp}"; Flags: dontcopy

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\src\main.py"""; WorkingDir: "{app}"; IconFilename: "{app}\assets\hass-quickpanel.ico"; Comment: "Home Assistant companion panel and shortcuts"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\src\main.py"""; WorkingDir: "{app}"; IconFilename: "{app}\assets\hass-quickpanel.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\src\main.py"""; WorkingDir: "{app}"; Description: "Start {#AppName}"; Flags: nowait postinstall skipifsilent; Check: RuntimeOK

[InstallDelete]
; The Start Menu entry the old name created (the app also moves its Run entry).
Type: files; Name: "{userprograms}\HASS Companion.lnk"

[UninstallDelete]
; Everything the program created while it ran (bytecode caches and the like).
Type: filesandordirs; Name: "{app}"

[Code]

var
  // True when the online setup could not set up Python and PySide6.
  RuntimeFailed: Boolean;

  // Online setup only: the choice of Python and the page for python.exe.
  RuntimePage: TInputOptionWizardPage;
  PythonPage: TInputFileWizardPage;

const
  // The Credential Manager target the token was saved under. It keeps the
  // old name on purpose (see secret_store.py), so it is the same on every
  // version.
  TokenTarget = 'HASSCompanion/HomeAssistantToken';

  // The autostart entries (HKCU Run) the app writes: the current name and
  // the one earlier versions used.
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  RunValueNames = 'HASS Quickpanel|HASS Companion';

// Runs stop-app.ps1: "check" exits 0 when HASS Quickpanel is running, and
// "stop" closes it. The script finds copies in the install folder and the
// copy named by the instance lock, wherever it was started from.
function RunAppScript(Mode: String): Integer;
var
  ResultCode: Integer;
begin
  ExtractTemporaryFile('stop-app.ps1');
  Exec('powershell.exe',
       '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{tmp}\stop-app.ps1') +
       '" -AppFolder "' + ExpandConstant('{app}') +
       '" -LockFile "' + ExpandConstant('{userappdata}\hass-quickpanel\instance.lock') +
       '" -Mode ' + Mode,
       '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := ResultCode;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';

  // Asks before closing the app, so the user can cancel. A silent install
  // (used by updates) closes it without asking.
  if RunAppScript('check') = 0 then
  begin
    if (not WizardSilent()) and
       (MsgBox('HASS Quickpanel is running. Setup has to close it first. Close it and continue?',
               mbConfirmation, MB_YESNO) = IDNO) then
    begin
      Result := 'Setup was cancelled. HASS Quickpanel is still running.';
      Exit;
    end;
  end;

  RunAppScript('stop');
end;

// Removes the autostart entries that start this program. An entry that
// starts something else is left alone. During an update the new version
// starts once after installing and writes its entry again.
procedure RemoveAutostart(AppFolder: String);
var
  Names: String;
  Name: String;
  Command: String;
  Separator: Integer;
begin
  Names := RunValueNames;

  while Names <> '' do
  begin
    Separator := Pos('|', Names);

    if Separator > 0 then
    begin
      Name := Copy(Names, 1, Separator - 1);
      Names := Copy(Names, Separator + 1, Length(Names));
    end
    else
    begin
      Name := Names;
      Names := '';
    end;

    if RegQueryStringValue(HKCU, RunKey, Name, Command) then
      if Pos(Lowercase(AppFolder), Lowercase(Command)) > 0 then
        RegDeleteValue(HKCU, RunKey, Name);
  end;
end;

// Whether a silent uninstall was asked to delete the data as well.
function PurgeRequested(): Boolean;
begin
  Result := CompareText(ExpandConstant('{param:PURGEDATA|no}'), 'yes') = 0;
end;

procedure DeleteUserData();
var
  ResultCode: Integer;
begin
  DelTree(ExpandConstant('{userappdata}\hass-quickpanel'), True, True, True);
  DelTree(ExpandConstant('{localappdata}\hass-quickpanel'), True, True, True);
  Exec('cmdkey.exe', '/delete:' + TokenTarget, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

function RuntimeOK(): Boolean;
begin
  Result := not RuntimeFailed;
end;

#ifdef Online

// Silent installs take their choice from the command line:
//   /RUNTIME=download (default) or /RUNTIME=existing /PYTHON="...\python.exe"
function UseExistingPython(): Boolean;
begin
  if WizardSilent() then
    Result := CompareText(ExpandConstant('{param:RUNTIME|download}'), 'existing') = 0
  else
    Result := RuntimePage.Values[1];
end;

function ChosenPython(): String;
begin
  if WizardSilent() then
    Result := ExpandConstant('{param:PYTHON|}')
  else
    Result := PythonPage.Values[0];
end;

procedure InitializeWizard();
var
  Default: String;
begin
  // The build is shown on the first page, under the name of the program.
  WizardForm.WelcomeLabel2.Caption := WizardForm.WelcomeLabel2.Caption + #13#10#13#10 +
    'Version {#AppVersion}, build {#AppBuild}.';

  RuntimePage := CreateInputOptionPage(wpSelectDir,
    'Python and the Qt libraries',
    'How should setup get them?',
    'HASS Quickpanel runs on Python 3.12 with PySide6. Setup can download both, ' +
    'or use a Python 3.12 that is already on this computer.',
    True, False);
  RuntimePage.Add('Download them now (recommended). Needs internet, about 700 MB, several minutes.');
  RuntimePage.Add('Use a Python 3.12 I already have');
  RuntimePage.Values[0] := True;

  PythonPage := CreateInputFilePage(RuntimePage.ID,
    'Your Python 3.12',
    'Choose python.exe',
    'Choose the python.exe of a Python 3.12 install. Keep that Python installed: ' +
    'HASS Quickpanel uses it.');
  PythonPage.Add('python.exe:', 'Executable files|python.exe', '.exe');

  Default := ExpandConstant('{localappdata}\Programs\Python\Python312\python.exe');
  if FileExists(Default) then
    PythonPage.Values[0] := Default;
end;

function ShouldSkipPage(CurPageID: Integer): Boolean;
begin
  Result := False;
  if CurPageID = PythonPage.ID then
    Result := not UseExistingPython();
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Python: String;
  ResultCode: Integer;
begin
  Result := True;

  if CurPageID = PythonPage.ID then
  begin
    Python := PythonPage.Values[0];

    if not FileExists(Python) then
    begin
      MsgBox('Choose the python.exe file of a Python 3.12 install.', mbError, MB_OK);
      Result := False;
      exit;
    end;

    if (not Exec(Python, '-c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)"',
                 '', SW_HIDE, ewWaitUntilTerminated, ResultCode)) or (ResultCode <> 0) then
    begin
      MsgBox('That is not a Python 3.12 install. Choose the python.exe of Python 3.12.', mbError, MB_OK);
      Result := False;
    end;
  end;
end;

// Runs setup-runtime.ps1 from the program folder. Shows a busy bar while it
// works, because a download can take several minutes.
function RunRuntimeSetup(): Boolean;
var
  ResultCode: Integer;
  Params: String;
  LogFile: String;
  Lines: TArrayOfString;
  Last: String;
begin
  LogFile := ExpandConstant('{tmp}\hq-runtime.log');

  Params :=
    '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\setup-runtime.ps1') + '"' +
    ' -AppDir "' + ExpandConstant('{app}') + '"' +
    ' -Requirements "' + ExpandConstant('{app}\requirements-windows.txt') + '"' +
    ' -Log "' + LogFile + '"';

  if UseExistingPython() then
    Params := Params + ' -Mode existing -ExistingPython "' + ChosenPython() + '"'
  else
    Params := Params + ' -Mode download';

  WizardForm.StatusLabel.Caption :=
    'Setting up Python and PySide6. This can take several minutes...';
  WizardForm.ProgressGauge.Style := npbstMarquee;

  try
    Exec('powershell.exe', Params, '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  finally
    WizardForm.ProgressGauge.Style := npbstNormal;
  end;

  Result := ResultCode = 0;

  if not Result then
  begin
    Last := '';
    if LoadStringsFromFile(LogFile, Lines) and (GetArrayLength(Lines) > 0) then
      Last := Lines[GetArrayLength(Lines) - 1];

    MsgBox('Setup could not set up Python and PySide6.' + #13#10 + Last + #13#10#13#10 +
           'Run this installer again to finish. Your settings are not changed.',
           mbError, MB_OK);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    RuntimeFailed := not RunRuntimeSetup();
end;

#endif

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Answer: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    RunAppScript('stop');
    RemoveAutostart(ExpandConstant('{app}'));
  end;

  if CurUninstallStep = usPostUninstall then
  begin
    // Settings, the login and the cache are kept unless the user asks for
    // them to go. The default answer keeps them.
    if UninstallSilent then
    begin
      if PurgeRequested() then
        DeleteUserData();
      exit;
    end;

    Answer := MsgBox(
      'Also delete your HASS Quickpanel settings, shortcuts, Home Assistant login and cache?' + #13#10 + #13#10 +
      'Choose No to keep them. A reinstall then brings them back.' + #13#10 + #13#10 +
      'Choose Yes to delete them. The saved access token in Windows Credential Manager is removed too.',
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2);

    if Answer = IDYES then
      DeleteUserData();
  end;
end;
