"""The Windows installer's Inno Setup script (tools/installer/scrimmage.iss) and the workflow that builds and
smoke-tests it (.github/workflows/windows-installer.yml), read as text: the names, components, shortcuts and settings
the spec fixes, the install step's command line matching postinstall.py's, and the tag/version check. Compiling and
running the installer is the workflow's job (and ISCC's, by hand)."""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
ISS = ROOT / "tools" / "installer" / "scrimmage.iss"
WORKFLOW = ROOT / ".github" / "workflows" / "windows-installer.yml"
GUIDES = "https://github.com/Altainia/scrimmage/tree/main/docs/getting-started"


def _sections() -> dict[str, list[str]]:
    """The .iss's sections: name (lowercase) -> its non-comment lines ([Code] keeps every line)."""
    sections: dict[str, list[str]] = {}
    current = None
    for line in ISS.read_text(encoding="utf-8").splitlines():
        m = re.fullmatch(r"\s*\[(\w+)\]\s*", line)
        if m:
            current = sections.setdefault(m.group(1).lower(), [])
            continue
        if current is None or (not line.strip()) or (line.lstrip().startswith(";") and current is not
                                                       sections.get("code")):
            continue
        current.append(line)
    return sections


def _entry(line: str) -> dict[str, str]:
    """One section entry (`Name: "a ""b"" c"; Flags: x y`) as {parameter (lowercase): value, unquoted}."""
    out: dict[str, str] = {}
    for m in re.finditer(r'\s*(\w+)\s*:\s*("(?:[^"]|"")*"|[^;]*)\s*(?:;|$)', line):
        value = m.group(2).strip()
        if value.startswith('"'):
            value = value[1:-1].replace('""', '"')
        out[m.group(1).lower()] = value
    return out


def _entries(section: str) -> list[dict[str, str]]:
    return [_entry(line) for line in _sections().get(section, [])]


def _setup() -> dict[str, str]:
    setup = {}
    for line in _sections()["setup"]:
        key, _, value = line.partition("=")
        setup[key.strip().lower()] = value.strip()
    return setup


def _code() -> str:
    return "\n".join(_sections()["code"])


def _workflow() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _steps_text() -> str:
    steps = []
    for job in _workflow()["jobs"].values():
        for step in job["steps"]:
            steps.append(" ".join(str(v) for v in step.values()))
    return "\n".join(steps)


def test_iss_names_components_shortcuts_and_lowest_privileges():
    setup = _setup()
    assert re.fullmatch(r"\{\{[0-9A-F]{8}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{4}-[0-9A-F]{12}\}", setup["appid"])
    assert setup["appname"] == "Scrimmage"
    assert setup["appversion"] == "{#AppVersion}"
    assert setup["privilegesrequired"] == "lowest"
    assert setup["defaultdirname"] == r"{localappdata}\Programs\Scrimmage"
    assert setup["disabledirpage"] == "yes"
    assert setup["closeapplications"] == "yes"
    assert setup["outputbasefilename"] == "ScrimmageSetup-{#AppVersion}"

    components = {e["name"]: e for e in _entries("components")}
    assert {n: e["description"] for n, e in components.items()} == {
        "scrimmage": "Scrimmage", "robot": "Robot code", "inventor": "Inventor add-in", "freecad": "FreeCAD add-on"}
    assert list(components) == ["scrimmage", "robot", "inventor", "freecad"]
    assert "fixed" in components["scrimmage"]["flags"].split()
    check = components["inventor"]["check"]
    # find_inventor's rule: a folder <Program Files 64-bit>\Autodesk\Inventor 20xx, 2025 or later
    m = re.search(r"function " + re.escape(check) + r"\b.*?\nend;", _code(), re.S)
    assert m, f"the Check function {check} is missing from [Code]"
    body = m.group(0)
    assert r"{commonpf64}\Autodesk\Inventor 20" in body and "FILE_ATTRIBUTE_DIRECTORY" in body
    assert "Year >= OLDEST_INVENTOR" in body and re.search(r"OLDEST_INVENTOR = 2025;", _code())

    icons = {e["name"].removeprefix("{group}\\"): e for e in _entries("icons") if e["name"].startswith("{group}\\")}
    assert set(icons) == {"Scrimmage", "Scrimmage terminal", "Build Scrimmage's Java support", "Scrimmage guides"}
    scrimmage = icons["Scrimmage"]
    # the private Python itself, no cmd: cmd can't start in a UNC folder (Documents redirected to \\server\...) and
    # would run Scrimmage in C:\Windows (Ruling W14); -s keeps user-site packages out, -P the working folder
    assert scrimmage["filename"] == r"{app}\python\python.exe"
    assert scrimmage["parameters"] == "-s -P -m scrimmage edit"
    assert scrimmage["workingdir"] == r"{userdocs}\Scrimmage"
    assert scrimmage["iconfilename"] == r"{app}\scrimmage.ico"
    assert not any(e["filename"] == "{cmd}" and "userdocs" in e.get("workingdir", "") for e in _entries("icons"))
    terminal = icons["Scrimmage terminal"]
    assert terminal["filename"].lower().endswith("powershell.exe")
    assert "-NoExit" in terminal["parameters"] and "-Command" in terminal["parameters"]
    assert "$env:PATH" in terminal["parameters"] and r"\python\Scripts" in terminal["parameters"]
    assert "scrimmage bench run" in terminal["parameters"]
    assert terminal["workingdir"] == r"{userdocs}\Scrimmage"
    java = icons["Build Scrimmage's Java support"]
    # the first line says it needs WPILib and the internet once; the window stays open until a key is pressed
    params = java["parameters"]
    assert java["filename"] == "{cmd}" and params.startswith("/c ")
    assert "WPILib" in params and params.index("internet") < params.index("java build")
    assert params.rstrip('"').endswith("java build & pause")
    assert r"{app}\python\Scripts\scrimmage.exe" in params
    # cmd needs a drive-path working folder; java build doesn't use it
    assert java["workingdir"] == "{app}"
    assert java["components"] == "robot"
    assert icons["Scrimmage guides"]["filename"] == GUIDES
    # no student's user-site packages mix into the installed Python (Ruling W3)
    assert "set PYTHONNOUSERSITE=1&&" in java["parameters"]
    assert scrimmage["parameters"].split()[0] == "-s"
    assert "$env:PYTHONNOUSERSITE='1'" in terminal["parameters"]

    desktop = [e for e in _entries("icons") if e["name"].startswith("{userdesktop}")]
    assert len(desktop) == 1 and desktop[0]["tasks"] == "desktopicon"
    for k in ("filename", "parameters", "workingdir", "iconfilename"):
        assert desktop[0][k] == scrimmage[k], k
    assert any(e["name"] == "desktopicon" and e["description"] == "Create a desktop shortcut"
               for e in _entries("tasks"))
    # the finish page names Documents\Scrimmage and, with the add-in, restarting Inventor
    text = ISS.read_text(encoding="utf-8")
    assert r"Documents\Scrimmage" in text and "restart Inventor" in text


