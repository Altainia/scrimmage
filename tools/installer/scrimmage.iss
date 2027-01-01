; The Scrimmage installer for Windows (d63ee2d:docs/superpowers/specs/2026-12-04-windows-installer-design.md).
; The maintenance page: 9f56790:docs/superpowers/specs/2026-12-30-installer-maintenance-design.md.
;
; Packs what tools/installer/build.py stages (python\, wheels\, app\, postinstall.py), installs it per-user into
; %LOCALAPPDATA%\Programs\Scrimmage (no admin), and runs postinstall.py with the private Python: pip, offline, from
; wheels\. Compile with Inno Setup 7:
;
;   python tools/installer/build.py tools/installer/out
;   "C:\Program Files\Inno Setup 7\ISCC.exe" /DAppVersion=<pyproject.toml's version> tools\installer\scrimmage.iss
;
; (/DStage=<folder> packs another staging folder; the default is out\ beside this script.) The installer is written
; to dist\ beside this script: ScrimmageSetup-<version>.exe.

#ifndef AppVersion
  #error Pass the release version: ISCC /DAppVersion=<pyproject.toml's version> scrimmage.iss
#endif
#ifndef Stage
  #define Stage "out"
#endif

; VersionInfoVersion must be numbers and dots: a pre-release's version (0.2.0rc1, 0.2.0a1, 0.2.0.dev1) is cut at its
; first other character, and a trailing dot dropped (0.2.0)
#define VersionEnd Len(AppVersion)
#define VersionCut 0
#define I
#sub ScanVersionChar
  #if VersionCut == 0 && Pos(Copy(AppVersion, I, 1), "0123456789.") == 0
    #expr VersionEnd = I - 1, VersionCut = 1
  #endif
#endsub
#for {I = 1; I <= Len(AppVersion); I++} ScanVersionChar
#define NumericVersion Copy(AppVersion, 1, VersionEnd)
#if NumericVersion != "" && Copy(NumericVersion, Len(NumericVersion), 1) == "."
  #define NumericVersion Copy(NumericVersion, 1, Len(NumericVersion) - 1)
#endif
#if NumericVersion == ""
  #error AppVersion must start with a number (as pyproject.toml's version does)
#endif

