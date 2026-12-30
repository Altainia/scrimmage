; The Scrimmage installer for Windows (d63ee2d:docs/superpowers/specs/2026-12-04-windows-installer-design.md).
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
; fresh on every update: nothing a student added to them survives, nothing stale lingers
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\wheels"
; a component or task unticked on an update takes its shortcut with it
Type: files; Name: "{group}\Build Scrimmage's Java support.lnk"; Components: not robot
Type: files; Name: "{userdesktop}\Scrimmage.lnk"; Tasks: not desktopicon

[Files]
Source: "icon\scrimmage.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Stage}\python\*"; DestDir: "{app}\python"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Stage}\app\*"; DestDir: "{app}\app"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Stage}\wheels\*"; DestDir: "{app}\wheels"; Flags: ignoreversion recursesubdirs createallsubdirs
; last, so every file is in place when its AfterInstall runs it; a failure there rolls the install back
Source: "{#Stage}\postinstall.py"; DestDir: "{app}"; Flags: ignoreversion; AfterInstall: RunPostinstall

[Icons]
; the private Python runs Scrimmage directly, not through cmd: cmd can't use a UNC working folder (Documents redirected
; to \\server\...) and would start Scrimmage in C:\Windows. -s keeps a student's user-site packages out (Scrimmage passes
; it on to what it starts as PYTHONNOUSERSITE=1), -P keeps the working folder off sys.path (a student's numpy.py there
; can't shadow a package); scrimmage edit titles the window "Scrimmage" and says to keep it open
Name: "{group}\Scrimmage"; Filename: "{app}\python\python.exe"; Parameters: "-s -P -m scrimmage edit"; WorkingDir: "{userdocs}\Scrimmage"; IconFilename: "{app}\scrimmage.ico"; Comment: "Start Scrimmage"
Name: "{userdesktop}\Scrimmage"; Filename: "{app}\python\python.exe"; Parameters: "-s -P -m scrimmage edit"; WorkingDir: "{userdocs}\Scrimmage"; IconFilename: "{app}\scrimmage.ico"; Comment: "Start Scrimmage"; Tasks: desktopicon
Name: "{group}\Scrimmage terminal"; Filename: "{sys}\WindowsPowerShell\v1.0\powershell.exe"; Parameters: "-NoExit -NoLogo -Command ""$env:PYTHONNOUSERSITE='1'; $env:PATH='{code:PsApp}\python\Scripts;{code:PsApp}\python;' + $env:PATH; $Host.UI.RawUI.WindowTitle='Scrimmage terminal'; Write-Host 'Scrimmage commands work here, e.g. scrimmage bench run examples\bench\pinch_car.toml'"""; WorkingDir: "{userdocs}\Scrimmage"; Comment: "A PowerShell window where Scrimmage's commands work"
; cmd for pause; its working folder is the install folder (always a drive path; java build doesn't use the working folder)
Name: "{group}\Build Scrimmage's Java support"; Filename: "{cmd}"; Parameters: "/c ""title Build Scrimmage's Java support&& set PYTHONNOUSERSITE=1&& echo This builds Scrimmage's Java support. Install WPILib first. It needs the internet this once: it downloads ASM and Gradle.&& echo.&& ""{app}\python\Scripts\scrimmage.exe"" java build & pause"""; WorkingDir: "{app}"; Comment: "Build Scrimmage's Java support for Java robot code (needs WPILib and the internet once)"; Components: robot
Name: "{group}\Scrimmage guides"; Filename: "https://github.com/Altainia/scrimmage/tree/main/docs/getting-started"; Comment: "Scrimmage's getting-started guides"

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
begin
  { pip writes scrimmage.exe; Inno doesn't know it, but a running Scrimmage holds it }
  RegisterExtraCloseApplicationsResource(ExpandConstant('{app}\python\Scripts\scrimmage.exe'));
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
  Params := '-E -s ' + Arg(ExpandConstant('{app}\postinstall.py')) + ' install --root ' + Arg(ExpandConstant('{app}'))
    + ' --components ' + WizardSelectedComponents(False) + ' --documents ' + Arg(ExpandConstant('{userdocs}'));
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