def test_iss_calls_postinstall_with_its_arguments():
    files = _entries("files")
    post = [e for e in files if e["source"].endswith(r"\postinstall.py")]
    assert len(post) == 1 and post[0]["destdir"] == "{app}"
    # last: it runs after every file is in place, and its exception rolls the install back
    assert files[-1] is post[0] and post[0]["afterinstall"]
    code = _code()
    assert re.search(r"procedure " + re.escape(post[0]["afterinstall"]) + r"\b", code)
    # install --root --components (the wizard's) --documents {userdocs}, with the private Python (Ruling W1); a
    # parts change runs modify --root --add --remove --documents instead
    assert r"'{app}\python\python.exe'" in code and r"{app}\postinstall.py" in code
    body = re.search(r"procedure RunPostinstall;.*?\nend;", code, re.S).group(0)
    for arg in (" install --root ", " --components ", " --documents ", " modify --root ", " --add ", " --remove "):
        assert arg in body, arg
    assert re.search(r"if FullInstall then", body)
    assert "WizardSelectedComponents(False)" in code and "'{userdocs}'" in code
    assert "ExecAndCaptureOutput(" in code and "RaiseException(" in code   # exit 1: shown, install fails
    assert re.search(r"ResultCode\s*=\s*2", code)                          # exit 2: a warning, the install goes on
    # exit 3 (removing the add-in failed) has its own warning and finish-page line, not exit 2's "isn't installed"
    assert re.search(r"ResultCode\s*=\s*3", code)
    messages = dict(line.split("=", 1) for line in _sections()["custommessages"])
    assert "couldn't be removed" in messages["InventorRemoveWarning"]
    assert "scrimmage inventor uninstall" in messages["FinishedInventorStill"]
    assert "installer again" in messages["FinishedInventorStill"]
    assert "ShowAddonBox('InventorWarning', 'InventorRemoveWarning'," in code
    assert "CustomMessage('FinishedInventorStill')" in code
    # exit 1, however it fails, tells the student the way out (Ruling W8)
    again = re.search(r"^RunAgain=(.*)$", "\n".join(_sections()["custommessages"]), re.M)
    assert again and again.group(1) == "Scrimmage won't work until this finishes: run the Scrimmage installer again."
    # ...a full install's: run it again; a parts change's (pip may be half done): run it again and choose Repair
    assert messages["ModifyFailed"] == "Scrimmage may not work until you run this installer again and choose Repair."
    assert re.search(r"if FullInstall then\s*Again := CustomMessage\('RunAgain'\)\s*else\s*"
                     r"Again := CustomMessage\('ModifyFailed'\);", body)
    raises = re.findall(r"RaiseException\((.*?)\);", code, re.S)
    assert len(raises) >= 2 and all(re.search(r"\+\s*Again$", r.strip()) for r in raises), raises
    assert code.count("CustomMessage('RunAgain')") == 1 and code.count("CustomMessage('ModifyFailed')") == 1

    postinstall = (ROOT / "tools" / "installer" / "postinstall.py").read_text(encoding="utf-8")
    for opt in ('"--root"', '"--components"', '"--documents"', '"--add"', '"--remove"'):
        assert opt in postinstall
    assert 'PARTS = ("robot", "inventor", "freecad")' in postinstall and '{"scrimmage", *PARTS}' in postinstall

    uninstall = _entries("uninstallrun")
    assert len(uninstall) == 1
    assert uninstall[0]["filename"] == r"{app}\python\python.exe"
    assert re.search(r'"\{app\}\\postinstall\.py" uninstall --root "\{app\}"', uninstall[0]["parameters"])
    # Claude Code's server entry leaves Documents\Scrimmage\.mcp.json (#303)
    assert re.search(r'uninstall --root "\{app\}" --documents "\{userdocs\}"', uninstall[0]["parameters"])
    assert uninstall[0].get("runonceid")
    # after a failed update there is no python.exe: no "Unable to execute file" on uninstall
    assert "skipifdoesntexist" in uninstall[0]["flags"].split()
    gone = {e["name"] for e in _entries("uninstalldelete")}
    assert {r"{app}\wheels", r"{app}\install.log", r"{app}\python", r"{app}\app"} <= gone  # Ruling W5


def test_iss_replaces_python_and_app_on_update():
    deleted = {e["name"]: e["type"] for e in _entries("installdelete")}
    # unticked on an update, a component or task takes its shortcut with it
    shortcuts = {e["name"]: e for e in _entries("installdelete") if e["name"].endswith(".lnk")}
    java = shortcuts[r"{group}\Build Scrimmage's Java support.lnk"]
    assert java["type"] == "files" and java["components"] == "not robot"
    desktop = shortcuts[r"{userdesktop}\Scrimmage.lnk"]
    assert desktop["type"] == "files" and desktop["tasks"] == "not desktopicon"
    icons = {e["name"] + ".lnk" for e in _entries("icons")}
    assert set(shortcuts) <= icons
    assert deleted.get(r"{app}\python") == "filesandordirs"
    assert deleted.get(r"{app}\app") == "filesandordirs"
    # ...on a full install (upgrade, repair, replace); a parts change keeps them, and the desktop shortcut
    for name in (r"{app}\python", r"{app}\app", r"{app}\wheels", r"{userdesktop}\Scrimmage.lnk"):
        assert next(e for e in _entries("installdelete") if e["name"] == name).get("check") == "FullInstall", name
    assert "check" not in java
    sources = {e["source"]: e for e in _entries("files")}
    for d in ("python", "app", "wheels"):
        e = sources["{#Stage}\\" + d + "\\*"]
        assert e["destdir"] == "{app}\\" + d
        assert {"recursesubdirs", "createallsubdirs", "ignoreversion"} <= set(e["flags"].split())
    # Documents\Scrimmage is never the installer's to remove
    assert not any("userdocs" in e["name"] for e in _entries("uninstalldelete"))
    assert all("uninsneveruninstall" in e.get("flags", "") for e in _entries("dirs") if "userdocs" in e["name"])


def _function(name: str) -> str:
    m = re.search(r"function " + re.escape(name) + r"\b.*?\nend;", _code(), re.S)
    assert m, f"the function {name} is missing from [Code]"
    return m.group(0)


def test_iss_payload_order_lets_a_parts_change_skip_python_and_app():
    """With SolidCompression, Inno decompresses everything before a file in its solid block: the icon, then wheels\\,
    python\\ and app\\, then postinstall.py, each group its own block, so a parts change never unpacks python\\ or app\\
    (nor wheels\\ unless Robot code is being added)."""
    assert _setup()["solidcompression"] == "yes"
    files = _entries("files")
    assert [e["source"] for e in files] == [r"icon\scrimmage.ico", r"{#Stage}\wheels\*", r"{#Stage}\python\*",
                                            r"{#Stage}\app\*", r"{#Stage}\postinstall.py"]
    icon, wheels, python, app, post = files
    assert "check" not in icon and "check" not in post
    assert wheels["check"] == "NeedWheels" and python["check"] == "FullInstall" and app["check"] == "FullInstall"
    for e in (wheels, python, post):
        assert "solidbreak" in e["flags"].split(), e["source"]
    for e in (icon, app):
        assert "solidbreak" not in e["flags"].split(), e["source"]
    assert post["afterinstall"] == "RunPostinstall"
    code = _code()
    assert re.search(r"^\s*ModifyMode\s*:\s*Boolean;", code, re.M)
    assert re.search(r"^\s*PartsBefore\s*:\s*String;", code, re.M)
    assert re.search(r"Result\s*:=\s*not ModifyMode;", _function("FullInstall"))
    need = _function("NeedWheels")
    assert "not ModifyMode" in need and "AddingRobot" in need
    adding = _function("AddingRobot")
    assert "PartsAdded" in adding and "'robot'" in adding
    assert "PartsMinus(PartsNow, PartsBefore)" in _function("PartsAdded")