[Setup]
; fixed forever: a newer installer with the same AppId updates in place
AppId={{C65D7711-E101-4082-94E8-CF513CD2AFF7}
AppName=Scrimmage
AppVersion={#AppVersion}
AppPublisher=Scrimmage
AppPublisherURL=https://github.com/Altainia/scrimmage
AppSupportURL=https://github.com/Altainia/scrimmage/tree/main/docs/getting-started
AppUpdatesURL=https://github.com/Altainia/scrimmage/releases
VersionInfoVersion={#NumericVersion}
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Scrimmage
DisableDirPage=yes
DefaultGroupName=Scrimmage
DisableProgramGroupPage=yes
; the private Python is x64
SetupArchitecture=x64
ArchitecturesAllowed=x64compatible
; Scrimmage running (its console window open) holds python\ files: ask to close it before python\ is replaced
CloseApplications=yes
CloseApplicationsFilter=*.exe,*.dll,*.pyd
RestartApplications=no
OutputDir=dist
OutputBaseFilename=ScrimmageSetup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupLogging=yes
UninstallDisplayName=Scrimmage
; the Scrimmage icon (icon\scrimmage.svg; icon\make_ico.py makes the .ico)
SetupIconFile=icon\scrimmage.ico
UninstallDisplayIcon={app}\scrimmage.ico

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
InstallingPackages=Installing Scrimmage's Python packages (a few minutes)...
StepNotStarted=Scrimmage's install step couldn't start: %1
StepFailed=Installing Scrimmage failed, and Setup didn't finish. The install log is %1.
RunAgain=Scrimmage won't work until this finishes: run the Scrimmage installer again.
ModifyFailed=Scrimmage may not work until you run this installer again and choose Repair.
InventorWarning=Scrimmage is installed, but its Inventor add-in isn't:
InventorRemoveWarning=Scrimmage is installed, but its Inventor add-in couldn't be removed:
FinishedDocuments=The examples, scenarios and configs are in Documents\Scrimmage (%1), where Scrimmage starts.
FinishedInventor=To see Send to Scrimmage in Inventor, restart Inventor.
FinishedInventorLater=The Inventor add-in isn't installed. To add it later: close Inventor and run the Scrimmage installer again with Inventor add-in ticked.
FinishedInventorStill=The Inventor add-in is still there. To remove it: close Inventor and run the Scrimmage installer again, or open Scrimmage terminal from the Start menu and run: scrimmage inventor uninstall
; Inventor open while the add-in is added, updated (a full install keeps it) or removed: the Ready page's first
; line, and the finish page's restart line
InventorOpenAdd=Inventor is open. After installing, restart Inventor to see Send to Scrimmage.
InventorOpenUpdate=Inventor is open. Close it before you continue: while it runs, the Inventor add-in's files may be in use and can't be replaced.
InventorOpenRemove=Inventor is open. Close it before you continue: while it runs, the Inventor add-in's files may be in use and can't be removed.
FinishedInventorNext=Send to Scrimmage appears in Inventor the next time you start it.
FinishedInventorUpdated=To use the new copy of the Inventor add-in, restart Inventor.
FinishedInventorRemoved=Send to Scrimmage goes away when you restart Inventor.
ChangingParts=Changing Scrimmage's parts...
; the maintenance page (run again with Scrimmage installed)
MaintenanceCaption=Scrimmage is installed
MaintenanceHeading=Scrimmage %1 is installed. This installer is Scrimmage %2.
MaintenanceChoose=Choose what to do, then click Next.
MaintenanceOtherVersion=To add or remove parts without changing the version, run the Scrimmage %1 installer instead (the Releases page has every version).
MaintenanceBroken=Part of the installed Scrimmage is missing, so parts can't be added or removed: install it again to fix it.
ChoiceUpgrade=Upgrade to %1
ChoiceUpgradeNote=Replaces Scrimmage %2 with %1 (a few minutes); you can change the parts next. Your files and settings stay.
ChoiceParts=Add or remove parts
ChoicePartsNote=Tick or untick Robot code and the Inventor add-in. Nothing else changes.
ChoiceRepair=Repair
ChoiceRepairNote=Installs this version again with the same parts (a few minutes). Your files and settings stay.
ChoiceUninstall=Uninstall
ChoiceUninstallNote=Removes Scrimmage. Documents\Scrimmage and your settings stay.
ChoiceReplace=Replace with this older version
ChoiceReplaceNote=Replaces Scrimmage %2 with the older %1 (a few minutes). Your files and settings stay.
UninstallNotStarted=The uninstaller couldn't start: %1
NothingToChange=Nothing to change: tick or untick a part, or Cancel.
; the Ready page and finish page of Add or remove parts
PartRobot=Robot code
PartInventor=Inventor add-in
PartInventorGone=Inventor add-in (Inventor wasn't found)
PartsNothing=nothing
PartInstalled=%1 (installed)
ReadyAdd=Add: %1
ReadyRemove=Remove: %1
ReadyUpgrade=Upgrade: Scrimmage %1 to %2
RobotAdded=Robot code was added.
RobotRemoved=Robot code was removed.
InventorAdded=The Inventor add-in was added.
InventorRemoved=The Inventor add-in was removed.

[Types]
Name: "custom"; Description: "Custom"; Flags: iscustom

[Components]
Name: "scrimmage"; Description: "Scrimmage"; Types: custom; Flags: fixed
; unticking an installed part removes it (a full install leaves it out, a parts change removes it): no "deselecting
; these components will not uninstall them" warning
Name: "robot"; Description: "Robot code"; Types: custom; Flags: disablenouninstallwarning
; offered (and ticked) only when Inventor 2025 or later is installed: scrimmage/inventor_tools.py's find_inventor
Name: "inventor"; Description: "Inventor add-in"; Types: custom; Flags: disablenouninstallwarning; Check: InventorInstalled

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"

[Dirs]
; the shortcuts' working folder; never removed (a student's work lives there)
Name: "{userdocs}\Scrimmage"; Flags: uninsneveruninstall

[InstallDelete]
; fresh on every full install (upgrade, repair, replace): nothing a student added to them survives, nothing stale
; lingers; a parts change (add or remove parts) keeps them
Type: filesandordirs; Name: "{app}\python"; Check: FullInstall
Type: filesandordirs; Name: "{app}\app"; Check: FullInstall
Type: filesandordirs; Name: "{app}\wheels"; Check: FullInstall
; a component or task unticked on an update takes its shortcut with it (a parts change has no Tasks page)
Type: files; Name: "{group}\Build Scrimmage's Java support.lnk"; Components: not robot
Type: files; Name: "{userdesktop}\Scrimmage.lnk"; Tasks: not desktopicon; Check: FullInstall

[Files]
; SolidCompression decompresses everything stored before a file in its solid block, even what's skipped: each group
; after the icon starts its own block (solidbreak), so a parts change unpacks neither python\ nor app\, and wheels\
; only when Robot code is being added (Inno goes straight to a block's start)
Source: "icon\scrimmage.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Stage}\wheels\*"; DestDir: "{app}\wheels"; Flags: ignoreversion recursesubdirs createallsubdirs solidbreak; Check: NeedWheels
Source: "{#Stage}\python\*"; DestDir: "{app}\python"; Flags: ignoreversion recursesubdirs createallsubdirs solidbreak; Check: FullInstall
Source: "{#Stage}\app\*"; DestDir: "{app}\app"; Flags: ignoreversion recursesubdirs createallsubdirs; Check: FullInstall
; last, so every file is in place when its AfterInstall runs it; a failure there rolls the install back
Source: "{#Stage}\postinstall.py"; DestDir: "{app}"; Flags: ignoreversion solidbreak; AfterInstall: RunPostinstall

[Icons]
; the private Python runs Scrimmage directly, not through cmd: cmd can't use a UNC working folder (Documents redirected
; to \\server\...) and would start Scrimmage in C:\Windows. -s keeps a student's user-site packages out (Scrimmage passes
; it on to what it starts as PYTHONNOUSERSITE=1), -P keeps the working folder off sys.path (a student's numpy.py there
; can't shadow a package); scrimmage edit titles the window "Scrimmage" and says to keep it open. Inno recreates every
; entry whose conditions pass: on a parts change only the Java one (Robot code's) is, and only when Robot code is being
; added, so a shortcut a student deleted doesn't come back (Check: OtherShortcuts, JavaShortcut)
Name: "{group}\Scrimmage"; Filename: "{app}\python\python.exe"; Parameters: "-s -P -m scrimmage edit"; WorkingDir: "{userdocs}\Scrimmage"; IconFilename: "{app}\scrimmage.ico"; Comment: "Start Scrimmage"; Check: OtherShortcuts
Name: "{userdesktop}\Scrimmage"; Filename: "{app}\python\python.exe"; Parameters: "-s -P -m scrimmage edit"; WorkingDir: "{userdocs}\Scrimmage"; IconFilename: "{app}\scrimmage.ico"; Comment: "Start Scrimmage"; Tasks: desktopicon; Check: OtherShortcuts
Name: "{group}\Scrimmage terminal"; Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoExit -NoLogo -Command ""$env:PYTHONNOUSERSITE='1'; $env:PATH='{code:PsApp}\python\Scripts;{code:PsApp}\python;' + $env:PATH; $Host.UI.RawUI.WindowTitle='Scrimmage terminal'; Write-Host 'Scrimmage commands work here, e.g. scrimmage bench run examples\bench\pinch_car.toml'"""; WorkingDir: "{userdocs}\Scrimmage"; Comment: "A PowerShell window where Scrimmage's commands work"; Check: OtherShortcuts
; cmd for pause; its working folder is the install folder (always a drive path; java build doesn't use the working folder)
Name: "{group}\Build Scrimmage's Java support"; Filename: "{cmd}"; Parameters: "/c ""title Build Scrimmage's Java support&& set PYTHONNOUSERSITE=1&& echo This builds Scrimmage's Java support. Install WPILib first. It needs the internet this once: it downloads ASM and Gradle.&& echo.&& ""{app}\python\Scripts\scrimmage.exe"" java build & pause"""; WorkingDir: "{app}"; Comment: "Build Scrimmage's Java support for Java robot code (needs WPILib and the internet once)"; Components: robot; Check: JavaShortcut
Name: "{group}\Scrimmage guides"; Filename: "https://github.com/Altainia/scrimmage/tree/main/docs/getting-started"; Comment: "Scrimmage's getting-started guides"; Check: OtherShortcuts

[UninstallRun]
; removes the Inventor add-in only when it names this Scrimmage; skipped when a failed update left no python.exe
Filename: "{app}\python\python.exe"; Parameters: "-E -s ""{app}\postinstall.py"" uninstall --root ""{app}"""; Flags: runhidden skipifdoesntexist; RunOnceId: "RemoveInventorAddin"

[UninstallDelete]
; what pip and Python wrote (Scripts, site-packages, __pycache__), the wheels a failed install kept, the install log
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\wheels"
Type: files; Name: "{app}\install.log"

[Code]
const
  OLDEST_INVENTOR = 2025;   { inventor_tools.OLDEST: the first to load .NET 8 add-ins }
  { Inno's Apps-list entry for this AppId, per-user (PrivilegesRequired=lowest) }
  UNINSTALL_KEY = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{C65D7711-E101-4082-94E8-CF513CD2AFF7}_is1';
  { the installed version against this installer's: older (or a different build of the same numbers), the same, newer }
  VC_OLDER = 0;
  VC_SAME = 1;
  VC_NEWER = 2;

var
  InventorProblem: String;   { postinstall's message when the add-in step failed (exit 2 or 3) }
  ModifyMode: Boolean;       { Add or remove parts (the maintenance page's choice); False: a full install }
  KeepParts: Boolean;        { a silent /MODIFY without /COMPONENTS: nothing added or removed }
  PartsBefore: String;       { the installed parts, a comma list of robot, inventor (postinstall status) }
  Installed: Boolean;        { an Apps-list entry whose folder is there; False: a first install }
  Broken: Boolean;           { installed, but python.exe, app\ or app\INSTALLED_BY_SETUP is missing }
  InstalledDir: String;      { the entry's InstallLocation, no trailing backslash }
  InstalledVersion: String;  { the entry's DisplayVersion }
  VersionCase: Integer;      { VC_OLDER, VC_SAME or VC_NEWER }
  UninstallExe: String;      { the entry's UninstallString, unquoted }
  UninstallOK: Boolean;      { the uninstaller is there: Uninstall is offered }
  RecordParts: String;       { Inno's record of the ticked parts, a comma list without scrimmage }
  StatusOK: Boolean;         { postinstall status ran: PartsBefore is what the computer has }
  StatusParts: String;       { status's line, when it ran }
  ShowMaintenance: Boolean;  { the maintenance page is shown (installed, not silent) }
  MaintPage: TInputOptionWizardPage;
  MaintChoices: TArrayOfString;  { the page's choices in order: upgrade, parts, repair, uninstall, replace }
  MaintChoice: String;       { the one chosen; empty when the page wasn't shown }
  Uninstalling: Boolean;     { the uninstaller was started: Setup closes without "Exit Setup?" }
  PartsMarked: Boolean;      { the parts page's installed parts are named so (once: Back keeps the names) }

{ A full install (first install, upgrade, repair, replace): python\ and app\ replaced, postinstall's install. }
function FullInstall: Boolean;
begin
  Result := not ModifyMode;
end;

{ The [Icons] entries other than Robot code's Java one: a parts change leaves them alone. }
function OtherShortcuts: Boolean;
begin
  Result := not ModifyMode;
end;

{ Whether the comma list List holds Part. }
function ListHas(const List, Part: String): Boolean;
begin
  Result := Pos(',' + Part + ',', ',' + List + ',') > 0;
end;

{ The wizard's ticked parts, a comma list without scrimmage (always there). }
function PartsNow: String;
var
  Parts: TArrayOfString;
  I: Integer;
begin
  Result := '';
  Parts := StringSplit(WizardSelectedComponents(False), [','], stExcludeEmpty);
  for I := 0 to GetArrayLength(Parts) - 1 do
    if Parts[I] <> 'scrimmage' then
    begin
      if Result <> '' then
        Result := Result + ',';
      Result := Result + Parts[I];
    end;
end;

{ The parts in comma list A but not in B, a comma list. }
function PartsMinus(const A, B: String): String;
var
  Parts: TArrayOfString;
  I: Integer;
begin
  Result := '';
  Parts := StringSplit(A, [','], stExcludeEmpty);
  for I := 0 to GetArrayLength(Parts) - 1 do
    if not ListHas(B, Parts[I]) then
    begin
      if Result <> '' then
        Result := Result + ',';
      Result := Result + Parts[I];
    end;
end;

{ A parts change's additions: ticked now and not installed. None for a silent /MODIFY without /COMPONENTS (it does
  nothing, even when Inventor is gone and the add-in, no longer offered, would otherwise count as unticked). }
function PartsAdded: String;
begin
  if KeepParts then
    Result := ''
  else
    Result := PartsMinus(PartsNow, PartsBefore);
end;

{ A parts change's removals: installed and not ticked now; none for a silent /MODIFY without /COMPONENTS. }
function PartsRemoved: String;
begin
  if KeepParts then
    Result := ''
  else
    Result := PartsMinus(PartsBefore, PartsNow);
end;

{ Whether Inventor is running (Inventor.exe, through WMI); a failed check is logged and counts as not running. }
function InventorRunning: Boolean;
var
  Locator, Service, Procs: Variant;
begin
  Result := False;
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('.', 'root\CIMV2');
    Procs := Service.ExecQuery('SELECT ProcessId FROM Win32_Process WHERE Name = ''Inventor.exe''');
    Result := Procs.Count > 0;
  except
    Log('Couldn''t check whether Inventor is running: ' + GetExceptionMessage);
  end;
  Log(Format('Inventor running: %d', [Ord(Result)]));
end;

{ What happens to the Inventor add-in: add (not installed, now ticked), update (installed, and a full install keeps
  it: Upgrade, Repair, Replace), remove (unticked), or nothing. }
function InventorAction: String;
begin
  Result := '';
  if ListHas(PartsRemoved, 'inventor') then
    Result := 'remove'
  else if ModifyMode then
  begin
    if ListHas(PartsAdded, 'inventor') then
      Result := 'add';
  end
  else if WizardIsComponentSelected('inventor') then
  begin
    if Installed and ListHas(PartsBefore, 'inventor') then
      Result := 'update'
    else
      Result := 'add';
  end;
end;

{ The Ready page's first line when Inventor is open and the add-in changes; empty otherwise. }
function InventorOpenNote: String;
begin
  Result := '';
  if (InventorAction = '') or not InventorRunning then
    Exit;
  case InventorAction of
    'add':
      Result := CustomMessage('InventorOpenAdd');
    'update':
      Result := CustomMessage('InventorOpenUpdate');
    'remove':
      Result := CustomMessage('InventorOpenRemove');
  end;
end;

{ The finish page's line on restarting Inventor after the add-in step worked (Inventor checked again: it may have
  been closed meanwhile); empty when there's nothing to say. }
function InventorRestartLine: String;
var
  Running: Boolean;
begin
  Result := '';
  Running := InventorRunning;
  case InventorAction of
    'add':
      if Running then
        Result := CustomMessage('FinishedInventor')
      else
        Result := CustomMessage('FinishedInventorNext');
    'update':
      if Running then
        Result := CustomMessage('FinishedInventorUpdated');
    'remove':
      if Running then
        Result := CustomMessage('FinishedInventorRemoved');
  end;
end;

{ A parts change that ticks Robot code (it wasn't installed). }
function AddingRobot: Boolean;
begin
  Result := ModifyMode and ListHas(PartsAdded, 'robot');
end;

{ wheels\ is needed by a full install and by adding Robot code (the only part that installs packages). }
function NeedWheels: Boolean;
begin
  Result := (not ModifyMode) or AddingRobot;
end;

{ Robot code's Java shortcut: on a parts change only when Robot code is being added (a deleted one doesn't come back). }
function JavaShortcut: Boolean;
begin
  Result := (not ModifyMode) or AddingRobot;
end;

{ A folder <Program Files (64-bit)>\Autodesk\Inventor 20xx of Inventor 2025 or later (find_inventor's rule). }
function InventorInstalled: Boolean;
var
  FindRec: TFindRec;
  Year: Integer;
begin
  Result := False;
  if FindFirst(ExpandConstant('{commonpf64}\Autodesk\Inventor 20*'), FindRec) then
  begin
    try
      repeat
        if ((FindRec.Attributes and FILE_ATTRIBUTE_DIRECTORY) <> 0) and (Length(FindRec.Name) = 13)
           and (Copy(FindRec.Name, 1, 11) = 'Inventor 20') then
        begin
          Year := StrToIntDef(Copy(FindRec.Name, 10, 4), 0);
          if Year >= OLDEST_INVENTOR then
            Result := True;
        end;
      until Result or not FindNext(FindRec);
    finally
      FindClose(FindRec);
    end;
  end;
end;

// the install folder inside a single-quoted PowerShell string (a user name may hold an apostrophe)
function PsApp(Param: String): String;
begin
  Result := ExpandConstant('{app}');
  StringChangeEx(Result, '''', '''''', True);
end;

{ One command-line argument in quotes; a trailing backslash doubled so it doesn't escape the closing quote. }
function Arg(const S: String): String;
begin
  Result := S;
  if (Result <> '') and (Result[Length(Result)] = '\') then
    Result := Result + '\';
  Result := '"' + Result + '"';
end;

procedure RegisterExtraCloseApplicationsResources;
var
  FindRec: TFindRec;
begin
  { pip writes scrimmage.exe; Inno doesn't know it, but a running Scrimmage holds it }
  RegisterExtraCloseApplicationsResource(ExpandConstant('{app}\python\Scripts\scrimmage.exe'));
  { the shortcuts run python.exe, which holds it and its python3xx.dll; a parts change doesn't put python\ in [Files],
    so without these Inno wouldn't ask to close a running Scrimmage (and pip would fail on files it holds) }
  RegisterExtraCloseApplicationsResource(ExpandConstant('{app}\python\python.exe'));
  if FindFirst(ExpandConstant('{app}\python\python3*.dll'), FindRec) then
  begin
    try
      repeat
        RegisterExtraCloseApplicationsResource(ExpandConstant('{app}\python\') + FindRec.Name);
      until not FindNext(FindRec);
    finally
      FindClose(FindRec);
    end;
  end;
end;

{ postinstall.py: pip offline from wheels\, the marker, the examples, the Inventor add-in. Exit 0 done; 1 failed (the
  install fails and rolls back, its message shown); 2 Scrimmage installed but installing the add-in failed, 3 Scrimmage
  installed but removing the add-in (Inventor add-in unticked) failed (each a warning, the install goes on). Its
  output is UTF-8 (it reconfigures its streams), which is how Inno decodes captured output. }
procedure RunPostinstall;
var
  Params, Message, Again: String;
  ResultCode, I: Integer;
  Output: TExecOutput;
begin
  { the way out of a failure: a full install must run again; a parts change may have left pip half done (Repair) }
  if FullInstall then
    Again := CustomMessage('RunAgain')
  else
    Again := CustomMessage('ModifyFailed');
  if FullInstall then
    WizardForm.StatusLabel.Caption := CustomMessage('InstallingPackages')
  else
    WizardForm.StatusLabel.Caption := CustomMessage('ChangingParts');
  WizardForm.FilenameLabel.Caption := '';
  if FullInstall then
    Params := '-E -s ' + Arg(ExpandConstant('{app}\postinstall.py')) + ' install --root ' + Arg(ExpandConstant('{app}'))
      + ' --components ' + WizardSelectedComponents(False) + ' --documents ' + Arg(ExpandConstant('{userdocs}'))
  else
    { a parts change: what's ticked now and wasn't, and what was and isn't; an empty list is passed as "" }
    Params := '-E -s ' + Arg(ExpandConstant('{app}\postinstall.py')) + ' modify --root ' + Arg(ExpandConstant('{app}'))
      + ' --add ' + Arg(PartsAdded) + ' --remove ' + Arg(PartsRemoved)
      + ' --documents ' + Arg(ExpandConstant('{userdocs}'));
  Log('Running: ' + ExpandConstant('{app}\python\python.exe') + ' ' + Params);
  if not ExecAndCaptureOutput(ExpandConstant('{app}\python\python.exe'), Params, ExpandConstant('{app}'), SW_HIDE,
                              ewWaitUntilTerminated, ResultCode, Output) then
    RaiseException(FmtMessage(CustomMessage('StepNotStarted'), [SysErrorMessage(ResultCode)]) + #13#10#13#10
      + Again);
  for I := 0 to GetArrayLength(Output.StdOut) - 1 do
    Log('postinstall: ' + Output.StdOut[I]);
  for I := 0 to GetArrayLength(Output.StdErr) - 1 do
    Log('postinstall (stderr): ' + Output.StdErr[I]);
  Log(Format('postinstall exit code: %d', [ResultCode]));
  Message := Trim(StringJoin(#13#10, Output.StdErr));
  if ResultCode = 2 then
  begin
    InventorProblem := Message;
    SuppressibleMsgBox(CustomMessage('InventorWarning') + #13#10#13#10 + Message, mbInformation, MB_OK, IDOK);
  end
  else if ResultCode = 3 then
  begin
    InventorProblem := Message;
    SuppressibleMsgBox(CustomMessage('InventorRemoveWarning') + #13#10#13#10 + Message, mbInformation, MB_OK, IDOK);
  end
  else if ResultCode <> 0 then
  begin
    if Message = '' then
      Message := FmtMessage(CustomMessage('StepFailed'), [ExpandConstant('{app}\install.log')]);
    RaiseException(Message + #13#10#13#10 + Again);
  end;
end;

{ The numeric part of a version as the preprocessor cuts VersionInfoVersion (ScanVersionChar): up to the first
  character that isn't a digit or a dot, a trailing dot dropped (0.2.0rc1 -> 0.2.0). }
function NumericPart(const S: String): String;
var
  I: Integer;
begin
  I := 1;
  while (I <= Length(S)) and (Pos(Copy(S, I, 1), '0123456789.') > 0) do
    I := I + 1;
  Result := Copy(S, 1, I - 1);
  if (Result <> '') and (Result[Length(Result)] = '.') then
    Result := Copy(Result, 1, Length(Result) - 1);
end;

{ The installed version against this installer's: by the numbers, then (numbers equal) by the whole string; equal
  numbers, different strings (a pre-release and its release) is a different build, offered as an upgrade. }
function CompareVersions(const InstalledV, ThisV: String): Integer;
var
  A, B: Int64;
  C: Integer;
begin
  C := 0;
  if StrToVersion(NumericPart(InstalledV), A) and StrToVersion(NumericPart(ThisV), B) then
    C := ComparePackedVersion(A, B);
  if C < 0 then
    Result := VC_OLDER
  else if C > 0 then
    Result := VC_NEWER
  else if InstalledV = ThisV then
    Result := VC_SAME
  else
    Result := VC_OLDER;
end;

{ Installed, but not whole: postinstall's modify would refuse it (choose Repair). }
function InstallBroken: Boolean;
begin
  Result := (not FileExists(InstalledDir + '\python\python.exe')) or (not DirExists(InstalledDir + '\app'))
    or (not FileExists(InstalledDir + '\app\INSTALLED_BY_SETUP'));
end;

{ A bare switch on the command line (Inno's param constant reads only /NAME=value), any case. }
function HasSwitch(const Name: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), Name) = 0 then
      Result := True;
end;

{ A /NAME=value switch on the command line, any case. }
function HasSwitchValue(const Prefix: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(Copy(ParamStr(I), 1, Length(Prefix)), Prefix) = 0 then
      Result := True;
end;

{ postinstall status with the installed Python: the parts the computer has (robot, inventor), into StatusParts.
  False when it can't run or says the install is broken (exit 1). }
function RunStatus: Boolean;
var
  Python, Params, Line: String;
  ResultCode, I: Integer;
  Output: TExecOutput;
  Parts: TArrayOfString;
  Started: Boolean;
begin
  Result := False;
  Python := InstalledDir + '\python\python.exe';
  Params := '-E -s ' + Arg(InstalledDir + '\postinstall.py') + ' status --root ' + Arg(InstalledDir);
  Log('Running: ' + Python + ' ' + Params);
  { ExecAndCaptureOutput can raise (e.g. output it can't decode); here, in InitializeSetup, that would abort Setup:
    status is unavailable instead, and Inno's record is used }
  Started := False;
  try
    Started := ExecAndCaptureOutput(Python, Params, InstalledDir, SW_HIDE, ewWaitUntilTerminated, ResultCode, Output);
    if not Started then
      Log('postinstall status didn''t start: ' + SysErrorMessage(ResultCode));
  except
    Started := False;
    Log('postinstall status failed: ' + GetExceptionMessage);
  end;
  if not Started then
    Exit;
  for I := 0 to GetArrayLength(Output.StdErr) - 1 do
    Log('postinstall status (stderr): ' + Output.StdErr[I]);
  Line := '';
  if GetArrayLength(Output.StdOut) > 0 then
    Line := Trim(Output.StdOut[0]);
  Log(Format('postinstall status exit code %d: "%s"', [ResultCode, Line]));
  if ResultCode <> 0 then
    Exit;
  Parts := StringSplit(Line, [','], stExcludeEmpty);
  for I := 0 to GetArrayLength(Parts) - 1 do
    if (Parts[I] <> 'robot') and (Parts[I] <> 'inventor') then
      Exit;
  StatusParts := Line;
  Result := True;
end;

{ The parts page's ticks from status. The Inventor add-in only when Inno offers it (Inventor found). }
function StatusTicks: String;
begin
  if ListHas(PartsBefore, 'robot') then
    Result := 'robot'
  else
    Result := '!robot';
  if InventorInstalled then
  begin
    if ListHas(PartsBefore, 'inventor') then
      Result := Result + ',inventor'
    else
      Result := Result + ',!inventor';
  end;
end;

{ The maintenance page's choices, in order (the spec's table); a broken install can't have parts changed. Uninstall
  only when the registered uninstaller is there. }
function ChoicesFor(const Vc: Integer; const IsBroken: Boolean): String;
begin
  Result := '';
  if IsBroken then
  begin
    case Vc of
      VC_OLDER: Result := 'upgrade,uninstall';
      VC_SAME: Result := 'repair,uninstall';
      VC_NEWER: Result := 'replace,uninstall';
    end;
  end
  else
  begin
    case Vc of
      VC_OLDER: Result := 'upgrade,uninstall';
      VC_SAME: Result := 'parts,repair,uninstall';
      VC_NEWER: Result := 'uninstall,replace';
    end;
  end;
  if not UninstallOK then
    Result := PartsMinus(Result, 'uninstall');
end;

{ The parts in a comma list by name, comma-separated; an Inventor add-in Inno no longer offers says why. }
function PartNames(const List: String): String;
var
  Parts: TArrayOfString;
  I: Integer;
  Name: String;
begin
  Result := '';
  Parts := StringSplit(List, [','], stExcludeEmpty);
  for I := 0 to GetArrayLength(Parts) - 1 do
  begin
    if Parts[I] = 'robot' then
      Name := CustomMessage('PartRobot')
    else if InventorInstalled then
      Name := CustomMessage('PartInventor')
    else
      Name := CustomMessage('PartInventorGone');
    if Result <> '' then
      Result := Result + ', ';
    Result := Result + Name;
  end;
end;

{ What's installed (the Apps-list entry, the folder, status); a silent /MODIFY decided here. }
function InitializeSetup: Boolean;
var
  Location, Value: String;
begin
  Result := True;
  if RegQueryStringValue(HKCU, UNINSTALL_KEY, 'InstallLocation', Location) then
  begin
    InstalledDir := RemoveBackslashUnlessRoot(Location);
    Installed := (InstalledDir <> '') and DirExists(InstalledDir);
  end;
  if Installed then
  begin
    if not RegQueryStringValue(HKCU, UNINSTALL_KEY, 'DisplayVersion', InstalledVersion) then
      InstalledVersion := '';
    VersionCase := CompareVersions(InstalledVersion, '{#AppVersion}');
    if RegQueryStringValue(HKCU, UNINSTALL_KEY, 'UninstallString', Value) then
    begin
      UninstallExe := RemoveQuotes(Value);
      UninstallOK := (UninstallExe <> '') and FileExists(UninstallExe);
    end;
    if RegQueryStringValue(HKCU, UNINSTALL_KEY, 'Inno Setup: Selected Components', Value) then
      RecordParts := PartsMinus(Value, 'scrimmage');
    Broken := InstallBroken;
    if not Broken then
      StatusOK := RunStatus;
    if StatusOK then
      PartsBefore := StatusParts
    else
      PartsBefore := RecordParts;
    Log('Installed: Scrimmage ' + InstalledVersion + ' in ' + InstalledDir + '; this installer: {#AppVersion}');
    if Broken then
      Log('The installed Scrimmage is broken: python\python.exe, app\ or app\INSTALLED_BY_SETUP is missing');
    if not UninstallOK then
      Log('The uninstaller isn''t there: ' + UninstallExe);
    Log('Installed parts: "' + PartsBefore + '"; Inno''s record: "' + RecordParts + '"');
  end
  else
    Log('Scrimmage isn''t installed: a first install');

  if WizardSilent and HasSwitch('/MODIFY') then
  begin
    if not Installed then
    begin
      Log('/MODIFY refused: Scrimmage isn''t installed (run without /MODIFY to install it)');
      Result := False;
    end
    else if Broken then
    begin
      Log('/MODIFY refused: the installed Scrimmage is broken; run without /MODIFY to install it again (Repair)');
      Result := False;
    end
    else if VersionCase <> VC_SAME then
    begin
      Log('/MODIFY refused: Scrimmage ' + InstalledVersion + ' is installed, not {#AppVersion}; use that version''s '
        + 'installer, or run without /MODIFY to install this one');
      Result := False;
    end
    else
    begin
      ModifyMode := True;
      Log('/MODIFY: a parts change (Add or remove parts)');
      { without /COMPONENTS there's nothing to change: it does nothing and exits 0 }
      KeepParts := not HasSwitchValue('/COMPONENTS=');
      if KeepParts then
        Log('/MODIFY without /COMPONENTS: nothing to change');
    end;
  end;
  ShowMaintenance := Installed and not WizardSilent;
end;

{ The parts page pre-ticked from status; the maintenance page. }
procedure InitializeWizard;
var
  I: Integer;
  Choice, Caption, Note, SubCaption: String;
begin
  { silent: /COMPONENTS decides, or Inno's record for a full install as today; a silent parts change without
    /COMPONENTS keeps what the computer has (nothing to change) }
  if StatusOK and (not WizardSilent or (ModifyMode and not HasSwitchValue('/COMPONENTS='))) then
    WizardSelectComponents(StatusTicks);

  SubCaption := CustomMessage('MaintenanceChoose');
  if Broken then
    SubCaption := CustomMessage('MaintenanceBroken') + #13#10#13#10 + SubCaption
  else if VersionCase <> VC_SAME then
    SubCaption := SubCaption + #13#10#13#10 + FmtMessage(CustomMessage('MaintenanceOtherVersion'), [InstalledVersion]);
  MaintPage := CreateInputOptionPage(wpWelcome, CustomMessage('MaintenanceCaption'),
    FmtMessage(CustomMessage('MaintenanceHeading'), [InstalledVersion, '{#AppVersion}']), SubCaption, True, False);
  if ShowMaintenance then
  begin
    MaintChoices := StringSplit(ChoicesFor(VersionCase, Broken), [','], stExcludeEmpty);
    for I := 0 to GetArrayLength(MaintChoices) - 1 do
    begin
      Choice := MaintChoices[I];
      if Choice = 'upgrade' then
      begin
        Caption := FmtMessage(CustomMessage('ChoiceUpgrade'), ['{#AppVersion}']);
        Note := FmtMessage(CustomMessage('ChoiceUpgradeNote'), ['{#AppVersion}', InstalledVersion]);
      end
      else if Choice = 'parts' then
      begin
        Caption := CustomMessage('ChoiceParts');
        Note := CustomMessage('ChoicePartsNote');
      end
      else if Choice = 'repair' then
      begin
        Caption := CustomMessage('ChoiceRepair');
        Note := CustomMessage('ChoiceRepairNote');
      end
      else if Choice = 'uninstall' then
      begin
        Caption := CustomMessage('ChoiceUninstall');
        Note := CustomMessage('ChoiceUninstallNote');
      end
      else
      begin
        Caption := CustomMessage('ChoiceReplace');
        Note := FmtMessage(CustomMessage('ChoiceReplaceNote'), ['{#AppVersion}', InstalledVersion]);
      end;
      { the list box wraps a caption (DT_WORDBREAK) and grows the item to fit: the line below says what it does }
      MaintPage.Add(Caption + #13#10 + Note);
    end;
    MaintPage.SelectedValueIndex := 0;
  end;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if PageID = MaintPage.ID then
    Result := not ShowMaintenance
  else if PageID = wpSelectTasks then
    Result := ModifyMode;   { a parts change leaves the shortcuts alone }
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  Choice: String;
  ResultCode: Integer;
begin
  Result := True;
  if CurPageID = MaintPage.ID then
  begin
    Choice := MaintChoices[MaintPage.SelectedValueIndex];
    MaintChoice := Choice;
    Log('Maintenance page: ' + Choice);
    { Add or remove parts; Upgrade, Repair and Replace are full installs }
    ModifyMode := Choice = 'parts';
    if Choice = 'uninstall' then
    begin
      { the uninstaller asks its own "are you sure?", as from the Apps list; Setup has nothing left to do and closes }
      if not Exec(UninstallExe, '', '', SW_SHOW, ewNoWait, ResultCode) then
      begin
        MsgBox(FmtMessage(CustomMessage('UninstallNotStarted'), [SysErrorMessage(ResultCode)]), mbError, MB_OK);
        Result := False;
      end
      else
      begin
        Uninstalling := True;   { CancelButtonClick: no "Exit Setup?" }
        Result := False;
        WizardForm.Close;
      end;
    end;
  end
  else if (CurPageID = wpSelectComponents) and ModifyMode and not WizardSilent
     and (PartsMinus(PartsNow, PartsBefore) = '') and (PartsMinus(PartsBefore, PartsNow) = '') then
  begin
    MsgBox(CustomMessage('NothingToChange'), mbInformation, MB_OK);
    Result := False;
  end;
end;

procedure CancelButtonClick(CurPageID: Integer; var Cancel, Confirm: Boolean);
begin
  if Uninstalling then
    Confirm := False;
end;

{ Text for the Ready page: Inno's own (each part a paragraph); a parts change lists what's added and removed. }
procedure AddMemo(var Memo: String; const Part, NewLine: String);
begin
  if Part <> '' then
  begin
    if Memo <> '' then
      Memo := Memo + NewLine + NewLine;
    Memo := Memo + Part;
  end;
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo, MemoComponentsInfo,
  MemoGroupInfo, MemoTasksInfo: String): String;
var
  Added, Removed: String;
begin
  { first, when Inventor is open and the add-in changes }
  Result := InventorOpenNote;
  if ModifyMode then
  begin
    Added := PartNames(PartsAdded);
    Removed := PartNames(PartsRemoved);
    if Added = '' then
      Added := CustomMessage('PartsNothing');
    if Removed = '' then
      Removed := CustomMessage('PartsNothing');
    AddMemo(Result, FmtMessage(CustomMessage('ReadyAdd'), [Added]) + NewLine
      + FmtMessage(CustomMessage('ReadyRemove'), [Removed]), NewLine);
    Exit;
  end;
  if MaintChoice = 'upgrade' then
    AddMemo(Result, FmtMessage(CustomMessage('ReadyUpgrade'), [InstalledVersion, '{#AppVersion}']), NewLine);
  AddMemo(Result, MemoUserInfoInfo, NewLine);
  AddMemo(Result, MemoDirInfo, NewLine);
  AddMemo(Result, MemoTypeInfo, NewLine);
  AddMemo(Result, MemoComponentsInfo, NewLine);
  { Upgrade, Repair or Replace with an installed part unticked removes it }
  if Installed and (PartsRemoved <> '') then
    AddMemo(Result, FmtMessage(CustomMessage('ReadyRemove'), [PartNames(PartsRemoved)]), NewLine);
  AddMemo(Result, MemoGroupInfo, NewLine);
  AddMemo(Result, MemoTasksInfo, NewLine);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssInstall) and ModifyMode then
  begin
    if (PartsAdded = '') and (PartsRemoved = '') then
      Log('Nothing to change: the ticked parts are the installed ones')
    else
      Log('Parts change: add "' + PartsAdded + '", remove "' + PartsRemoved + '"');
  end;
end;

procedure CurPageChanged(CurPageID: Integer);
var
  Text, Added, Removed, Caption, Line: String;
  I: Integer;
begin
  if (CurPageID = wpSelectComponents) and Installed and not Broken and not PartsMarked then
  begin
    { the parts page says which parts are installed (status, or Inno's record), in their names: Inno rewrites the
      size column whenever a box is ticked }
    for I := 0 to WizardForm.ComponentsList.Items.Count - 1 do
    begin
      Caption := WizardForm.ComponentsList.ItemCaption[I];
      if (Caption = 'Scrimmage') or ((Caption = 'Robot code') and ListHas(PartsBefore, 'robot'))
         or ((Caption = 'Inventor add-in') and ListHas(PartsBefore, 'inventor')) then
        WizardForm.ComponentsList.ItemCaption[I] := FmtMessage(CustomMessage('PartInstalled'), [Caption]);
    end;
    PartsMarked := True;
  end;
  if CurPageID = wpFinished then
  begin
    Text := WizardForm.FinishedLabel.Caption;
    if ModifyMode then
    begin
      { what changed, and for the Inventor add-in today's restart-Inventor or how-to-add-it-later lines }
      Added := PartsAdded;
      Removed := PartsRemoved;
      if ListHas(Added, 'robot') then
        Text := Text + #13#10#13#10 + CustomMessage('RobotAdded');
      if ListHas(Removed, 'robot') then
        Text := Text + #13#10#13#10 + CustomMessage('RobotRemoved');
      if ListHas(Added, 'inventor') then
      begin
        if InventorProblem = '' then
          Text := Text + #13#10#13#10 + CustomMessage('InventorAdded') + ' ' + InventorRestartLine
        else
          Text := Text + #13#10#13#10 + CustomMessage('FinishedInventorLater');
      end;
      if ListHas(Removed, 'inventor') then
      begin
        if InventorProblem = '' then
          Text := Text + #13#10#13#10 + Trim(CustomMessage('InventorRemoved') + ' ' + InventorRestartLine)
        else
          Text := Text + #13#10#13#10 + CustomMessage('FinishedInventorStill');
      end;
    end
    else
    begin
      Text := Text + #13#10#13#10
        + FmtMessage(CustomMessage('FinishedDocuments'), [ExpandConstant('{userdocs}\Scrimmage')]);
      Line := '';
      if WizardIsComponentSelected('inventor') then
      begin
        if InventorProblem = '' then
          Line := InventorRestartLine
        else
          Line := CustomMessage('FinishedInventorLater');
      end
      else if InventorProblem <> '' then
        Line := CustomMessage('FinishedInventorStill')
      else
        Line := InventorRestartLine;
      if Line <> '' then
        Text := Text + #13#10#13#10 + Line;
    end;
    WizardForm.FinishedLabel.Caption := Text;
    WizardForm.AdjustLabelHeight(WizardForm.FinishedLabel);
  end;
end;
