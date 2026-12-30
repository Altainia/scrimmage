; The Scrimmage installer for Windows (docs/superpowers/specs/2026-12-04-windows-installer-design.md).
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
InventorWarning=Scrimmage is installed, but its Inventor add-in isn't:
InventorRemoveWarning=Scrimmage is installed, but its Inventor add-in couldn't be removed:
FinishedDocuments=The examples, scenarios and configs are in Documents\Scrimmage (%1), where Scrimmage starts.
FinishedInventor=To see Send to Scrimmage in Inventor, restart Inventor.
FinishedInventorLater=The Inventor add-in isn't installed. To add it later: close Inventor, open Scrimmage terminal from the Start menu, and run: scrimmage inventor install
FinishedInventorStill=The Inventor add-in is still there. To remove it: close Inventor and run the Scrimmage installer again, or open Scrimmage terminal from the Start menu and run: scrimmage inventor uninstall

[Types]
Name: "custom"; Description: "Custom"; Flags: iscustom

[Components]
Name: "scrimmage"; Description: "Scrimmage"; Types: custom; Flags: fixed
Name: "robot"; Description: "Robot code"; Types: custom
; offered (and ticked) only when Inventor 2025 or later is installed: scrimmage/inventor_tools.py's find_inventor
Name: "inventor"; Description: "Inventor add-in"; Types: custom; Check: InventorInstalled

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
; entry whose conditions pass: on a parts change only the Java one (Robot code's) is, so a shortcut a student deleted
; doesn't come back (Check: OtherShortcuts)
Name: "{group}\Scrimmage"; Filename: "{app}\python\python.exe"; Parameters: "-s -P -m scrimmage edit"; WorkingDir: "{userdocs}\Scrimmage"; IconFilename: "{app}\scrimmage.ico"; Comment: "Start Scrimmage"; Check: OtherShortcuts
Name: "{userdesktop}\Scrimmage"; Filename: "{app}\python\python.exe"; Parameters: "-s -P -m scrimmage edit"; WorkingDir: "{userdocs}\Scrimmage"; IconFilename: "{app}\scrimmage.ico"; Comment: "Start Scrimmage"; Tasks: desktopicon; Check: OtherShortcuts
Name: "{group}\Scrimmage terminal"; Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoExit -NoLogo -Command ""$env:PYTHONNOUSERSITE='1'; $env:PATH='{code:PsApp}\python\Scripts;{code:PsApp}\python;' + $env:PATH; $Host.UI.RawUI.WindowTitle='Scrimmage terminal'; Write-Host 'Scrimmage commands work here, e.g. scrimmage bench run examples\bench\pinch_car.toml'"""; WorkingDir: "{userdocs}\Scrimmage"; Comment: "A PowerShell window where Scrimmage's commands work"; Check: OtherShortcuts
; cmd for pause; its working folder is the install folder (always a drive path; java build doesn't use the working folder)
Name: "{group}\Build Scrimmage's Java support"; Filename: "{cmd}"; Parameters: "/c ""title Build Scrimmage's Java support&& set PYTHONNOUSERSITE=1&& echo This builds Scrimmage's Java support. Install WPILib first. It needs the internet this once: it downloads ASM and Gradle.&& echo.&& ""{app}\python\Scripts\scrimmage.exe"" java build & pause"""; WorkingDir: "{app}"; Comment: "Build Scrimmage's Java support for Java robot code (needs WPILib and the internet once)"; Components: robot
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

var
  InventorProblem: String;   { postinstall's message when the add-in step failed (exit 2 or 3) }
  ModifyMode: Boolean;       { Add or remove parts (the maintenance page's choice); False: a full install }
  PartsBefore: String;       { the installed parts, a comma list of robot, inventor (postinstall status) }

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

{ A parts change that ticks Robot code (it wasn't installed). }
function AddingRobot: Boolean;
begin
  Result := ModifyMode and WizardIsComponentSelected('robot') and not ListHas(PartsBefore, 'robot');
end;

{ wheels\ is needed by a full install and by adding Robot code (the only part that installs packages). }
function NeedWheels: Boolean;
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
  Params, Message: String;
  ResultCode, I: Integer;
  Output: TExecOutput;
begin
  WizardForm.StatusLabel.Caption := CustomMessage('InstallingPackages');
  WizardForm.FilenameLabel.Caption := '';
  if FullInstall then
    Params := '-E -s ' + Arg(ExpandConstant('{app}\postinstall.py')) + ' install --root ' + Arg(ExpandConstant('{app}'))
      + ' --components ' + WizardSelectedComponents(False) + ' --documents ' + Arg(ExpandConstant('{userdocs}'))
  else
    { a parts change: what's ticked now and wasn't, and what was and isn't; an empty list is passed as "" }
    Params := '-E -s ' + Arg(ExpandConstant('{app}\postinstall.py')) + ' modify --root ' + Arg(ExpandConstant('{app}'))
      + ' --add ' + Arg(PartsMinus(PartsNow, PartsBefore)) + ' --remove ' + Arg(PartsMinus(PartsBefore, PartsNow))
      + ' --documents ' + Arg(ExpandConstant('{userdocs}'));
  Log('Running: ' + ExpandConstant('{app}\python\python.exe') + ' ' + Params);
  if not ExecAndCaptureOutput(ExpandConstant('{app}\python\python.exe'), Params, ExpandConstant('{app}'), SW_HIDE,
                              ewWaitUntilTerminated, ResultCode, Output) then
    RaiseException(FmtMessage(CustomMessage('StepNotStarted'), [SysErrorMessage(ResultCode)]) + #13#10#13#10
      + CustomMessage('RunAgain'));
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
    RaiseException(Message + #13#10#13#10 + CustomMessage('RunAgain'));
  end;
end;

procedure CurPageChanged(CurPageID: Integer);
var
  Text: String;
begin
  if CurPageID = wpFinished then
  begin
    Text := WizardForm.FinishedLabel.Caption + #13#10#13#10
      + FmtMessage(CustomMessage('FinishedDocuments'), [ExpandConstant('{userdocs}\Scrimmage')]);
    if WizardIsComponentSelected('inventor') then
    begin
      if InventorProblem = '' then
        Text := Text + #13#10#13#10 + CustomMessage('FinishedInventor')
      else
        Text := Text + #13#10#13#10 + CustomMessage('FinishedInventorLater');
    end
    else if InventorProblem <> '' then
      Text := Text + #13#10#13#10 + CustomMessage('FinishedInventorStill');
    WizardForm.FinishedLabel.Caption := Text;
    WizardForm.AdjustLabelHeight(WizardForm.FinishedLabel);
  end;
end;