def test_iss_asks_to_close_a_scrimmage_started_from_its_shortcut():
    """The shortcuts run python\\python.exe; a parts change doesn't put python\\ in [Files], so Inno is told about
    python.exe and its python3xx.dll (as about pip's scrimmage.exe) to ask to close a running Scrimmage."""
    m = re.search(r"procedure RegisterExtraCloseApplicationsResources;.*?\nend;", _code(), re.S)
    assert m
    body = m.group(0)
    assert r"{app}\python\Scripts\scrimmage.exe" in body
    assert r"{app}\python\python.exe" in body
    assert r"{app}\python\python3*.dll" in body and "FindFirst(" in body and "FindClose(" in body
    assert body.count("RegisterExtraCloseApplicationsResource(") >= 3


def test_iss_parts_change_leaves_other_shortcuts_alone():
    """Inno recreates every [Icons] entry whose conditions pass: all but the Java one are skipped on a parts change,
    so a shortcut a student deleted doesn't come back."""
    icons = _entries("icons")
    assert icons
    for e in icons:
        if e["name"] == r"{group}\Build Scrimmage's Java support":
            # Robot code's shortcut: on a parts change only when Robot code is being added
            assert e["components"] == "robot" and e.get("check") == "JavaShortcut"
        else:
            assert e.get("check") == "OtherShortcuts", e["name"]
    assert re.search(r"Result\s*:=\s*not ModifyMode;", _function("OtherShortcuts"))
    assert re.search(r"Result\s*:=\s*\(?not ModifyMode\)? or AddingRobot;", _function("JavaShortcut"))


def _procedure(name: str) -> str:
    m = re.search(r"(?:procedure|function) " + re.escape(name) + r"\b.*?\nend;", _code(), re.S)
    assert m, f"{name} is missing from [Code]"
    return m.group(0)


def _messages() -> dict[str, str]:
    return dict(line.split("=", 1) for line in _sections()["custommessages"])


def test_iss_maintenance_page_offers_what_fits():
    """Run again, the installer reads its own Apps-list entry and its first page offers the choices that fit the
    installed version against this one (the spec's table), worded as the spec quotes."""
    code = _code()
    guid = _setup()["appid"].removeprefix("{")          # {{GUID} in [Setup] is {GUID}
    assert "'Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\" + guid + "_is1'" in code
    reads = _procedure("InitializeSetup")
    for value in ("DisplayVersion", "InstallLocation", "UninstallString", "Inno Setup: Selected Components"):
        assert re.search(r"RegQueryStringValue\(HKCU, UNINSTALL_KEY, '" + re.escape(value) + "'", code), value
    # an entry whose folder is gone is a first install; broken: python.exe, app\ or its marker missing
    assert "DirExists(InstalledDir)" in reads
    broken = _function("InstallBroken")
    for part in (r"'\python\python.exe'", r"'\app'", r"'\app\INSTALLED_BY_SETUP'"):
        assert part in broken, part
    # Uninstall only when the registered uninstaller is there
    assert re.search(r"FileExists\(UninstallExe\)", code)

    # versions: the numeric part as the preprocessor cuts it, then the whole string
    numeric = _function("NumericPart")
    assert "'0123456789.'" in numeric
    compare = _function("CompareVersions")
    assert "NumericPart(" in compare and "StrToVersion(" in compare and "ComparePackedVersion(" in compare
    assert "VC_SAME" in compare and "VC_NEWER" in compare and "VC_OLDER" in compare

    # the choices, in order, per case (the spec's table); broken: the row's full install, then Uninstall
    choices = _function("ChoicesFor")
    broken, whole = re.search(r"if IsBroken then(.*?)\n  else(.*?)\n  if not UninstallOK then", choices, re.S).groups()
    row = r"(VC_\w+):\s*Result\s*:=\s*'([a-z,]+)';"
    assert dict(re.findall(row, broken)) == {"VC_OLDER": "upgrade,uninstall", "VC_SAME": "repair,uninstall",
                                             "VC_NEWER": "replace,uninstall"}
    assert dict(re.findall(row, whole)) == {"VC_OLDER": "upgrade,uninstall", "VC_SAME": "parts,repair,uninstall",
                                            "VC_NEWER": "uninstall,replace"}
    assert re.search(r"if not UninstallOK then\s*Result := PartsMinus\(Result, 'uninstall'\);", choices)

    # the page: radio buttons after (the disabled) Welcome, skipped on a first install; the first choice selected
    assert re.search(r"CreateInputOptionPage\(wpWelcome,.*True, False\)", code, re.S)
    skip = _procedure("ShouldSkipPage")
    assert re.search(r"PageID = MaintPage\.ID then\s*Result := not ShowMaintenance", skip)
    assert re.search(r"ShowMaintenance := Installed and not WizardSilent", code)
    assert "SelectedValueIndex := 0" in code

    messages = _messages()
    assert messages["MaintenanceHeading"] == "Scrimmage %1 is installed. This installer is Scrimmage %2."
    assert messages["ChoiceUpgrade"] == "Upgrade to %1"
    assert messages["ChoiceParts"] == "Add or remove parts"
    assert messages["ChoiceRepair"] == "Repair"
    assert messages["ChoiceUninstall"] == "Uninstall"
    assert messages["ChoiceReplace"] == "Replace with this older version"
    assert messages["ChoicePartsNote"] == ("Tick or untick Robot code, the Inventor add-in and the FreeCAD add-on. "
                                           "Nothing else changes.")
    assert messages["ChoiceRepairNote"] == ("Installs this version again with the same parts (a few minutes). Your "
                                            "files and settings stay.")
    assert messages["ChoiceUninstallNote"] == "Removes Scrimmage. Documents\\Scrimmage and your settings stay."
    for name in ("Upgrade", "Parts", "Repair", "Uninstall", "Replace"):
        assert f"CustomMessage('Choice{name}')" in code and f"CustomMessage('Choice{name}Note')" in code, name
    # Add or remove parts is the maintenance page's choice; Repair, Upgrade and Replace are full installs
    nxt = _procedure("NextButtonClick")
    assert re.search(r"ModifyMode := Choice = 'parts';", nxt)


def test_iss_silent_runs_stay_full_installs_unless_modify():
    """Silent runs never see the page: without /MODIFY a full install as today; with it, a parts change, refused
    (InitializeSetup fails, logged) unless the same version is installed and whole."""
    code = _code()
    find = _function("HasSwitch")
    assert "ParamStr(I)" in find and "ParamCount" in find and "CompareText(" in find
    setup = _procedure("InitializeSetup")
    assert "HasSwitch('/MODIFY')" in setup
    m = re.search(r"if WizardSilent and HasSwitch\('/MODIFY'\) then\s*begin(.*?)\n  end;", setup, re.S)
    assert m, "the silent /MODIFY branch"
    branch = m.group(1)
    for reason in ("not Installed", "Broken", "VersionCase <> VC_SAME"):
        assert reason in branch, reason
    assert branch.count("Result := False") >= 3 and branch.count("Log(") >= 3
    assert "ModifyMode := True" in branch
    # ModifyMode is set only there and by the page's choice
    assert len(re.findall(r"ModifyMode := ", code)) == 2
    # the interactive "Nothing to change" check is off in silent mode
    assert _messages()["NothingToChange"] == "Nothing to change: tick or untick a part, or Cancel."
    nxt = _procedure("NextButtonClick")
    m = re.search(r"if \(CurPageID = wpSelectComponents\) and ModifyMode and not WizardSilent\s+and "
                  r"\(PartsMinus\(PartsNow, PartsBefore\) = ''\) and \(PartsMinus\(PartsBefore, PartsNow\) = ''\) "
                  r"then\s*begin\s*MsgBox\(CustomMessage\('NothingToChange'\)", nxt)
    assert m
    assert code.count("CustomMessage('NothingToChange')") == 1
    # a silent parts change with nothing to change says so in the log
    assert "Nothing to change" in _procedure("CurStepChanged")
    # without /COMPONENTS it changes nothing: no additions or removals (not even an add-in Inno no longer offers, its
    # Inventor gone), so postinstall's modify gets empty lists
    assert re.search(r"KeepParts := not HasSwitchValue\('/COMPONENTS='\);", branch)
    assert len(re.findall(r"KeepParts := ", code)) == 1
    for name, minus in (("PartsAdded", "PartsMinus(PartsNow, PartsBefore)"),
                        ("PartsRemoved", "PartsMinus(PartsBefore, PartsNow)")):
        assert re.search(r"if KeepParts then\s*Result := ''\s*else\s*Result := " + re.escape(minus) + ";",
                         _function(name)), name
    run = _procedure("RunPostinstall")
    assert "' --add ' + Arg(PartsAdded) + ' --remove ' + Arg(PartsRemoved)" in run
    for name in ("RunPostinstall", "UpdateReadyMemo", "CurStepChanged", "CurPageChanged", "AddingRobot"):
        assert "PartsMinus(" not in _procedure(name), name
    # no Tasks page for a parts change
    skip = _procedure("ShouldSkipPage")
    assert re.search(r"PageID = wpSelectTasks then\s*Result := ModifyMode", skip)


def test_iss_parts_page_says_which_parts_are_installed_and_that_unticking_removes_them():
    """Unticking an installed part removes it (a full install leaves it out, a parts change removes it): Inno's own
    "deselecting these components will not uninstall them" warning would be wrong. The parts page marks what's
    installed (from status, or Inno's record), not when the install is broken."""
    components = {e["name"]: e for e in _entries("components")}
    for name in ("robot", "inventor", "freecad"):
        assert "disablenouninstallwarning" in components[name].get("flags", "").split(), name
    # in the part's name, once: Inno rewrites the size column (ItemSubItem) whenever a box is ticked
    assert _messages()["PartInstalled"] == "%1 (installed)"
    page = _procedure("CurPageChanged")
    m = re.search(r"if \(CurPageID = wpSelectComponents\) and Installed and not Broken and not PartsMarked then(.*?)"
                  r"\n  end", page, re.S)
    assert m, page
    marks = m.group(1)
    assert "WizardForm.ComponentsList" in marks and "ItemCaption[I] := FmtMessage(CustomMessage('PartInstalled')" in marks
    assert "ItemSubItem[" not in page and "PartsMarked := True" in marks
    for part in ("'robot'", "'inventor'", "'freecad'"):
        assert f"ListHas(PartsBefore, {part})" in marks, part


def test_iss_ready_page_says_what_a_full_install_removes():
    """Upgrade, Repair or Replace with a part unticked removes it: the Ready page says so, as a parts change's does."""
    memo = _procedure("UpdateReadyMemo")
    m = re.search(r"if Installed and \(PartsRemoved <> ''\) then\s*AddMemo\(Result, FmtMessage\(CustomMessage\("
                  r"'ReadyRemove'\), \[PartNames\(PartsRemoved\)\]\), NewLine\);", memo)
    assert m, memo
    assert memo.index("MemoComponentsInfo, NewLine") < m.start()


def test_iss_checks_for_a_running_inventor():
    """Inventor.exe is looked for through WMI; a failed check is logged and counts as not running."""
    check = _function("InventorRunning")
    assert "CreateOleObject('WbemScripting.SWbemLocator')" in check
    assert "Win32_Process WHERE Name = ''Inventor.exe''" in check
    assert re.search(r"try.*?Result := .*?\.Count > 0;.*?except.*?GetExceptionMessage.*?end;", check, re.S)


def test_iss_inventor_action_names_what_happens_to_the_add_in():
    """add (not installed, now ticked), update (installed and a full install keeps it), remove (unticked), or none."""
    action = _function("InventorAction")
    assert re.search(r"if ListHas\(PartsRemoved, 'inventor'\) then\s*Result := 'remove'", action)
    assert re.search(r"if ModifyMode then\s*begin\s*if ListHas\(PartsAdded, 'inventor'\) then\s*Result := 'add';",
                     action)
    assert re.search(r"else if WizardIsComponentSelected\('inventor'\) then\s*begin\s*"
                     r"if Installed and ListHas\(PartsBefore, 'inventor'\) then\s*Result := 'update'\s*"
                     r"else\s*Result := 'add';", action)


def test_iss_ready_page_says_inventor_is_open():
    """With Inventor open, the Ready page's first line says what to do: restart it after adding the add-in, close it
    before updating or removing it (its files may be in use)."""
    messages = _messages()
    assert messages["InventorOpenAdd"] == "Inventor is open. After installing, restart Inventor to see Send to Scrimmage."
    assert messages["InventorOpenUpdate"] == ("Inventor is open. Close it before you continue: while it runs, the "
                                              "Inventor add-in's files may be in use and can't be replaced.")
    assert messages["InventorOpenRemove"] == ("Inventor is open. Close it before you continue: while it runs, the "
                                              "Inventor add-in's files may be in use and can't be removed.")
    note = _function("InventorOpenNote")
    assert "if (InventorAction = '') or not InventorRunning then" in note
    for action, name in (("add", "InventorOpenAdd"), ("update", "InventorOpenUpdate"),
                         ("remove", "InventorOpenRemove")):
        assert re.search(rf"'{action}':\s*Result := CustomMessage\('{name}'\);", note), action
    memo = _procedure("UpdateReadyMemo")
    m = re.search(r"begin\s*\{[^}]*\}\s*Result := InventorOpenNote;", memo)
    assert m, memo
    # first, on a parts change and on a full install: what follows is added after it
    assert m.start() < memo.index("if ModifyMode then")
    assert "Result := FmtMessage(" not in memo and "Result := '';" not in memo
    assert re.search(r"AddMemo\(Result, FmtMessage\(CustomMessage\('ReadyAdd'\)", memo)
    assert re.search(r"AddMemo\(Result, FmtMessage\(CustomMessage\('ReadyUpgrade'\)", memo)


def test_iss_finish_page_says_when_to_restart_inventor():
    """Added: restart Inventor if it's open, else Send to Scrimmage appears next time; updated: restart if it's open,
    nothing if not; removed with Inventor open: it goes away at the restart."""
    messages = _messages()
    assert messages["FinishedInventor"] == "To see Send to Scrimmage in Inventor, restart Inventor."
    assert messages["FinishedInventorNext"] == "Send to Scrimmage appears in Inventor the next time you start it."
    assert messages["FinishedInventorUpdated"] == "To use the new copy of the Inventor add-in, restart Inventor."
    assert messages["FinishedInventorRemoved"] == "Send to Scrimmage goes away when you restart Inventor."
    restart = _function("InventorRestartLine")
    assert "Running := InventorRunning;" in restart
    assert re.search(r"'add':\s*if Running then\s*Result := CustomMessage\('FinishedInventor'\)\s*"
                     r"else\s*Result := CustomMessage\('FinishedInventorNext'\);", restart)
    assert re.search(r"'update':\s*if Running then\s*Result := CustomMessage\('FinishedInventorUpdated'\);", restart)
    assert re.search(r"'remove':\s*if Running then\s*Result := CustomMessage\('FinishedInventorRemoved'\);", restart)
    finished = _procedure("CurPageChanged")
    assert "CustomMessage('FinishedInventor')" not in finished
    assert finished.count("InventorRestartLine") >= 2


def test_iss_parts_page_ticks_what_is_installed():
    """The parts page is pre-ticked from postinstall's status (what the computer has), Inno's record when it can't
    run; the Ready page and finish page say what a parts change adds and removes."""
    code = _code()
    status = _function("RunStatus")
    assert r"'\python\python.exe'" in status and r"'\postinstall.py'" in status
    assert "' status --root '" in status and "ExecAndCaptureOutput(" in status
    assert "'-E -s '" in status
    # an exception from ExecAndCaptureOutput (InitializeSetup's) would abort Setup: logged, status unavailable
    assert re.search(r"try\s*Started := ExecAndCaptureOutput\(.*?except.*?GetExceptionMessage.*?end;\s*"
                     r"if not Started then\s*Exit;", status, re.S)
    setup = _procedure("InitializeSetup")
    # status when the install is whole; Inno's record when it's broken or status can't run
    assert re.search(r"if not Broken then\s*StatusOK := RunStatus;\s*if StatusOK then\s*PartsBefore := StatusParts"
                     r"\s*else\s*PartsBefore := RecordParts;", setup)
    assert "StatusParts := Line" in status
    wizard = _procedure("InitializeWizard")
    assert "WizardSelectComponents(" in wizard
    ticks = _function("StatusTicks")
    assert "'!robot'" in ticks and ",!inventor'" in ticks and "if InventorInstalled then" in ticks
    # silent: /COMPONENTS (or, for a full install, Inno's record) decides; interactive: always the computer's
    assert re.search(r"StatusOK and \(not WizardSilent or \(ModifyMode and not HasSwitchValue\('/COMPONENTS='\)\)\)",
                     wizard)
    # Ready page: Add / Remove, an Inventor add-in Inno no longer offers named as removed
    memo = _procedure("UpdateReadyMemo")
    messages = _messages()
    assert messages["ReadyAdd"] == "Add: %1" and messages["ReadyRemove"] == "Remove: %1"
    assert messages["PartsNothing"] == "nothing"
    for name in ("ReadyAdd", "ReadyRemove", "PartsNothing"):
        assert f"CustomMessage('{name}')" in memo, name
    assert "'Add: '" not in memo and "'nothing'" not in memo
    assert messages["PartInventorGone"] == "Inventor add-in (Inventor wasn't found)"
    assert "CustomMessage('PartInventorGone')" in code
    # finish page
    for name, text in (("RobotAdded", "Robot code was added."), ("RobotRemoved", "Robot code was removed."),
                       ("InventorAdded", "The Inventor add-in was added."),
                       ("InventorRemoved", "The Inventor add-in was removed.")):
        assert messages[name] == text
        assert f"CustomMessage('{name}')" in _procedure("CurPageChanged"), name


def test_iss_offers_the_freecad_add_on_when_freecad_is_installed():
    """The FreeCAD add-on is offered only with FreeCAD 1.1 or later installed: a folder FreeCAD <major>.<minor>... with
    bin\\freecadcmd.exe, in Program Files (64-bit) or the per-user Programs folder (freecad_tools._windows_install's
    places)."""
    components = _entries("components")
    names = [e["name"] for e in components]
    assert names.index("freecad") == names.index("inventor") + 1
    freecad = next(e for e in components if e["name"] == "freecad")
    assert freecad == {"name": "freecad", "description": "FreeCAD add-on", "types": "custom",
                       "flags": "disablenouninstallwarning", "check": "FreeCADInstalled"}
    code = _code()
    assert re.search(r"OLDEST_FREECAD_MAJOR = 1;", code) and re.search(r"OLDEST_FREECAD_MINOR = 1;", code)
    found = _function("FreeCADInstalled")
    assert "'{commonpf64}'" in found and r"'{localappdata}\Programs'" in found
    folder = _function("FreeCADIn")
    assert r"'\FreeCAD *'" in folder and "FILE_ATTRIBUTE_DIRECTORY" in folder
    assert r"'\bin\freecadcmd.exe'" in folder and "FileExists(" in folder and "FindClose(" in folder
    version = _function("FreeCADVersionOK")
    assert "OLDEST_FREECAD_MAJOR" in version and "OLDEST_FREECAD_MINOR" in version
    # the numbers after "FreeCAD ", major.minor, anything after the minor's digits
    assert "'FreeCAD '" in version and "'0123456789'" in version and "'.'" in version


def test_iss_freecad_is_a_part_wherever_inventor_is():
    code = _code()
    ticks = _function("StatusTicks")
    assert "if FreeCADInstalled then" in ticks and ",!freecad'" in ticks and "',freecad'" in ticks
    assert ticks.index("InventorInstalled") < ticks.index("FreeCADInstalled")
    messages = _messages()
    assert messages["PartFreeCAD"] == "FreeCAD add-on"
    assert messages["PartFreeCADGone"] == "FreeCAD add-on (FreeCAD wasn't found)"
    names = _function("PartNames")
    assert "Parts[I] = 'inventor'" in names and "Parts[I] = 'freecad'" in names
    assert "if FreeCADInstalled then" in names
    assert "CustomMessage('PartFreeCAD')" in names and "CustomMessage('PartFreeCADGone')" in names
    page = _procedure("CurPageChanged")
    assert "(Caption = 'FreeCAD add-on') and ListHas(PartsBefore, 'freecad')" in page
    # status may say freecad (this installer's postinstall does; 0.1.0's never does)
    status = _function("RunStatus")
    assert "(Parts[I] <> 'freecad')" in status
    # postinstall gets the parts as Inno has them: install's --components is the wizard's list, modify's the
    # additions and removals; the silent /MODIFY handling, the "nothing to change" check and Inno's record name no part
    run = _procedure("RunPostinstall")
    assert "' --components ' + WizardSelectedComponents(False)" in run
    assert "' --add ' + Arg(PartsAdded) + ' --remove ' + Arg(PartsRemoved)" in run
    assert "RecordParts := PartsMinus(Value, 'scrimmage');" in _procedure("InitializeSetup")
    assert "'inventor'" not in _procedure("NextButtonClick") and "'freecad'" not in _procedure("NextButtonClick")
    assert "--freecad-to" not in code   # postinstall's default, %APPDATA%\FreeCAD


def test_iss_run_status_command_line_is_unchanged():
    """status runs the INSTALLED postinstall.py, which may be 0.1.0's: it gets no argument 0.1.0 didn't know."""
    status = _function("RunStatus")
    params = re.findall(r"Params := (.*?);", status, re.S)
    assert params == ["'-E -s ' + Arg(InstalledDir + '\\postinstall.py') + ' status --root ' + Arg(InstalledDir)"]


def test_iss_addon_failed_lines_set_each_add_ons_problem():
    """postinstall prints `ADDON-FAILED <inventor|freecad> <install|remove> <reason>` on stdout per failed add-on step:
    each sets that add-on's problem (both can, in one run), and each shows its own box with its own reason. Exit 2 or 3
    with no such line (an older postinstall) is today's Inventor behaviour."""
    code = _code()
    assert re.search(r"^\s*InventorProblem\s*:\s*String;", code, re.M)
    assert re.search(r"^\s*FreeCADProblem\s*:\s*String;", code, re.M)
    messages = _messages()
    assert messages["FreeCADWarning"] == "Scrimmage is installed, but its FreeCAD add-on isn't:"
    assert messages["FreeCADRemoveWarning"] == "Scrimmage is installed, but its FreeCAD add-on couldn't be removed:"
    assert messages["InventorWarning"] == "Scrimmage is installed, but its Inventor add-in isn't:"
    assert messages["InventorRemoveWarning"] == "Scrimmage is installed, but its Inventor add-in couldn't be removed:"
    parse = _procedure("ReadAddonFailures")
    assert "Copy(Line, 1, 13) = 'ADDON-FAILED '" in parse
    # the part, the action, and the reason: the rest of the line
    assert re.search(r"if Part = 'inventor' then\s*begin\s*InventorProblem := Reason;\s*InventorFailed := Action;",
                     parse)
    assert re.search(r"else if Part = 'freecad' then\s*begin\s*FreeCADProblem := Reason;\s*FreeCADFailed := Action;",
                     parse)
    assert "Result := Result + 1" in parse     # counted, so no line at all is told apart
    run = _procedure("RunPostinstall")
    m = re.search(r"if \(ResultCode = 2\) or \(ResultCode = 3\) then\s*begin(.*?)\n  end\n  else if ResultCode <> 0",
                  run, re.S)
    assert m, run
    addon = m.group(1)
    assert "ReadAddonFailures(Output.StdOut) = 0" in addon
    # no ADDON-FAILED line: today's behaviour, the box picked by the exit code, the message stderr's
    legacy = re.search(r"ReadAddonFailures\(Output.StdOut\) = 0 then\s*begin(.*?)\n    end\s*else", addon, re.S)
    assert legacy, addon
    legacy = legacy.group(1)
    assert "InventorProblem := Message;" in legacy
    assert re.search(r"if ResultCode = 2 then\s*InventorFailed := 'install'\s*else\s*InventorFailed := 'remove';",
                     legacy)
    # each problem's own box: Inventor's then FreeCAD's
    boxes = _procedure("ShowAddonBox")
    assert "SuppressibleMsgBox(" in boxes and "mbInformation" in boxes
    assert "ShowAddonBox('InventorWarning', 'InventorRemoveWarning', InventorFailed, InventorProblem);" in addon
    assert "ShowAddonBox('FreeCADWarning', 'FreeCADRemoveWarning', FreeCADFailed, FreeCADProblem);" in addon
    assert addon.index("'InventorWarning'") < addon.index("'FreeCADWarning'")
    assert re.search(r"if Action = '' then\s*Exit;", boxes)   # an older postinstall's empty message still shows
    assert re.search(r"if Action = 'remove' then\s*Title := CustomMessage\(RemoveName\)\s*else\s*"
                     r"Title := CustomMessage\(InstallName\);", boxes)
    assert "Title + #13#10#13#10 + Problem" in boxes
    # finish-page lines when a step failed
    assert messages["FinishedFreeCADLater"] == ("The FreeCAD add-on isn't installed. To add it later, open Scrimmage "
                                                "terminal from the Start menu and run: scrimmage freecad install")
    assert messages["FinishedFreeCADStill"] == ("The FreeCAD add-on is still there. To remove it, run the Scrimmage "
                                                "installer again, or open Scrimmage terminal from the Start menu and "
                                                "run: scrimmage freecad uninstall")
    # success is told by the failed step, not the reason: an older postinstall's or an empty reason is still a failure
    page = _procedure("CurPageChanged")
    assert page.count("FreeCADFailed = ''") >= 3 and "FreeCADFailed <> ''" in page
    assert page.count("InventorFailed = ''") >= 3 and "InventorFailed <> ''" in page
    assert "Problem = ''" not in page and "Problem <> ''" not in page
    assert "CustomMessage('FinishedFreeCADLater')" in page and "CustomMessage('FinishedFreeCADStill')" in page


def test_iss_ready_and_finish_pages_say_when_to_restart_freecad():
    messages = _messages()
    running = _function("FreeCADRunning")
    assert "CreateOleObject('WbemScripting.SWbemLocator')" in running
    assert "Win32_Process WHERE Name = ''FreeCAD.exe''" in running
    assert re.search(r"try.*?Result := .*?\.Count > 0;.*?except.*?GetExceptionMessage.*?end;", running, re.S)
    action = _function("FreeCADAction")
    assert re.search(r"if ListHas\(PartsRemoved, 'freecad'\) then\s*Result := 'remove'", action)
    assert re.search(r"if ModifyMode then\s*begin\s*if ListHas\(PartsAdded, 'freecad'\) then\s*Result := 'add';",
                     action)
    assert re.search(r"else if WizardIsComponentSelected\('freecad'\) then\s*begin\s*"
                     r"if Installed and ListHas\(PartsBefore, 'freecad'\) then\s*Result := 'update'\s*"
                     r"else\s*Result := 'add';", action)
    # Ready page
    assert messages["FreeCADOpenAdd"] == ("FreeCAD is open. After installing, restart FreeCAD to see the Scrimmage "
                                          "workbench.")
    assert messages["FreeCADOpenUpdate"] == ("FreeCAD is open. After installing, restart FreeCAD to use the new copy "
                                             "of the FreeCAD add-on.")
    assert messages["FreeCADOpenRemove"] == ("FreeCAD is open. After this, restart FreeCAD to remove the Scrimmage "
                                             "workbench.")
    note = _function("FreeCADOpenNote")
    assert "if (FreeCADAction = '') or not FreeCADRunning then" in note
    for act, name in (("add", "FreeCADOpenAdd"), ("update", "FreeCADOpenUpdate"), ("remove", "FreeCADOpenRemove")):
        assert re.search(rf"'{act}':\s*Result := CustomMessage\('{name}'\);", note), act
    memo = _procedure("UpdateReadyMemo")
    m = re.search(r"Result := InventorOpenNote;\s*AddMemo\(Result, FreeCADOpenNote, NewLine\);", memo)
    assert m, memo
    assert m.start() < memo.index("if ModifyMode then")
    # finish page
    assert messages["FinishedFreeCAD"] == "To see the Scrimmage workbench in FreeCAD, restart FreeCAD."
    assert messages["FinishedFreeCADNext"] == "The Scrimmage workbench appears in FreeCAD the next time you start it."
    assert messages["FinishedFreeCADUpdated"] == "To use the new copy of the FreeCAD add-on, restart FreeCAD."
    assert messages["FinishedFreeCADRemoved"] == "The Scrimmage workbench goes away when you restart FreeCAD."
    assert messages["FreeCADAdded"] == "The FreeCAD add-on was added."
    assert messages["FreeCADRemoved"] == "The FreeCAD add-on was removed."
    restart = _function("FreeCADRestartLine")
    assert "Running := FreeCADRunning;" in restart
    assert re.search(r"'add':\s*if Running then\s*Result := CustomMessage\('FinishedFreeCAD'\)\s*"
                     r"else\s*Result := CustomMessage\('FinishedFreeCADNext'\);", restart)
    assert re.search(r"'update':\s*if Running then\s*Result := CustomMessage\('FinishedFreeCADUpdated'\);", restart)
    assert re.search(r"'remove':\s*if Running then\s*Result := CustomMessage\('FinishedFreeCADRemoved'\);", restart)
    page = _procedure("CurPageChanged")
    assert "CustomMessage('FinishedFreeCAD')" not in page
    assert page.count("FreeCADRestartLine") >= 3
    assert "CustomMessage('FreeCADAdded') + ' ' + FreeCADRestartLine" in page
    assert "Trim(CustomMessage('FreeCADRemoved') + ' ' + FreeCADRestartLine)" in page
    # after Inventor's lines
    assert page.index("ListHas(Added, 'inventor')") < page.index("ListHas(Added, 'freecad')")
    assert page.index("WizardIsComponentSelected('inventor')") < page.index("WizardIsComponentSelected('freecad')")


def test_iss_records_offered_parts_and_ticks_new_ones():
    """Every run that installs (a full install or a parts change) records the parts it offered; the parts page ticks
    a part offered now that the last run didn't offer (no record: 0.1.0's robot,inventor). Silent runs unchanged."""
    registry = _entries("registry")
    assert {"root": "HKCU", "subkey": r"Software\Scrimmage\Installer", "valuetype": "string",
            "valuename": "OfferedParts", "valuedata": "{code:OfferedPartsNow}", "flags": "uninsdeletekey"} in registry
    assert {"root": "HKCU", "subkey": r"Software\Scrimmage", "flags": "uninsdeletekeyifempty"} in registry
    # written by a parts change too: nothing gates them
    for e in registry:
        assert not {"check", "components", "tasks"} & set(e), e
    code = _code()
    assert re.search(r"OFFERED_KEY = 'Software\\Scrimmage\\Installer';", code)
    offered = _function("OfferedPartsNow")
    assert re.search(r"Result := 'robot';\s*if InventorInstalled then\s*Result := Result \+ ',inventor';\s*"
                     r"if FreeCADInstalled then\s*Result := Result \+ ',freecad';", offered)
    # and the version that wrote it: a record another version left (0.1.0 put back over a newer one doesn't rewrite
    # it) counts as none
    assert {"root": "HKCU", "subkey": r"Software\Scrimmage\Installer", "valuetype": "string",
            "valuename": "OfferedBy", "valuedata": "{#AppVersion}", "flags": "uninsdeletekey"} in registry
    setup = _procedure("InitializeSetup")
    assert re.search(r"if not RegQueryStringValue\(HKCU, OFFERED_KEY, 'OfferedBy', OfferedBy\) "
                     r"or \(OfferedBy <> InstalledVersion\)\s*"
                     r"or not RegQueryStringValue\(HKCU, OFFERED_KEY, 'OfferedParts', OfferedBefore\) then\s*"
                     r"OfferedBefore := 'robot,inventor';", setup)
    assert setup.index("InstalledVersion := ''") < setup.index("'OfferedBy', OfferedBy")    # read before it's used
    assert "PartsMinus(OfferedPartsNow(''), OfferedBefore)" in _function("NewParts")
    wizard = _procedure("InitializeWizard")
    m = re.search(r"if Installed and not WizardSilent and \(NewParts <> ''\) then\s*begin(.*?)"
                  r"WizardSelectComponents\(NewParts\);", wizard, re.S)
    assert m, wizard
    # after the status ticks, and not into PartsBefore (the "(installed)" marks follow status)
    assert wizard.index("WizardSelectComponents(StatusTicks)") < m.start()
    assert "PartsBefore" not in _function("NewParts") and "PartsBefore :=" not in wizard


def test_iss_uninstall_hands_over_to_the_uninstaller():
    """Uninstall starts the registered uninstaller (its own "are you sure?") and closes Setup without asking "Exit
    Setup?" and without an error."""
    code = _code()
    assert re.search(r"UninstallExe := RemoveQuotes\(", code)
    nxt = _procedure("NextButtonClick")
    m = re.search(r"if Choice = 'uninstall' then\s*begin(.*?)\n    end", nxt, re.S)
    assert m
    body = m.group(1)
    assert re.search(r"Exec\(UninstallExe, '', '', SW_SHOW, ewNoWait, ResultCode\)", body)
    assert body.index("Uninstalling := True") < body.index("WizardForm.Close")
    assert "Result := False" in body
    cancel = _procedure("CancelButtonClick")
    assert re.search(r"if Uninstalling then\s*Confirm := False", cancel)


def test_workflow_checks_tag_against_pyproject():
    wf = _workflow()
    on = wf.get("on", wf.get(True))   # YAML 1.1 reads `on` as true
    assert on["push"]["tags"] == ["v*"] and "workflow_dispatch" in on
    job = next(iter(wf["jobs"].values()))
    assert job["runs-on"] == "windows-latest"
    text = _steps_text()
    assert "pyproject.toml" in text and "GITHUB_REF_NAME" in text
    # Inno Setup 7, pinned by version and SHA-256 (Chocolatey's package stops at 6.x)
    env = job.get("env", {})
    assert re.fullmatch(r"7\.\d+\.\d+", env.get("INNO_VERSION", "")) and re.fullmatch(r"[0-9a-f]{64}",
                                                                                       env.get("INNO_SHA256", ""))
    assert "jrsoftware/issrc/releases/download" in text and "Get-FileHash" in text
    assert "python tools/installer/build.py tools/installer/out" in text
    assert re.search(r"/DAppVersion=", text) and r"tools\installer\scrimmage.iss" in text
    assert any(s.get("with", {}).get("python-version") == "3.13" for s in job["steps"])
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", version)


def test_workflow_smoke_tests_install_and_uninstall():
    wf = _workflow()
    job = next(iter(wf["jobs"].values()))
    text = _steps_text()
    assert '/VERYSILENT' in text and '/COMPONENTS="scrimmage,robot,freecad"' in text and "/SUPPRESSMSGBOXES" in text
    assert re.search(r"scrimmage\.exe\W+bench run", text) and r"examples\bench\pinch_car.toml" in text
    assert 'import scrimmage_lockstep' in text
    assert 'GetFolderPath("MyDocuments")) "Scrimmage"' in text and r'"$docs\examples"' in text
    assert "unins000.exe" in text
    # Claude Code's files in Documents\Scrimmage (#303): there after the install, the server entry gone after uninstall
    smoke_run = text[text.index('/COMPONENTS="scrimmage,robot,freecad"'):]
    assert r'"$docs\.mcp.json"' in smoke_run[:smoke_run.index("import scrimmage_lockstep")]
    assert r'"$docs\.claude\settings.json"' in smoke_run[:smoke_run.index("import scrimmage_lockstep")]
    assert r'"$docs\.mcp.json"' in text[text.index("unins000.exe"):]
    # the Scrimmage shortcut runs the private Python (Ruling W14)
    assert '"-s -P -m scrimmage edit"' in text and "CreateShortcut(" in text
    # an update with Robot code unticked, between the install's checks and the uninstall
    smoke = next(s["run"] for s in job["steps"] if "unins000.exe" in s.get("run", ""))
    update = smoke.index("""'/COMPONENTS="scrimmage,freecad"'""")
    assert smoke.index('/COMPONENTS="scrimmage,robot,freecad"') < smoke.index("import scrimmage_lockstep;") < update
    assert update < smoke.index("unins000.exe")
    before, after = smoke[:update], smoke[update:smoke.index("unins000.exe")]
    assert "$sentinel" in before and r"$docs\examples" in before                        # dropped before the update
    assert "Build Scrimmage's Java support.lnk" in after and "Test-Path -LiteralPath $sentinel" in after
    assert re.search(r'import scrimmage_lockstep"[^\n]*\n\s*if \(\$LASTEXITCODE -eq 0\)', after)   # must fail now
    assert re.search(r"scrimmage\.exe\W+bench run", after)
    assert "INSTALLED_BY_SETUP" in text
    # parts changes with /MODIFY, between the update's checks and the uninstall
    bench_after_update = re.search(r"bench run[^\n]*\n[^\n]*after the update", smoke).start()
    modify = [m.start() for m in re.finditer(r'"/MODIFY"', smoke)]
    assert len(modify) == 5 and bench_after_update < modify[0] < smoke.index("unins000.exe")
    runs = [smoke[a:b] for a, b in zip(modify, modify[1:] + [smoke.index("unins000.exe")])]
    add, remove, nothing, fc_remove, fc_add = runs
    assert '/COMPONENTS="scrimmage,robot,freecad"' in add and '/COMPONENTS="scrimmage,freecad"' in remove
    assert "/COMPONENTS" not in nothing
    for run in runs:
        assert "/VERYSILENT" in run and "/CURRENTUSER" in run and "$marker" in run and "ExitCode" in run
    assert smoke.count("Stopwatch]::StartNew()") == 5 and smoke.count("seconds") >= 5          # each run is timed
    assert "$marker" in smoke[:modify[0]] and r"$dir\python" in smoke[:modify[0]]       # dropped before the first
    assert "Scrimmage guides.url" in smoke[:modify[0]] and "Remove-Item" in smoke[:modify[0]]
    assert re.search(r'import scrimmage_lockstep"[^\n]*\n\s*if \(\$LASTEXITCODE -ne 0\)', add)
    assert "Build Scrimmage's Java support.lnk" in smoke[:modify[0]] and "$javaLnk" in add and r'"$dir\wheels"' in add
    assert re.search(r'import scrimmage_lockstep"[^\n]*\n\s*if \(\$LASTEXITCODE -eq 0\)', remove)
    assert "pip check" in remove and re.search(r"scrimmage\.exe\W+bench run", remove)
    assert "$javaLnk" in remove
    assert "$guides" in nothing and "Scrimmage.lnk" in nothing             # not recreated; folder intact
    uses = [s.get("uses", "") for s in job["steps"]]
    assert any(u.startswith("actions/upload-artifact@") for u in uses)
    release = [s for s in job["steps"] if s.get("uses", "").startswith("softprops/action-gh-release@")]
    assert len(release) == 1 and "refs/tags/" in release[0]["if"]
    assert "ScrimmageSetup-" in str(release[0]["with"]["files"])
    perms = wf.get("permissions", {}) | job.get("permissions", {})
    assert perms.get("contents") == "write"


def test_workflow_smoke_tests_the_freecad_add_on():
    job = next(iter(_workflow()["jobs"].values()))
    smoke = next(s["run"] for s in job["steps"] if "unins000.exe" in s.get("run", ""))
    # a stand-in freecadcmd.exe is made, and no FreeCAD data folder exists, before the first install
    first = smoke.index('/COMPONENTS="scrimmage,robot,freecad"')
    standin = smoke.index(r"Programs\FreeCAD 1.1\bin")
    assert standin < smoke.index("freecadcmd.exe") < smoke.index(r'Remove-Item -Recurse -Force -LiteralPath "$env:APPDATA\FreeCAD"') < first
    # after it: the add-on's files, its marker (compared case-insensitively) and the offered-parts record
    after_first = smoke[first:smoke.index("PYTHONNOUSERSITE")]
    assert r"$env:APPDATA\FreeCAD\v1-1\Mod\Scrimmage" in smoke and r"package.xml" in after_first
    assert "INSTALLED_BY.json" in after_first and "-ieq" in after_first
    assert r"$dir\python\Scripts\scrimmage.exe" in after_first
    assert "OfferedParts" in after_first and "freecad" in after_first.split("OfferedParts", 1)[1]
    # every /COMPONENTS run names freecad (a /MODIFY that left it out would remove it), except the one removing it
    modify = [m.start() for m in re.finditer(r'"/MODIFY"', smoke)]
    comps = re.findall(r"/COMPONENTS=\"([^\"]*)\"", smoke)
    assert comps == ["scrimmage,robot,freecad", "scrimmage,freecad", "scrimmage,robot,freecad",
                     "scrimmage,freecad", "scrimmage", "scrimmage,freecad"]
    nothing_run, remove_run, add_run = (smoke[modify[2]:modify[3]], smoke[modify[3]:modify[4]],
                                        smoke[modify[4]:smoke.index("unins000.exe")])
    assert "OfferedParts" in nothing_run                                       # [Registry] ran on the parts changes
    assert "Test-Path -LiteralPath $addOn)" in remove_run and "is still there" in remove_run
    assert "package.xml" in add_run and "INSTALLED_BY.json" in add_run
    # after the uninstall: the add-on folder and HKCU:\Software\Scrimmage are gone
    gone = smoke[smoke.index("unins000.exe"):]
    assert "$addOn" in gone and r"HKCU:\Software\Scrimmage" in gone


def test_version_info_is_numeric():
    """VersionInfoVersion takes numbers and dots only: the .iss cuts a pre-release's version (0.2.0rc1 -> 0.2.0)."""
    assert _setup()["versioninfoversion"] == "{#NumericVersion}"
    text = ISS.read_text(encoding="utf-8")
    assert re.search(r'Pos\(Copy\(AppVersion, I, 1\), "0123456789\."\)', text)
    assert "#define NumericVersion Copy(AppVersion, 1, VersionEnd)" in text


ISCC = Path(r"C:\Program Files\Inno Setup 7\ISCC.exe")


@pytest.mark.skipif(not ISCC.is_file(), reason="Inno Setup 7 isn't installed")
@pytest.mark.parametrize("version, numeric", [("0.1.0", "0.1.0"), ("0.2.0rc1", "0.2.0"), ("0.2.0a1", "0.2.0"),
                                              ("1.0.0b2", "1.0.0"), ("0.2.0.dev1", "0.2.0"), ("2.1", "2.1")])
def test_numeric_version_from_iscc(tmp_path, version, numeric):
    """The .iss's version block, run by ISCC's preprocessor alone (it stops at the #error after it)."""
    import subprocess
    text = ISS.read_text(encoding="utf-8")
    start = text.index("#define VersionEnd")
    end = text.index("#endif", text.index('#if NumericVersion == ""')) + len("#endif")
    probe = tmp_path / "probe.iss"
    probe.write_text(text[start:end] + '\n#pragma message "NumericVersion=[" + NumericVersion + "]"\n#error done\n',
                     encoding="utf-8")
    out = subprocess.run([str(ISCC), f"/DAppVersion={version}", str(probe)], capture_output=True, text=True,
                         timeout=60).stdout
    assert f"NumericVersion=[{numeric}]" in out, out


@pytest.mark.parametrize("path", [ISS, WORKFLOW])
def test_installer_files_are_utf8_without_tabs(path):
    text = path.read_bytes().decode("utf-8")
    assert "\t" not in text


def test_scrimmage_icon_for_the_installer_and_its_shortcuts():
    """icon/scrimmage.ico (made from icon/scrimmage.svg by icon/make_ico.py) is Setup's icon, the Apps list's and the
    Scrimmage shortcuts', with every size Windows asks for and transparent corners."""
    from PIL import Image
    setup = _setup()
    assert setup["setupiconfile"] == r"icon\scrimmage.ico"
    assert setup["uninstalldisplayicon"] == r"{app}\scrimmage.ico"
    assert any(e["source"] == r"icon\scrimmage.ico" and e["destdir"] == "{app}" for e in _entries("files"))
    ico = ISS.parent / "icon" / "scrimmage.ico"
    assert (ISS.parent / "icon" / "scrimmage.svg").is_file()
    with Image.open(ico) as im:
        assert {(16, 16), (24, 24), (32, 32), (48, 48), (256, 256)} <= set(im.info["sizes"])
        for s in (16, 256):
            im.size = (s, s)
            frame = im.copy().convert("RGBA")
            assert frame.getpixel((0, 0))[3] < 16, f"{s}px: the rounded corner isn't transparent"
            assert frame.getpixel((s // 2, s // 2))[3] == 255
